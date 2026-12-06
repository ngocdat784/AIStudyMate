import csv
import hashlib
import io
import logging
import math
from datetime import date, datetime, timezone
from pathlib import Path
import re
from typing import Any, Literal
from uuid import UUID, uuid4
import zipfile

import pandas as pd
from docx import Document
from fastapi.encoders import jsonable_encoder
from fastapi import (
    APIRouter,
    Body,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from fastapi.responses import StreamingResponse
from pypdf import PdfReader
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, load_only
from starlette.concurrency import run_in_threadpool

from app.config import settings
from app.database.connection import SessionLocal, get_db
from app.models import AnalysisHistory, HardwareAnalysisJob
from app.models.monitoring import (
    AlertUser,
    ApplicationSetting,
    Factory,
    Organization,
    Plant,
)
from app.services.monitoring_auth import (
    get_current_user,
    require_plant_access,
    require_roles,
)
from app.services.api_rate_limit import rate_limit_dependency
from app.services.analysis_history_service import (
    create_analysis_history,
    prepare_analysis_history_payload,
)
from app.services.analysis_readiness_service import (
    classify_analysis_dataset,
    ensure_analysis_ready,
)
from app.services.hardware_report_service import (
    build_hardware_pdf,
    build_hardware_xlsx,
)
from app.services.hardware_ai_service import (
    analyze_hardware_comparison,
    explain_hardware_intervention,
    analyze_hardware_trends_with_ai,
)
from app.services.hardware_service import (
    DEFAULT_HARDWARE_INVENTORY_PROMPT,
    analyze_hardware_dataframe,
    compare_hardware_inventory_models,
    compare_hardware_models,
    find_column,
    generate_hardware_ai_response,
)
from app.services.hardware_comparison_service import (
    ComparisonDimension,
    compare_hardware_periods,
)
from app.services.hardware_workbook_analysis import analyze_hardware_workbook
from app.services.hardware_reasoning_service import build_hardware_reasoning
from app.services.hardware_knowledge_base import load_knowledge_json
from app.services.analysis_router import route_analysis
from app.services.analysis_execution import (
    build_analysis_graph,
    create_analysis_plan,
)
from app.services.analysis_execution.execution_result import (
    create_analysis_execution_result,
)
from app.services.multi_dataset_profiler import profile_multiple_datasets
from app.services.file_profiling import profile_file
from app.services.universal_file_intelligence import (
    SUPPORTED_EXTENSIONS,
    detect_delimited_header,
    parse_universal_file,
)
from app.services.multi_file_service import (
    DATASET_CACHE_TTL_SECONDS,
    DatasetCacheCapacityError,
    get_merged_hardware_dataset,
    merge_normalized_hardware_files,
    normalize_hardware_files,
    store_merged_hardware_dataset,
)
from app.services.user_audit import record_user_action
from app.services.hardware_trend_service import (
    Granularity,
    analyze_hardware_trends,
)
from app.services.hardware_intervention_service import (
    evaluate_hardware_intervention,
)
from app.services.hardware_analysis_jobs import (
    enqueue_hardware_analysis_job,
    fail_hardware_analysis_job,
    serialize_hardware_analysis_job,
    update_hardware_analysis_job_stage,
)
from app.services.document_table_extractor import (
    extract_document_tables_with_gemini,
)
from app.services.hardware_standards import (
    detect_hardware_standards,
    get_hardware_standards_pack,
)
from app.services.telemetry_interoperability import (
    validate_instance_against_schema,
)


router = APIRouter(
    prefix="/api/hardware",
    tags=["HardwareAI - Hardware Analysis"],
    dependencies=[Depends(require_roles("admin", "operator"))],
)


class HardwareReportExportRequest(BaseModel):
    format: Literal["pdf", "xlsx"]
    sections: list[str] = Field(min_length=1, max_length=15)
    organization_id: int = Field(gt=0)
    plant_id: int = Field(gt=0)
    payload: dict[str, Any]

logger = logging.getLogger(__name__)
HARDWARE_ANALYSIS_ORCHESTRATOR_VERSION = "1.2.0"
HARDWARE_ANALYSIS_CONTRACT_VERSION = "1.2.0"
HARDWARE_ANALYSIS_CONTEXT_SCHEMA = load_knowledge_json(
    "schemas/hardware_analysis_context_schema.json"
)
MAX_FILE_SIZE = 10 * 1024 * 1024
MAX_MULTIPLE_FILES = 10
MAX_MULTIPLE_TOTAL_SIZE = 25 * 1024 * 1024
MAX_HARDWARE_ROWS = 100_000
MAX_HARDWARE_COLUMNS = 500
MAX_ARCHIVE_ENTRIES = 1_000
MAX_ARCHIVE_UNCOMPRESSED_SIZE = 50 * 1024 * 1024
MAX_PDF_PAGES = 100
MAX_MULTIPLE_TOTAL_ROWS = 100_000
MAX_MERGED_RESPONSE_ROWS = 1_000
AI_UNAVAILABLE_MESSAGE = (
    "Dịch vụ AI hiện tạm thời không khả dụng. "
    "Các chỉ số so sánh được tính bằng Python vẫn có thể sử dụng."
)
TREND_AI_UNAVAILABLE_MESSAGE = (
    "Dịch vụ AI hiện tạm thời không khả dụng. "
    "Kết quả thống kê xu hướng do Python tính vẫn có thể sử dụng."
)


class HardwareTrendRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dataset_id: str
    granularity: Granularity
    start_date: date | None = None
    end_date: date | None = None


class HardwareInterventionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dataset_id: str
    before_start_date: date
    before_end_date: date
    after_start_date: date
    after_end_date: date
    model: str | None = None


def _json_safe_cell(value: Any) -> Any:
    if value is None or value is pd.NA or value is pd.NaT:
        return None
    if isinstance(value, (pd.Timestamp, datetime, date)):
        return value.isoformat()
    if hasattr(value, "item"):
        return _json_safe_cell(value.item())
    if isinstance(value, float) and not math.isfinite(value):
        return None
    try:
        if bool(pd.isna(value)):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def _read_csv_robust(content: bytes) -> pd.DataFrame:
    if not content:
        raise ValueError("File CSV không chứa dữ liệu.")

    encodings = (
        "utf-8-sig",
        "utf-8",
        "utf-16",
        "cp1258",
        "latin-1",
    )
    delimiters = (";", ",", "\t", "|")
    last_error: Exception | None = None

    for encoding in encodings:
        try:
            text = content.decode(encoding, errors="strict")
        except UnicodeDecodeError as error:
            last_error = error
            continue

        text = text.lstrip("\ufeff")
        if not text.strip():
            raise ValueError("File CSV không chứa dữ liệu.")

        original_lines = text.splitlines()
        nonempty_lines = [line.strip() for line in original_lines if line.strip()]
        if not nonempty_lines:
            raise ValueError("File CSV không chứa dòng tiêu đề.")

        first_line = nonempty_lines[0]
        all_lines_wrapped = all(
            line.startswith('"') and line.endswith('"')
            for line in nonempty_lines
        )
        has_quoted_delimited_fields = any(
            first_line.count(delimiter) > 0
            and len(next(csv.reader(
                [first_line],
                delimiter=delimiter,
                quotechar='"',
            ))) > 1
            for delimiter in delimiters
        )
        if all_lines_wrapped and not has_quoted_delimited_fields:
            original_lines = [
                line.strip()[1:-1] if line.strip() else line
                for line in original_lines
            ]

        delimiter_totals = {
            delimiter: sum(
                line.count(delimiter)
                for line in original_lines
                if line.strip() and not line.lstrip().startswith("#")
            )
            for delimiter in delimiters
        }
        ordered_delimiters = sorted(
            delimiters,
            key=lambda delimiter: delimiter_totals[delimiter],
            reverse=True,
        )

        for delimiter in ordered_delimiters:
            if delimiter_totals[delimiter] == 0:
                continue
            header_index = detect_delimited_header(original_lines, delimiter)
            if header_index is None:
                continue
            header_line = original_lines[header_index]
            try:
                header_cells = next(csv.reader(
                    [header_line],
                    delimiter=delimiter,
                    quotechar='"',
                ))
            except csv.Error:
                continue
            if len(header_cells) > MAX_HARDWARE_COLUMNS:
                raise HTTPException(
                    status_code=413,
                    detail=f"File vượt quá giới hạn {MAX_HARDWARE_COLUMNS} cột.",
                )
            table_text = "\n".join(original_lines[header_index:])
            for quoting in (csv.QUOTE_MINIMAL, csv.QUOTE_NONE):
                try:
                    dataframe = pd.read_csv(
                        io.StringIO(table_text),
                        sep=delimiter,
                        engine="python",
                        dtype=object,
                        quoting=quoting,
                        keep_default_na=False,
                        na_values=[""],
                        nrows=MAX_HARDWARE_ROWS + 1,
                    )
                except (pd.errors.ParserError, ValueError) as error:
                    last_error = error
                    continue

                dataframe.columns = [
                    str(column).strip().strip('"').lstrip("\ufeff")
                    for column in dataframe.columns
                ]
                if len(dataframe.columns) > 1:
                    dataframe.attrs["document_metadata_lines"] = [
                        line.strip()
                        for line in original_lines[:header_index]
                        if line.strip().startswith("#")
                    ]
                    return dataframe

        table_lines = [
            line for line in original_lines
            if not line.lstrip().startswith("#")
        ]
        if not any(delimiter_totals.values()):
            try:
                dataframe = pd.read_csv(
                    io.StringIO("\n".join(table_lines)),
                    dtype=object,
                    engine="python",
                    keep_default_na=False,
                    na_values=[""],
                    nrows=MAX_HARDWARE_ROWS + 1,
                )
            except (pd.errors.ParserError, ValueError) as error:
                last_error = error
                continue

            dataframe.columns = [
                str(column).strip().strip('"').lstrip("\ufeff")
                for column in dataframe.columns
            ]
            return dataframe

    if last_error is not None:
        raise ValueError(
            "Không thể đọc CSV với encoding hoặc định dạng được hỗ trợ."
        ) from last_error
    raise ValueError(
        "Không thể đọc file CSV với các encoding được hỗ trợ."
    )


def _has_production_column(columns: list[str]) -> bool:
    return find_column(
        pd.DataFrame(columns=columns),
        "production",
    ) is not None


def _read_docx_hardware_tables(content: bytes) -> pd.DataFrame:
    try:
        document = Document(io.BytesIO(content))
    except Exception as error:
        raise ValueError("Không thể đọc file DOCX.") from error

    frames = []
    for table in document.tables:
        rows = [
            [cell.text.strip() for cell in row.cells]
            for row in table.rows
        ]
        if len(rows) < 2:
            continue

        headers = rows[0]
        dataframe = pd.DataFrame(
            rows[1:],
            columns=headers,
        ).dropna(how="all")
        if not dataframe.empty:
            frames.append(dataframe)

    if not frames:
        raise ValueError(
            "Không tìm thấy bảng DOCX có cột sản lượng."
        )

    return pd.concat(frames, ignore_index=True, sort=False)


def _split_pdf_table_line(line: str) -> list[str]:
    if "|" in line:
        cells = re.split(r"\s*\|\s*", line.strip().strip("|"))
    elif "\t" in line:
        cells = line.split("\t")
    else:
        cells = re.split(r"\s{2,}", line.strip())
    return [cell.strip() for cell in cells]


def _read_pdf_hardware_tables(content: bytes) -> pd.DataFrame:
    try:
        reader = PdfReader(io.BytesIO(content))
    except Exception as error:
        raise ValueError("Không thể đọc file PDF.") from error

    if len(reader.pages) > MAX_PDF_PAGES:
        raise HTTPException(
            status_code=413,
            detail=f"PDF vượt quá giới hạn {MAX_PDF_PAGES} trang.",
        )

    frames = []
    for page in reader.pages:
        try:
            page_text = page.extract_text(extraction_mode="layout") or ""
        except Exception as error:
            raise ValueError("Không thể trích xuất bảng từ PDF.") from error

        headers = None
        rows = []
        for line in page_text.splitlines():
            cells = _split_pdf_table_line(line)
            if len(cells) > 1 and _has_production_column(cells):
                if headers and rows:
                    frames.append(
                        pd.DataFrame(rows, columns=headers)
                    )
                headers = cells
                rows = []
                continue

            if headers is None:
                continue

            if len(cells) == len(headers) and any(cells):
                if cells != headers:
                    rows.append(cells)
                continue

            if rows:
                frames.append(pd.DataFrame(rows, columns=headers))
            headers = None
            rows = []

        if headers and rows:
            frames.append(pd.DataFrame(rows, columns=headers))

    if not frames:
        raise ValueError(
            "Không tìm thấy bảng dữ liệu phần cứng có thể đọc trong PDF. "
            "PDF scan/ảnh cần được chuyển thành PDF có văn bản trước khi tải lên."
        )

    dataframe = pd.concat(frames, ignore_index=True, sort=False)
    dataframe = dataframe.dropna(how="all")
    if dataframe.empty:
        raise ValueError("Bảng trong PDF không chứa dữ liệu.")
    return dataframe


def _validate_hardware_filename(
    filename: str | None,
    *,
    allow_documents: bool = False,
) -> str:
    if not filename:
        raise HTTPException(
            status_code=400,
            detail="Vui lòng chọn file dữ liệu.",
        )

    extension = Path(filename).suffix.lower()
    supported_extensions = {".csv", ".xlsx"}
    if allow_documents:
        supported_extensions.update(SUPPORTED_EXTENSIONS)
    if extension not in supported_extensions:
        supported_formats = (
            "CSV, XLSX, JSON, XML, TXT, LOG, HTML, PDF, DOCX, PNG/JPG, Parquet hoặc Prometheus"
            if allow_documents
            else "CSV hoặc XLSX"
        )
        raise HTTPException(
            status_code=400,
            detail=f"Chỉ hỗ trợ file {supported_formats}.",
        )

    return extension


async def _read_upload_content(file: UploadFile) -> bytes:
    return await _read_upload_content_with_limit(file, MAX_FILE_SIZE)


async def _read_upload_content_with_limit(
    file: UploadFile,
    max_file_size: int,
) -> bytes:
    content = bytearray()
    while chunk := await file.read(64 * 1024):
        if len(content) + len(chunk) > max_file_size:
            if max_file_size == MAX_FILE_SIZE:
                message = "File không được vượt quá 10MB."
            else:
                message = "Tổng dung lượng tải lên vượt quá giới hạn cho phép."
            raise HTTPException(
                status_code=413,
                detail=message,
            )
        content.extend(chunk)
    if not content:
        raise HTTPException(
            status_code=400,
            detail="File tải lên đang trống.",
        )
    return bytes(content)


def _parse_hardware_content(
    filename: str,
    content: bytes,
    *,
    allow_documents: bool = False,
) -> pd.DataFrame:
    extension = _validate_hardware_filename(
        filename,
        allow_documents=allow_documents,
    )
    if not content:
        raise ValueError("File tải lên đang trống.")
    if extension in {".xlsx", ".docx"}:
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                entries = archive.infolist()
        except (OSError, zipfile.BadZipFile) as error:
            raise ValueError("Tệp Office không hợp lệ.") from error
        if len(entries) > MAX_ARCHIVE_ENTRIES or sum(
            entry.file_size for entry in entries
        ) > MAX_ARCHIVE_UNCOMPRESSED_SIZE:
            raise HTTPException(
                status_code=413,
                detail="Tệp Office vượt quá giới hạn giải nén cho phép.",
            )
        if any(entry.flag_bits & 0x1 for entry in entries):
            raise ValueError("Không hỗ trợ tệp Office được mã hóa.")

    dataframe: pd.DataFrame | None = None
    native_parse_error: Exception | None = None
    universal_only_extensions = {
        ".json", ".xml", ".txt", ".log", ".html", ".htm",
        ".png", ".jpg", ".jpeg", ".parquet", ".prom", ".metrics", ".openmetrics",
    }
    try:
        if extension in universal_only_extensions:
            intelligence = parse_universal_file(
                filename,
                content,
            )
            frames = [
                pd.DataFrame(frame["records"])
                for frame in intelligence["frames"]
                if frame["records"]
            ]
            if not frames:
                raise ValueError(
                    "File universal không chứa bảng hoặc dữ liệu có thể trích xuất."
                )
            dataframe = pd.concat(frames, ignore_index=True, sort=False)
            dataframe.attrs["document_metadata_lines"] = intelligence[
                "document_structure"
            ].get("metadata_lines", [])
        elif extension == ".csv":
            dataframe = _read_csv_robust(content)
            logger.info(
                "Parsed hardware CSV: filename=%s rows=%d columns=%d",
                Path(filename).name,
                len(dataframe.index),
                len(dataframe.columns),
            )
        elif extension == ".xlsx":
            excel = pd.ExcelFile(
                io.BytesIO(content),
                engine="openpyxl",
            )
            frames = []
            total_rows = 0
            for sheet_name in excel.sheet_names:
                sheet_dataframe = pd.read_excel(
                    excel,
                    sheet_name=sheet_name,
                    engine="openpyxl",
                    keep_default_na=False,
                    na_values=[""],
                    nrows=MAX_HARDWARE_ROWS + 1 - total_rows,
                )
                if sheet_dataframe.empty:
                    continue
                sheet_dataframe["_source_sheet"] = sheet_name
                frames.append(sheet_dataframe)
                total_rows += len(sheet_dataframe.index)
                if total_rows > MAX_HARDWARE_ROWS:
                    raise HTTPException(
                        status_code=413,
                        detail=(
                            f"File vượt quá giới hạn {MAX_HARDWARE_ROWS:,} dòng."
                        ),
                    )

            if not frames:
                raise ValueError("File Excel không chứa dữ liệu.")

            dataframe = pd.concat(frames, ignore_index=True)
        elif extension == ".docx":
            dataframe = _read_docx_hardware_tables(content)
        else:
            dataframe = _read_pdf_hardware_tables(content)
    except HTTPException as error:
        if error.status_code != 400 or not allow_documents:
            raise
        native_parse_error = error
    except ValueError as error:
        if extension not in {".xlsx", ".docx", ".pdf"}:
            raise
        native_parse_error = error

    if allow_documents and extension in {".xlsx", ".docx", ".pdf"}:
        image_dataframe = extract_document_tables_with_gemini(
            filename,
            content,
            dataframe,
            force_pdf_extraction=(
                extension == ".pdf" and native_parse_error is not None
            ),
        )
        if image_dataframe is not None and not image_dataframe.empty:
            dataframe = (
                image_dataframe
                if dataframe is None or dataframe.empty
                else pd.concat(
                    [dataframe, image_dataframe],
                    ignore_index=True,
                    sort=False,
                )
            )

    if dataframe is None or dataframe.empty:
        if native_parse_error is not None:
            if extension in {".docx", ".pdf"} and isinstance(
                native_parse_error, ValueError
            ):
                raise HTTPException(
                    status_code=400,
                    detail=str(native_parse_error),
                ) from native_parse_error
            raise native_parse_error
        raise ValueError("File không chứa dữ liệu.")

    if len(dataframe.columns) > MAX_HARDWARE_COLUMNS:
        raise HTTPException(
            status_code=413,
            detail=f"File vượt quá giới hạn {MAX_HARDWARE_COLUMNS} cột.",
        )
    if len(dataframe.index) > MAX_HARDWARE_ROWS:
        raise HTTPException(
            status_code=413,
            detail=f"File vượt quá giới hạn {MAX_HARDWARE_ROWS:,} dòng.",
        )
    dataframe.attrs.setdefault("source_filename", Path(filename).name)

    return dataframe


async def _read_hardware_upload(
    file: UploadFile,
    *,
    allow_documents: bool = False,
) -> pd.DataFrame:
    if not file.filename:
        _validate_hardware_filename(None, allow_documents=allow_documents)
    content = await _read_upload_content(file)
    return await run_in_threadpool(
        _parse_hardware_content,
        file.filename or "",
        content,
        allow_documents=allow_documents,
    )


def _save_hardware_history_safely(
    db: Session,
    *,
    creator_user_id: int,
    analysis_type: str,
    title: str,
    result_data: dict[str, Any],
    source_filename: str | None = None,
    dataset_id: str | None = None,
    source_file_sha256: str | None = None,
    plant_id: int | None = None,
    algorithm_version: str = "hardware-analysis-v1",
) -> int | None:
    """Save analysis history without breaking a successful analysis response."""
    try:
        (
            canonical_analysis_type,
            recorded_algorithm_version,
            normalized_result_data,
            collected_evidence,
        ) = prepare_analysis_history_payload(
            analysis_type=analysis_type,
            result_data=result_data,
            algorithm_version=algorithm_version,
            evidence=result_data.get("evidence"),
        )
        encoded_result = jsonable_encoder(normalized_result_data)
        summary_value = encoded_result.get("summary")
        summary = (
            summary_value
            if isinstance(summary_value, str)
            else None
        )
        history = create_analysis_history(
            db,
            analysis_type=canonical_analysis_type,
            title=title,
            summary=summary,
            source_filename=source_filename,
            dataset_id=dataset_id,
            plant_id=plant_id,
            source_file_sha256=source_file_sha256,
            algorithm_version=recorded_algorithm_version,
            ai_status=encoded_result.get("ai_status"),
            evidence=collected_evidence,
            result_data=encoded_result,
            creator_user_id=creator_user_id,
        )
        return history.id
    except Exception:
        logger.exception(
            "Could not save hardware analysis history: %s",
            analysis_type,
        )
        return None


def _build_hardware_analysis_context(
    result_data: dict[str, Any],
    *,
    source_filename: str,
    source_sha256: str,
    file_size_bytes: int,
    universal_intelligence: dict[str, Any] | None,
) -> dict[str, Any]:
    stage_outputs = (
        ("dataset_classification", "dataset_classification"),
        ("hardware_profile", "hardware_profile"),
        ("telemetry", "telemetry"),
        ("specialized_hardware_analysis", "specialized_hardware_analysis"),
        (
            "cross_domain_hardware_intelligence",
            "cross_domain_hardware_intelligence",
        ),
        ("hardware_reasoning", "hardware_reasoning"),
        ("advanced_hardware_intelligence", "advanced_hardware_intelligence"),
        ("unified_analysis", "unified_analysis"),
    )
    executed_stages = [
        {
            "id": stage_id,
            "status": (
                "completed"
                if result_data.get(output_key) is not None
                else "not_run"
            ),
        }
        for stage_id, output_key in stage_outputs
    ]
    specialized = result_data.get("specialized_hardware_analysis")
    analyzer_versions = (
        specialized.get("analyzer_versions", {})
        if isinstance(specialized, dict)
        else {}
    )
    rule_versions = (
        dict(specialized.get("analyzer_rule_versions", {}))
        if isinstance(specialized, dict)
        and isinstance(specialized.get("analyzer_rule_versions"), dict)
        else {}
    )
    standards = result_data.get("hardware_standards")
    if isinstance(standards, dict) and standards.get("rule_version"):
        rule_versions["hardware_standards"] = standards["rule_version"]
    profile = result_data.get("hardware_profile")
    if isinstance(profile, dict) and isinstance(profile.get("rule_versions"), dict):
        rule_versions.update(profile["rule_versions"])
    evidence = result_data.get("evidence")
    evidence_reference_count = len(evidence) if isinstance(evidence, list) else 0
    return {
        "contract_version": HARDWARE_ANALYSIS_CONTRACT_VERSION,
        "run_id": str(uuid4()),
        "orchestrator": {
            "id": "hardware_upload_analysis",
            "version": HARDWARE_ANALYSIS_ORCHESTRATOR_VERSION,
        },
        "source": {
            "filename": Path(source_filename).name,
            "sha256": source_sha256,
            "file_size_bytes": file_size_bytes,
            "format": Path(source_filename).suffix.lower().lstrip("."),
            "row_count": (
                universal_intelligence.get("row_count")
                if universal_intelligence is not None
                else None
            ),
            "column_count": (
                universal_intelligence.get("column_count")
                if universal_intelligence is not None
                else None
            ),
            "table_count": (
                universal_intelligence.get("table_count")
                if universal_intelligence is not None
                else None
            ),
        },
        "pipeline": {
            "stages": executed_stages,
            "analyzer_versions": analyzer_versions,
            "rule_versions": rule_versions,
            "rule_version_status": (
                "recorded" if rule_versions else "not_recorded"
            ),
            "ai_status": result_data.get("ai_status", "not_reported"),
            "evidence_reference_count": evidence_reference_count,
        },
    }


def _upload_sha256(file: UploadFile) -> str:
    file.file.seek(0)
    digest = hashlib.sha256()
    while chunk := file.file.read(1024 * 1024):
        digest.update(chunk)
    file.file.seek(0)
    return digest.hexdigest()


def _is_hardware_only_analysis(result: dict[str, Any]) -> bool:
    classification = result.get("dataset_classification")
    if not isinstance(classification, dict):
        return False
    analyses = classification.get("analyses")
    production = (
        analyses.get("production")
        if isinstance(analyses, dict)
        else None
    )
    return (
        classification.get("domain") == "hardware"
        and isinstance(production, dict)
        and not production.get("ready")
        and result.get("analysis_type") != "hardware_standards_test_suite"
    )


@router.post(
    "/analyze",
    dependencies=[
        Depends(
            rate_limit_dependency(
                "hardware-analysis",
                limit=10,
                window_seconds=60,
            )
        )
    ],
)
async def analyze_hardware(
    file: UploadFile = File(...),
    custom_prompt: str = Form(default="", max_length=2000),
    db: Session = Depends(get_db),
    user: AlertUser = Depends(get_current_user),
):
    try:
        extension = _validate_hardware_filename(
            file.filename,
            allow_documents=True,
        )
        content = await _read_upload_content(file)
        source_sha256 = hashlib.sha256(content).hexdigest()
        file_profile = await run_in_threadpool(
            profile_file,
            file.filename or "",
            content,
        )
        analysis_routing = await run_in_threadpool(
            route_analysis,
            file_profile,
            custom_prompt=custom_prompt,
        )
        selected_analyzer_ids = set(
            analysis_routing["selected_analyzer_ids"]
        )
        workbook_response = None
        if extension == ".xlsx":
            workbook_response = await run_in_threadpool(
                analyze_hardware_workbook,
                file.filename or "",
                content,
                file_profile=file_profile,
                analysis_routing=analysis_routing,
            )
        if workbook_response is not None:
            response = workbook_response
        else:
            if extension == ".xlsx":
                dataframe = await run_in_threadpool(
                    _parse_hardware_content,
                    file.filename or "",
                    content,
                    allow_documents=True,
                )
            else:
                dataframe = await run_in_threadpool(
                    _parse_hardware_content,
                    file.filename or "",
                    content,
                    allow_documents=True,
                )
            dataframe.attrs["source_sha256"] = source_sha256
            dataframe.attrs["source_filename"] = file.filename or ""
            response = await run_in_threadpool(
                analyze_hardware_dataframe,
                dataframe,
                selected_analyzer_ids=selected_analyzer_ids,
            )
        response["file_profile"] = file_profile
        response["analysis_routing"] = analysis_routing
        if custom_prompt.strip() or "hardware_reasoning" not in response:
            response["hardware_reasoning"] = await run_in_threadpool(
                build_hardware_reasoning,
                response,
                query=custom_prompt.strip() or None,
            )
        if custom_prompt.strip():
            response.update(
                await run_in_threadpool(
                    generate_hardware_ai_response,
                    dict(response),
                    custom_prompt,
                )
            )
        elif _is_hardware_only_analysis(response):
            response.update(
                await run_in_threadpool(
                    generate_hardware_ai_response,
                    dict(response),
                    DEFAULT_HARDWARE_INVENTORY_PROMPT,
                )
            )
        analysis_graph = build_analysis_graph(analysis_routing)
        analysis_plan = create_analysis_plan(file_profile, analysis_routing)
        analysis_execution = create_analysis_execution_result(
            analysis_graph,
            source_fingerprint=source_sha256,
            analyzer_ids=analysis_routing["selected_analyzer_ids"],
            result_data=response,
        )
        analysis_plan["status"] = analysis_execution["status"]
        response["analysis_plan"] = analysis_plan
        response["analysis_execution"] = analysis_execution
        universal_intelligence = None
        try:
            universal_intelligence = await run_in_threadpool(
                parse_universal_file,
                file.filename or "",
                content,
            )
            response["universal_file_intelligence"] = universal_intelligence
        except Exception as error:
            logger.info(
                "Universal file intelligence metadata unavailable: %s",
                type(error).__name__,
            )
        analysis_context = _build_hardware_analysis_context(
            response,
            source_filename=file.filename or "",
            source_sha256=source_sha256,
            file_size_bytes=len(content),
            universal_intelligence=universal_intelligence,
        )
        context_validation = validate_instance_against_schema(
            analysis_context,
            HARDWARE_ANALYSIS_CONTEXT_SCHEMA,
        )
        if not context_validation["valid"]:
            raise ValueError(
                "Hardware analysis context failed schema validation: "
                f"{context_validation['errors']}"
            )
        response["analysis_context"] = analysis_context
        analysis_history_id = _save_hardware_history_safely(
            db,
            creator_user_id=user.id,
            source_file_sha256=source_sha256,
            analysis_type=str(
                response.get("analysis_type") or "hardware_analysis"
            ),
            title="Phân tích dữ liệu phần cứng",
            source_filename=file.filename,
            result_data=response,
            algorithm_version=(
                "hardware-upload-orchestrator-"
                f"{HARDWARE_ANALYSIS_ORCHESTRATOR_VERSION}"
            ),
        )
        if analysis_history_id is not None:
            response["analysis_history_id"] = analysis_history_id
        return {
            **response,
            "data_quality": response["data_quality"],
        }
    except HTTPException:
        raise
    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error),
        ) from error
    except Exception as error:
        logger.exception("Hardware analysis failed")
        raise HTTPException(
            status_code=500,
            detail=(
                "Không thể hoàn tất phân tích phần cứng. "
                "Dùng header X-Request-ID để tra cứu log."
            ),
        ) from error


@router.post(
    "/jobs",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[
        Depends(
            rate_limit_dependency(
                "hardware-analysis-jobs",
                limit=10,
                window_seconds=60,
            )
        )
    ],
)
async def create_hardware_analysis_job(
    file: UploadFile = File(...),
    custom_prompt: str = Form(default="", max_length=2000),
    plant_id: int | None = Form(default=None, gt=0),
    db: Session = Depends(get_db),
    user: AlertUser = Depends(get_current_user),
) -> dict[str, Any]:
    if not settings.HARDWARE_ANALYSIS_JOBS_ENABLED:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Phân tích nền hiện chưa được bật.",
        )

    _validate_hardware_filename(file.filename, allow_documents=True)
    if plant_id is not None:
        if db.get(Plant, plant_id) is None:
            raise HTTPException(
                status_code=404,
                detail="Không tìm thấy nhà máy.",
            )
        require_plant_access(db, user, plant_id)
    content = await _read_upload_content(file)
    job = enqueue_hardware_analysis_job(
        db,
        owner_user_id=user.id,
        filename=Path(file.filename or "").name,
        content=content,
        custom_prompt=custom_prompt.strip(),
        plant_id=plant_id,
    )
    return serialize_hardware_analysis_job(job, include_result=False)


@router.get("/standards")
def list_hardware_standards() -> dict[str, Any]:
    return get_hardware_standards_pack()


@router.post("/standards/detect")
def detect_hardware_standards_from_text(
    payload: dict[str, Any] = Body(...),
) -> dict[str, Any]:
    text = payload.get("text")
    columns = payload.get("columns")
    if not isinstance(text, str) and not isinstance(columns, list):
        raise HTTPException(
            status_code=422,
            detail="Cần cung cấp text dạng chuỗi hoặc columns dạng danh sách.",
        )
    candidates: list[str] = []
    if isinstance(text, str):
        candidates.append(text)
    if isinstance(columns, list):
        candidates.extend(str(value) for value in columns)
    return detect_hardware_standards(text=candidates)


@router.post("/telemetry/validate-schema")
def validate_telemetry_schema(
    payload: dict[str, Any] = Body(...),
) -> dict[str, Any]:
    if "instance" not in payload or "schema" not in payload:
        raise HTTPException(
            status_code=422,
            detail="Cần cung cấp instance và schema.",
        )
    try:
        return validate_instance_against_schema(
            payload["instance"],
            payload["schema"],
        )
    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error),
        ) from error


@router.get("/jobs")
def list_hardware_analysis_jobs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=50),
    db: Session = Depends(get_db),
    user: AlertUser = Depends(get_current_user),
) -> dict[str, Any]:
    statement = select(HardwareAnalysisJob)
    count_statement = select(func.count()).select_from(HardwareAnalysisJob)
    if user.role != "admin":
        owner_filter = HardwareAnalysisJob.owner_user_id == user.id
        statement = statement.where(owner_filter)
        count_statement = count_statement.where(owner_filter)

    total = db.scalar(count_statement) or 0
    jobs = db.scalars(
        statement
        .options(
            load_only(
                HardwareAnalysisJob.id,
                HardwareAnalysisJob.status,
                HardwareAnalysisJob.stage,
                HardwareAnalysisJob.progress,
                HardwareAnalysisJob.source_filename,
                HardwareAnalysisJob.plant_id,
                HardwareAnalysisJob.attempt_count,
                HardwareAnalysisJob.error_code,
                HardwareAnalysisJob.error_message,
                HardwareAnalysisJob.created_at,
                HardwareAnalysisJob.started_at,
                HardwareAnalysisJob.updated_at,
                HardwareAnalysisJob.completed_at,
            )
        )
        .order_by(
            HardwareAnalysisJob.created_at.desc(),
            HardwareAnalysisJob.id.desc(),
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": [
            serialize_hardware_analysis_job(job, include_result=False)
            for job in jobs
        ],
        "pagination": {
            "page": page,
            "page_size": page_size,
            "total": total,
            "total_pages": (total + page_size - 1) // page_size,
        },
    }


@router.get("/jobs/{job_id}")
def get_hardware_analysis_job(
    job_id: str,
    db: Session = Depends(get_db),
    user: AlertUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        normalized_job_id = str(UUID(job_id))
    except ValueError as error:
        raise HTTPException(
            status_code=404,
            detail="Không tìm thấy tác vụ phân tích.",
        ) from error

    statement = select(HardwareAnalysisJob).where(
        HardwareAnalysisJob.id == normalized_job_id
    )
    statement = statement.options(
        load_only(
            HardwareAnalysisJob.id,
            HardwareAnalysisJob.owner_user_id,
            HardwareAnalysisJob.status,
            HardwareAnalysisJob.stage,
            HardwareAnalysisJob.progress,
            HardwareAnalysisJob.source_filename,
            HardwareAnalysisJob.plant_id,
            HardwareAnalysisJob.attempt_count,
            HardwareAnalysisJob.error_code,
            HardwareAnalysisJob.error_message,
            HardwareAnalysisJob.result_data,
            HardwareAnalysisJob.created_at,
            HardwareAnalysisJob.started_at,
            HardwareAnalysisJob.updated_at,
            HardwareAnalysisJob.completed_at,
        )
    )
    if user.role != "admin":
        statement = statement.where(
            HardwareAnalysisJob.owner_user_id == user.id
        )
    job = db.scalar(statement)
    if job is None:
        raise HTTPException(
            status_code=404,
            detail="Không tìm thấy tác vụ phân tích.",
        )
    return serialize_hardware_analysis_job(job)


def process_hardware_analysis_job(job_id: str) -> None:
    with SessionLocal() as db:
        job = db.get(HardwareAnalysisJob, job_id)
        if job is None or job.status != "running" or job.input_file is None:
            raise RuntimeError("Queued hardware analysis job is incomplete.")
        filename = job.source_filename
        content = bytes(job.input_file)
        custom_prompt = job.custom_prompt
        owner_user_id = job.owner_user_id
        plant_id = job.plant_id
        source_sha256 = job.source_file_sha256

    try:
        update_hardware_analysis_job_stage(
            job_id,
            stage="reading_file",
            progress=10,
        )
        file_profile = profile_file(filename, content)
        analysis_routing = route_analysis(
            file_profile,
            custom_prompt=custom_prompt,
        )
        selected_analyzer_ids = set(
            analysis_routing["selected_analyzer_ids"]
        )
        workbook_response = analyze_hardware_workbook(
            filename,
            content,
            file_profile=file_profile,
            analysis_routing=analysis_routing,
        )
        if workbook_response is not None:
            update_hardware_analysis_job_stage(
                job_id,
                stage="calculating_kpis",
                progress=35,
            )
            response = workbook_response
        else:
            dataframe = _parse_hardware_content(
                filename,
                content,
                allow_documents=True,
            )
            dataframe.attrs["source_sha256"] = source_sha256
            dataframe.attrs["source_filename"] = filename
            classification = classify_analysis_dataset(dataframe)
            ensure_analysis_ready(classification, "general")
            update_hardware_analysis_job_stage(
                job_id,
                stage="calculating_kpis",
                progress=35,
            )
            response = analyze_hardware_dataframe(
                dataframe,
                selected_analyzer_ids=selected_analyzer_ids,
            )
        response["file_profile"] = file_profile
        response["analysis_routing"] = analysis_routing
        if custom_prompt.strip() or "hardware_reasoning" not in response:
            response["hardware_reasoning"] = build_hardware_reasoning(
                response,
                query=custom_prompt.strip() or None,
            )
        if custom_prompt or _is_hardware_only_analysis(response):
            update_hardware_analysis_job_stage(
                job_id,
                stage="generating_ai_explanation",
                progress=75,
            )
            prompt = (
                custom_prompt or DEFAULT_HARDWARE_INVENTORY_PROMPT
            )
            response.update(
                generate_hardware_ai_response(
                    dict(response),
                    prompt,
                )
            )
        analysis_graph = build_analysis_graph(analysis_routing)
        analysis_plan = create_analysis_plan(file_profile, analysis_routing)
        analysis_execution = create_analysis_execution_result(
            analysis_graph,
            source_fingerprint=source_sha256,
            analyzer_ids=analysis_routing["selected_analyzer_ids"],
            result_data=response,
        )
        analysis_plan["status"] = analysis_execution["status"]
        response["analysis_plan"] = analysis_plan
        response["analysis_execution"] = analysis_execution

        with SessionLocal() as db:
            job = db.scalar(
                select(HardwareAnalysisJob)
                .where(HardwareAnalysisJob.id == job_id)
                .with_for_update()
            )
            if job is None or job.status != "running":
                return

            encoded_result = jsonable_encoder(response)
            (
                canonical_analysis_type,
                recorded_algorithm_version,
                encoded_result,
                collected_evidence,
            ) = prepare_analysis_history_payload(
                analysis_type=str(
                    encoded_result.get("analysis_type") or "hardware_analysis"
                ),
                result_data=encoded_result,
                algorithm_version="hardware-analysis-v1",
                evidence=encoded_result.get("evidence"),
            )
            response = encoded_result
            summary_value = encoded_result.get("summary")
            history = AnalysisHistory(
                analysis_type=canonical_analysis_type,
                title="Phân tích dữ liệu phần cứng",
                summary=summary_value if isinstance(summary_value, str) else None,
                source_filename=filename,
                result_data=encoded_result,
                creator_user_id=owner_user_id,
                plant_id=plant_id,
                source_file_sha256=source_sha256,
                algorithm_version=recorded_algorithm_version,
                ai_status=encoded_result.get("ai_status"),
                evidence=collected_evidence,
            )
            db.add(history)
            db.flush()
            response["analysis_history_id"] = history.id

            job.status = "succeeded"
            job.stage = "completed"
            job.progress = 100
            job.result_data = jsonable_encoder(response)
            job.input_file = None
            job.custom_prompt = ""
            job.error_code = None
            job.error_message = None
            job.lease_expires_at = None
            job.completed_at = datetime.now(timezone.utc)
            db.commit()
    except Exception as error:
        logger.error(
            "Hardware analysis job failed: job_id=%s error_type=%s",
            job_id,
            type(error).__name__,
        )
        fail_hardware_analysis_job(job_id, error)


@router.post(
    "/compare",
    dependencies=[
        Depends(
            rate_limit_dependency(
                "hardware-compare",
                limit=30,
                window_seconds=60,
            )
        )
    ],
)
async def compare_hardware(
    file: UploadFile = File(...),
    model_a: str | None = Form(default=None),
    model_b: str | None = Form(default=None),
    model_names: list[str] | None = Form(default=None),
    db: Session = Depends(get_db),
    user: AlertUser = Depends(get_current_user),
):
    try:
        normalized_model_a = (model_a or "").strip()
        normalized_model_b = (model_b or "").strip()
        normalized_model_names = [
            model.strip()
            for model in (model_names or [])
            if model.strip()
        ]

        if normalized_model_names:
            if normalized_model_a or normalized_model_b:
                raise HTTPException(
                    status_code=422,
                    detail="Gửi danh sách model_names hoặc cặp model_a/model_b, không gửi đồng thời.",
                )
            selected_models = normalized_model_names
        elif normalized_model_a and normalized_model_b:
            selected_models = [normalized_model_a, normalized_model_b]
        else:
            raise HTTPException(
                status_code=422,
                detail="Vui lòng chọn ít nhất hai model để so sánh.",
            )

        dataframe = await _read_hardware_upload(file)
        is_inventory_comparison = find_column(dataframe, "production") is None
        try:
            if is_inventory_comparison:
                comparison = await run_in_threadpool(
                    compare_hardware_inventory_models,
                    dataframe,
                    selected_models,
                )
                comparison["ai_analysis"] = None
                comparison["ai_status"] = "not_requested"
            else:
                comparison = await run_in_threadpool(
                    compare_hardware_models,
                    dataframe,
                    selected_models,
                )
        except ValueError as error:
            raise HTTPException(
                status_code=422,
                detail=str(error),
            ) from error

        if not is_inventory_comparison:
            try:
                comparison["ai_analysis"] = await run_in_threadpool(
                    analyze_hardware_comparison,
                    comparison,
                )
                comparison["ai_status"] = "available"
            except Exception:
                logger.exception("Hardware comparison AI analysis failed")
                comparison["ai_analysis"] = None
                comparison["ai_status"] = "unavailable"
                comparison["ai_error"] = AI_UNAVAILABLE_MESSAGE

        _save_hardware_history_safely(
            db,
            creator_user_id=user.id,
            source_file_sha256=_upload_sha256(file),
            analysis_type=(
                "hardware_inventory_comparison"
                if is_inventory_comparison
                else "hardware_comparison"
            ),
            title=f"So sánh {len(selected_models)} model phần cứng",
            source_filename=file.filename,
            result_data=comparison,
        )
        return comparison
    except HTTPException:
        raise
    except Exception as error:
        logger.exception("Hardware comparison failed")
        raise HTTPException(
            status_code=500,
            detail=str(error),
        ) from error


@router.post(
    "/compare-periods",
    dependencies=[
        Depends(
            rate_limit_dependency(
                "hardware-compare-periods",
                limit=30,
                window_seconds=60,
            )
        )
    ],
)
async def compare_hardware_periods_endpoint(
    file: UploadFile = File(...),
    period_a_start: date = Form(...),
    period_a_end: date = Form(...),
    period_b_start: date = Form(...),
    period_b_end: date = Form(...),
    dimension: ComparisonDimension | None = Form(default=None),
    db: Session = Depends(get_db),
    user: AlertUser = Depends(get_current_user),
):
    try:
        dataframe = await _read_hardware_upload(file)
        try:
            comparison = compare_hardware_periods(
                dataframe,
                period_a_start=period_a_start,
                period_a_end=period_a_end,
                period_b_start=period_b_start,
                period_b_end=period_b_end,
                dimension=dimension,
            )
        except ValueError as error:
            raise HTTPException(
                status_code=422,
                detail=str(error),
            ) from error

        dimension_label = f" theo {dimension}" if dimension else ""
        _save_hardware_history_safely(
            db,
            creator_user_id=user.id,
            source_file_sha256=_upload_sha256(file),
            analysis_type="hardware_period_comparison",
            title=f"So sánh hai khoảng thời gian{dimension_label}",
            source_filename=file.filename,
            result_data=comparison,
        )
        return comparison
    except HTTPException:
        raise
    except Exception as error:
        logger.exception("Hardware period comparison failed")
        raise HTTPException(
            status_code=500,
            detail=str(error),
        ) from error


@router.post(
    "/export",
    dependencies=[
        Depends(
            rate_limit_dependency(
                "hardware-direct-export",
                limit=20,
                window_seconds=60,
            )
        )
    ],
)
def export_hardware_report(
    request: HardwareReportExportRequest,
    db: Session = Depends(get_db),
    user: AlertUser = Depends(require_roles("admin", "operator")),
) -> StreamingResponse:
    setting = db.get(ApplicationSetting, "hardware_direct_export")
    if not setting or not setting.value.get("enabled", False):
        raise HTTPException(
            status_code=403,
            detail=(
                "Xuất trực tiếp đang tắt. Hãy lưu báo cáo, gửi duyệt, "
                "phát hành rồi xuất từ Analysis Reports."
            ),
        )
    organization = db.get(Organization, request.organization_id)
    plant = db.get(Plant, request.plant_id)
    if organization is None:
        raise HTTPException(status_code=422, detail="Organization không tồn tại.")
    if plant is None or plant.factory_id is None:
        raise HTTPException(
            status_code=422,
            detail="Plant phải được ánh xạ với Factory trước khi xuất.",
        )
    factory = db.get(Factory, plant.factory_id)
    if factory is None or factory.organization_id != organization.id:
        raise HTTPException(
            status_code=422,
            detail="Plant không thuộc Organization đã chọn.",
        )
    require_plant_access(db, user, plant.id)
    report_payload = {
        **request.payload,
        "report_scope": {
            "organization": organization.name,
            "factory": factory.name,
            "plant": plant.name,
        },
    }
    try:
        content = (
            build_hardware_pdf(report_payload, request.sections)
            if request.format == "pdf"
            else build_hardware_xlsx(report_payload, request.sections)
        )
    except (ValueError, RuntimeError) as error:
        raise HTTPException(
            status_code=422,
            detail=str(error),
        ) from error
    record_user_action(
        db,
        actor=user,
        action="report.direct_exported",
        object_type="hardware_analysis",
        object_id=str(request.payload.get("analysis_history_id") or ""),
        after_data={
            "format": request.format,
            "sections": request.sections,
            "organization_id": organization.id,
            "factory_id": factory.id,
            "plant_id": plant.id,
        },
    )
    db.commit()
    media_type = (
        "application/pdf"
        if request.format == "pdf"
        else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    filename = f"hardware-analysis.{request.format}"
    return StreamingResponse(
        iter([content]),
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _is_compatible_hardware_workbook(
    analysis: dict[str, Any] | None,
) -> bool:
    if analysis is None:
        return False
    if analysis.get("analysis_type") == "hardware_standards_test_suite":
        return True

    hardware_domains = {
        "hardware",
        "cpu",
        "gpu",
        "graphics",
        "processor_architecture",
        "memory",
        "ram_memory_architecture",
        "storage",
        "storage_reliability",
        "firmware",
        "thermal",
        "power",
        "environmental",
        "telemetry",
        "bus_connectivity",
        "system_hardware_firmware",
        "hardware_interface",
    }
    dataset_classification = analysis.get("dataset_classification") or {}
    file_profile = analysis.get("file_profile") or {}
    file_classification = file_profile.get("classification") or {}
    domains = set(dataset_classification.get("domains") or [])
    domains.update(file_classification.get("domains") or [])
    for sheet in file_profile.get("sheet_profiles") or []:
        domains.update(sheet.get("domains") or [])
    return bool(domains & hardware_domains)


async def _is_hardware_multi_file_request(
    upload_results: list[dict[str, Any]],
) -> bool:
    has_hardware_data = False
    for item in upload_results:
        dataframe = item.get("dataframe")
        if not isinstance(dataframe, pd.DataFrame):
            continue

        classification = classify_analysis_dataset(dataframe)
        item["classification"] = classification
        analysis_readiness = classification.get("analyses", {})
        production_readiness = analysis_readiness.get("production", {})
        if (
            classification.get("domain") == "hardware"
            and not production_readiness.get("ready", False)
        ):
            has_hardware_data = True

    if has_hardware_data:
        return True

    for item in upload_results:
        filename = str(item.get("filename") or "")
        content = item.get("content")
        if not filename.casefold().endswith(".xlsx") or not content:
            continue

        workbook_analysis = await run_in_threadpool(
            analyze_hardware_workbook,
            filename,
            content,
        )
        if _is_compatible_hardware_workbook(workbook_analysis):
            item["workbook_analysis"] = workbook_analysis
            return True

    return False


def _hardware_multi_file_metrics(
    analysis: dict[str, Any],
    parsed_row_count: int,
) -> dict[str, Any]:
    analysis_type = analysis.get("analysis_type")
    hardware_profile = analysis.get("hardware_profile") or {}
    hardware_workbook_analysis = (
        analysis.get("hardware_workbook_analysis") or {}
    )
    suite = hardware_workbook_analysis.get("test_suite") or {}
    accuracy = suite.get("accuracy") or {}
    score = suite.get("score") or {}
    standards = analysis.get("hardware_standards") or {}
    classification = analysis.get("dataset_classification") or {}
    domains = classification.get("domains") or []
    detected_ids = standards.get("detected_ids") or []

    row_count = hardware_profile.get("row_count")
    if not isinstance(row_count, int) or row_count < 0:
        row_count = (
            0
            if analysis_type == "hardware_standards_test_suite"
            else parsed_row_count
        )

    return {
        "hardware_records": (
            0 if analysis_type == "hardware_standards_test_suite" else row_count
        ),
        "test_cases_executed": suite.get("executed_count", 0),
        "test_cases_correct": accuracy.get("correct_cases", 0),
        "test_cases_evaluated": accuracy.get("evaluated_cases", 0),
        "test_suite_score_percentage": score.get("percentage"),
        "detected_standards": detected_ids,
        "hardware_domains": domains,
    }


async def _analyze_hardware_multi_files(
    upload_results: list[dict[str, Any]],
) -> dict[str, Any]:
    file_analyses: list[dict[str, Any]] = []
    hardware_records_analyzed = 0
    test_cases_executed = 0

    for item in upload_results:
        filename = str(item.get("filename") or "File không tên")
        dataframe = item.get("dataframe")
        error = item.get("error")
        if error is not None or not isinstance(dataframe, pd.DataFrame):
            file_analyses.append(
                {
                    "filename": filename,
                    "status": "failed",
                    "row_count": 0,
                    "analysis_type": None,
                    "summary": "",
                    "metrics": {},
                    "error": str(error or "Không có dữ liệu để phân tích."),
                }
            )
            continue

        classification = item.get("classification") or {}
        workbook_analysis = item.get("workbook_analysis")
        try:
            if (
                workbook_analysis is None
                and filename.casefold().endswith(".xlsx")
                and item.get("content")
            ):
                workbook_analysis = await run_in_threadpool(
                    analyze_hardware_workbook,
                    filename,
                    item["content"],
                )

            is_hardware_data = classification.get("domain") == "hardware"
            is_compatible_workbook = _is_compatible_hardware_workbook(
                workbook_analysis
            )
            if not is_hardware_data and not is_compatible_workbook:
                file_analyses.append(
                    {
                        "filename": filename,
                        "status": "incompatible",
                        "row_count": len(dataframe.index),
                        "analysis_type": None,
                        "summary": "",
                        "metrics": {},
                        "error": (
                            "File không thuộc miền dữ liệu phần cứng hoặc bộ ca "
                            "kiểm thử HardwareAI nên không được ghép vào báo cáo này."
                        ),
                    }
                )
                continue

            analysis = workbook_analysis
            if analysis is None:
                analysis = await run_in_threadpool(
                    analyze_hardware_dataframe,
                    dataframe,
                )
            if analysis is None:
                raise ValueError("Không tạo được kết quả phân tích phần cứng.")
        except (KeyError, OSError, TypeError, ValueError) as analysis_error:
            logger.exception(
                "Could not analyze uploaded hardware file %r",
                filename,
            )
            file_analyses.append(
                {
                    "filename": filename,
                    "status": "failed",
                    "row_count": len(dataframe.index),
                    "analysis_type": None,
                    "summary": "",
                    "metrics": {},
                    "error": f"Không thể phân tích file: {analysis_error}",
                }
            )
            continue

        metrics = _hardware_multi_file_metrics(
            analysis,
            len(dataframe.index),
        )
        hardware_records_analyzed += metrics["hardware_records"]
        test_cases_executed += metrics["test_cases_executed"]
        file_analyses.append(
            {
                "filename": filename,
                "status": "analyzed",
                "row_count": len(dataframe.index),
                "analysis_type": analysis.get("analysis_type"),
                "summary": str(analysis.get("summary") or ""),
                "metrics": metrics,
                "warnings": analysis.get("warnings") or [],
                "analysis": jsonable_encoder(analysis),
            }
        )

    files_analyzed = sum(
        item["status"] == "analyzed" for item in file_analyses
    )
    files_failed = sum(item["status"] == "failed" for item in file_analyses)
    files_incompatible = sum(
        item["status"] == "incompatible" for item in file_analyses
    )
    if files_analyzed == 0:
        status_value = "failed"
    elif files_failed or files_incompatible:
        status_value = "completed_with_warnings"
    else:
        status_value = "completed"

    return {
        "analysis_type": "hardware_multi_file",
        "status": status_value,
        "summary": (
            f"Đã phân tích {files_analyzed}/{len(upload_results)} file theo "
            "đúng miền dữ liệu."
        ),
        "merge_note": (
            "Inventory phần cứng và workbook bộ ca kiểm thử có cấu trúc khác "
            "nhau nên không nối dòng; kết quả được tổng hợp ở cấp báo cáo "
            "riêng theo từng file."
        ),
        "files_processed": len(upload_results),
        "files_analyzed": files_analyzed,
        "files_failed": files_failed,
        "files_incompatible": files_incompatible,
        "hardware_records_analyzed": hardware_records_analyzed,
        "test_cases_executed": test_cases_executed,
        "dataset_id": None,
        "file_analyses": file_analyses,
        "multi_dataset_profile": profile_multiple_datasets(upload_results),
    }


@router.post(
    "/analyze-multiple",
    dependencies=[
        Depends(
            rate_limit_dependency(
                "hardware-multi-file-analysis",
                limit=10,
                window_seconds=60,
            )
        )
    ],
)
async def analyze_hardware_multiple(
    files: list[UploadFile] = File(
        ...,
        description="Upload 2–10 file CSV, XLSX, PDF, DOCX, JSON, XML, TXT, LOG, HTML, PNG/JPG hoặc Parquet.",
        json_schema_extra={
            "items": {
                "type": "string",
                "format": "binary",
            }
        },
    ),
    db: Session = Depends(get_db),
    user: AlertUser = Depends(get_current_user),
):
    """Analyze multiple uploads using the matching dataset workflow."""
    if len(files) < 2:
        raise HTTPException(
            status_code=400,
            detail="Vui lòng tải lên ít nhất hai file dữ liệu.",
        )

    if len(files) > MAX_MULTIPLE_FILES:
        raise HTTPException(
            status_code=400,
            detail=f"Chỉ hỗ trợ tối đa {MAX_MULTIPLE_FILES} file mỗi lần.",
        )

    known_sizes = [file.size for file in files]
    if all(size is not None for size in known_sizes) and sum(
        size or 0 for size in known_sizes
    ) > MAX_MULTIPLE_TOTAL_SIZE:
        raise HTTPException(
            status_code=413,
            detail=(
                "Tổng dung lượng tải lên không được vượt quá 25MB mỗi lần."
            ),
        )

    upload_results = []
    total_uploaded_bytes = 0
    total_rows = 0

    for file in files:
        filename = file.filename or "File không tên"
        try:
            remaining_size = MAX_MULTIPLE_TOTAL_SIZE - total_uploaded_bytes
            content = await _read_upload_content_with_limit(
                file,
                min(MAX_FILE_SIZE, remaining_size),
            )
            total_uploaded_bytes += len(content)
            dataframe = await run_in_threadpool(
                _parse_hardware_content,
                filename,
                content,
                allow_documents=True,
            )
        except HTTPException as error:
            if error.status_code == 413 and "Tổng dung lượng" in str(error.detail):
                raise
            upload_results.append(
                {
                    "filename": filename,
                    "error": error.detail,
                }
            )
        except Exception as error:
            logger.exception(
                "Could not read uploaded hardware file %r",
                file.filename,
            )
            upload_results.append(
                {
                    "filename": filename,
                    "error": f"Không thể đọc file: {error}",
                }
            )
        else:
            total_rows += len(dataframe.index)
            dataframe.attrs["source_sha256"] = hashlib.sha256(
                content
            ).hexdigest()
            dataframe.attrs["source_filename"] = filename
            if total_rows > MAX_MULTIPLE_TOTAL_ROWS:
                raise HTTPException(
                    status_code=413,
                    detail=(
                        "Tổng số dòng vượt quá giới hạn "
                        f"{MAX_MULTIPLE_TOTAL_ROWS:,} dòng mỗi lần."
                    ),
                )
            upload_results.append(
                {
                    "filename": filename,
                    "dataframe": dataframe,
                    "content": content,
                }
            )

    if await _is_hardware_multi_file_request(upload_results):
        return await _analyze_hardware_multi_files(upload_results)

    result = normalize_hardware_files(upload_results)
    merged = merge_normalized_hardware_files(result)
    try:
        dataset_id = (
            store_merged_hardware_dataset(
                merged.dataframe,
                owner_user_id=user.id,
                db=db,
            )
            if merged.report["files_merged"] > 0
            else None
        )
    except DatasetCacheCapacityError as error:
        raise HTTPException(status_code=413, detail=str(error)) from error
    normalized_files = []
    for prepared_file, file_report in zip(
        result.files,
        merged.report["file_reports"],
    ):
        dataframe = prepared_file.dataframe
        preview = []
        if dataframe is not None:
            for row in dataframe.head(5).to_dict(orient="records"):
                preview_row = {}
                for column, value in row.items():
                    preview_row[column] = _json_safe_cell(value)
                preview.append(preview_row)

        normalized_files.append(
            {
                "filename": prepared_file.filename,
                "status": file_report["status"],
                "source_column": prepared_file.report.get("source_column"),
                "row_count": prepared_file.report["rows_read"],
                "columns": dataframe.columns.tolist()
                if dataframe is not None
                else [],
                "preview": preview,
            }
        )

    multi_dataset_profile = profile_multiple_datasets(upload_results)
    multi_dataset_profile["join_policy"]["row_append_merge_performed"] = (
        merged.report["files_merged"] > 0
    )
    return {
        "analysis_type": "manufacturing_multi_file",
        **result.report,
        **merged.report,
        "file_count": len(result.files),
        "dataset_id": dataset_id,
        "dataset_cache_ttl_seconds": (
            DATASET_CACHE_TTL_SECONDS if dataset_id else None
        ),
        "total_rows": sum(
            item.report["rows_read"] for item in result.files
        ),
        "merged_rows": [
            {
                column: _json_safe_cell(value)
                for column, value in row.items()
            }
            for row in merged.dataframe.head(
                MAX_MERGED_RESPONSE_ROWS
            ).to_dict(orient="records")
        ],
        "merged_rows_truncated": (
            len(merged.dataframe.index) > MAX_MERGED_RESPONSE_ROWS
        ),
        "files": normalized_files,
        "multi_dataset_profile": multi_dataset_profile,
    }


@router.post("/trends")
async def analyze_hardware_trend(
    request: HardwareTrendRequest,
    db: Session = Depends(get_db),
    user: AlertUser = Depends(get_current_user),
):
    dataframe = get_merged_hardware_dataset(
        request.dataset_id,
        user_id=user.id,
        is_admin=user.role == "admin",
        db=db,
    )
    if dataframe is None:
        raise HTTPException(
            status_code=404,
            detail=(
                "Không tìm thấy dataset hoặc dataset đã hết hạn. "
                "Vui lòng gộp lại các file để nhận dataset_id mới."
            ),
        )

    try:
        result = analyze_hardware_trends(
            dataframe,
            granularity=request.granularity,
            start_date=request.start_date,
            end_date=request.end_date,
        )
    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error),
        ) from error

    try:
        result["ai_analysis"] = analyze_hardware_trends_with_ai(result)
        result["ai_status"] = "available"
    except Exception as exc:
        logger.exception(
            "Hardware trend AI analysis failed: %s",
            str(exc),
        )
        if hasattr(exc, "message"):
            logger.error(
                "Gemini API error detail: %s",
                exc.message,
            )
        result["ai_analysis"] = None
        result["ai_status"] = "unavailable"
        result["ai_error"] = TREND_AI_UNAVAILABLE_MESSAGE

    _save_hardware_history_safely(
        db,
        creator_user_id=user.id,
        analysis_type="hardware_trends",
        title="Phân tích xu hướng phần cứng",
        dataset_id=request.dataset_id,
        result_data=result,
    )
    return result


@router.post("/evaluate-intervention")
def evaluate_hardware_intervention_endpoint(
    request: HardwareInterventionRequest,
    db: Session = Depends(get_db),
    user: AlertUser = Depends(get_current_user),
) -> dict[str, Any]:
    dataframe = get_merged_hardware_dataset(
        request.dataset_id,
        user_id=user.id,
        is_admin=user.role == "admin",
        db=db,
    )
    if dataframe is None:
        raise HTTPException(
            status_code=404,
            detail=(
                "Không tìm thấy dataset hoặc dataset đã hết hạn. "
                "Vui lòng gộp lại các file để nhận dataset_id mới."
            ),
        )

    try:
        result = evaluate_hardware_intervention(
            dataframe,
            before_start_date=request.before_start_date,
            before_end_date=request.before_end_date,
            after_start_date=request.after_start_date,
            after_end_date=request.after_end_date,
            model=request.model,
        )
    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error),
        ) from error

    try:
        result["ai_explanation"] = explain_hardware_intervention(result)
        result["ai_status"] = "available"
    except Exception:
        logger.exception("Hardware intervention AI explanation failed")
        result["ai_status"] = "unavailable"
        result["ai_error"] = AI_UNAVAILABLE_MESSAGE

    _save_hardware_history_safely(
        db,
        creator_user_id=user.id,
        analysis_type="hardware_intervention",
        title="Đánh giá hiệu quả can thiệp sản xuất",
        dataset_id=request.dataset_id,
        result_data=result,
    )
    return result
