from __future__ import annotations

import csv
import io
import json
import re
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pandas as pd
from PIL import Image
from pypdf import PdfReader
from docx import Document
from openpyxl import load_workbook


SUPPORTED_EXTENSIONS = {
    ".xlsx", ".csv", ".pdf", ".docx", ".json", ".xml", ".txt",
    ".log", ".html", ".htm", ".png", ".jpg", ".jpeg", ".parquet",
}

_UNIT_PATTERN = re.compile(
    r"(?:°[cCfF]|%|rpm|mhz|mt/s|ghz|gb/s|gt/s|mb/s|"
    r"gb|mb|tb|w|v|a|celsius|fahrenheit)\b",
    re.I,
)


def _unique_headers(values: list[Any]) -> list[str]:
    headers: list[str] = []
    seen: dict[str, int] = {}
    for index, value in enumerate(values):
        base = (
            str(value).strip()
            if value is not None
            and not pd.isna(value)
            and str(value).strip()
            else f"Column_{index + 1}"
        )
        seen[base] = seen.get(base, 0) + 1
        headers.append(base if seen[base] == 1 else f"{base}__{seen[base]}")
    return headers


def _detect_header_row(raw: pd.DataFrame) -> int | None:
    if raw.empty:
        return None
    best: tuple[int, int, int] | None = None
    best_row: int | None = None
    for row_index in range(min(len(raw.index), 30)):
        values = raw.iloc[row_index].tolist()
        nonempty = [
            str(value).strip()
            for value in values
            if value is not None and not pd.isna(value) and str(value).strip()
        ]
        if len(nonempty) < 2:
            continue
        text_ratio = sum(
            not re.fullmatch(r"[+-?(]?[0-9.,/%]+", value)
            for value in nonempty
        ) / len(nonempty)
        following = 0
        for next_index in range(row_index + 1, min(len(raw.index), row_index + 6)):
            filled = sum(
                value is not None
                and not pd.isna(value)
                and bool(str(value).strip())
                for value in raw.iloc[next_index].tolist()
            )
            if filled >= 2:
                following += 1
        score = (int(text_ratio >= 0.5), following, len(nonempty))
        if best is None or score > best:
            best = score
            best_row = row_index
    return best_row


def _table_profile(
    dataframe: pd.DataFrame,
    *,
    source: str,
    table_index: int,
    header_row: int | None,
) -> dict[str, Any]:
    columns: list[dict[str, Any]] = []
    for column in dataframe.columns:
        values = [
            value
            for value in dataframe[column].tolist()
            if value is not None
            and not pd.isna(value)
            and str(value).strip() not in {"", "-", "n/a", "N/A"}
        ]
        units = sorted({
            unit.casefold()
            for value in values
            for match in _UNIT_PATTERN.findall(str(value))
            for unit in [match]
        })
        types: set[str] = set()
        for value in values:
            text = str(value).strip()
            if re.fullmatch(r"[+-]?\d+(?:\.\d+)?", text):
                types.add("number")
            elif re.search(r"\d{4}-\d{2}-\d{2}", text):
                types.add("datetime")
            elif re.fullmatch(r"(?:true|false|yes|no|on|off)", text, re.I):
                types.add("boolean")
            else:
                types.add("string")
        if len(types) == 1:
            inferred_type = next(iter(types))
        elif types:
            inferred_type = "mixed"
        else:
            inferred_type = "unknown"
        columns.append({
            "name": str(column),
            "inferred_type": inferred_type,
            "units": units,
            "nonempty_values": len(values),
        })
    return {
        "source": source,
        "table_index": table_index,
        "header_row": header_row,
        "row_count": len(dataframe.index),
        "column_count": len(dataframe.columns),
        "headers": [str(column) for column in dataframe.columns],
        "columns": columns,
        "raw_values_preserved": True,
    }


def _decode_text(content: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-16", "cp1258", "latin-1"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", errors="replace")


def _detect_delimiter(text: str) -> str:
    candidates = (";", ",", "\t", "|")
    totals = {
        delimiter: sum(line.count(delimiter) for line in text.splitlines()[:50])
        for delimiter in candidates
    }
    return max(candidates, key=lambda delimiter: totals[delimiter])


def _parse_delimited(content: bytes) -> list[pd.DataFrame]:
    text = _decode_text(content)
    if not text.strip():
        return []
    lines = text.splitlines()
    delimiter = _detect_delimiter(text)
    header_index = None
    for index, line in enumerate(lines):
        if line.count(delimiter) >= 1:
            parts = next(
                csv.reader(
                    [line],
                    delimiter=delimiter,
                    quotechar='"',
                )
            )
            if len(parts) >= 2:
                header_index = index
                break
    if header_index is None:
        try:
            raw = pd.read_csv(
                io.StringIO(text),
                sep=delimiter,
                header=None,
                dtype=object,
                engine="python",
                nrows=100_000,
            )
        except Exception:
            return [pd.DataFrame({"Document_Text": [line for line in lines if line.strip()]})]
        header_row = _detect_header_row(raw)
        if header_row is None:
            headers = _unique_headers([f"Column_{index + 1}" for index in range(raw.shape[1])])
            raw.columns = headers
            return [raw.dropna(how="all").reset_index(drop=True)]
        raw.columns = _unique_headers(raw.iloc[header_row].tolist())
        return [raw.iloc[header_row + 1:].dropna(how="all").reset_index(drop=True)]

    usable_text = "\n".join(lines[header_index:])
    try:
        raw = pd.read_csv(
            io.StringIO(usable_text),
            sep=delimiter,
            header=0,
            dtype=object,
            engine="python",
            nrows=100_000,
        )
    except Exception:
        return [pd.DataFrame({"Document_Text": [line for line in lines if line.strip()]})]
    raw.columns = _unique_headers([str(column).strip() for column in raw.columns])
    return [raw.dropna(how="all").reset_index(drop=True)]


def _parse_json(content: bytes) -> list[pd.DataFrame]:
    payload = json.loads(_decode_text(content))
    if isinstance(payload, list):
        if payload and isinstance(payload[0], dict):
            return [pd.json_normalize(payload)]
        return [pd.DataFrame({"Value": payload})]
    if isinstance(payload, dict):
        for key in ("data", "items", "records", "devices", "components"):
            nested = payload.get(key)
            if isinstance(nested, list) and nested and isinstance(nested[0], dict):
                frame = pd.json_normalize(nested)
                frame.attrs["source_container"] = key
                return [frame]
        frame = pd.json_normalize(payload)
        return [frame]
    return [pd.DataFrame({"Value": [payload]})]


def _local_xml_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _parse_xml(content: bytes) -> list[pd.DataFrame]:
    root = ET.fromstring(content)
    rows: list[dict[str, Any]] = []
    for element in root.iter():
        if len(element):
            continue
        path_parts = [
            _local_xml_name(parent.tag)
            for parent in root.iter()
            if parent is element
        ]
        row = dict(element.attrib)
        row[_local_xml_name(element.tag)] = element.text.strip() if element.text and element.text.strip() else None
        rows.append(row)
    if not rows:
        record = dict(root.attrib)
        record["text"] = root.text or ""
        return [pd.DataFrame([record])]
    return [pd.DataFrame(rows)]


class _HTMLTableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tables: list[list[list[str]]] = []
        self._table: list[list[str]] | None = None
        self._row: list[str] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "table":
            self._table = []
        elif tag == "tr" and self._table is not None:
            self._row = []
        elif tag in {"td", "th"} and self._row is not None:
            self._cell = []

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag in {"td", "th"} and self._row is not None and self._cell is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._table is not None and self._row is not None:
            if any(cell.strip() for cell in self._row):
                self._table.append(self._row)
            self._row = None
        elif tag == "table" and self._table is not None:
            self.tables.append(self._table)
            self._table = None


def _parse_html(content: bytes) -> list[pd.DataFrame]:
    parser = _HTMLTableParser()
    parser.feed(_decode_text(content))
    frames: list[pd.DataFrame] = []
    for table_index, rows in enumerate(parser.tables):
        if len(rows) < 2:
            continue
        header_row = _detect_header_row(pd.DataFrame(rows))
        if header_row is None:
            headers = _unique_headers([f"Column_{index + 1}" for index in range(len(rows[0]))])
            frame = pd.DataFrame(rows, columns=headers)
        else:
            headers = _unique_headers(rows[header_row])
            frame = pd.DataFrame(rows[header_row + 1:], columns=headers)
        frames.append(frame.dropna(how="all").reset_index(drop=True))
    if frames:
        return frames
    text = re.sub(r"<[^>]+>", "\n", _decode_text(content))
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return []
    if len(lines) > 1:
        return [pd.DataFrame({"Document_Text": lines})]
    return []


def _parse_docx(content: bytes) -> list[pd.DataFrame]:
    document = Document(io.BytesIO(content))
    frames: list[pd.DataFrame] = []
    for table in document.tables:
        rows = [[cell.text.strip() for cell in row.cells] for row in table.rows]
        if len(rows) < 2:
            continue
        raw = pd.DataFrame(rows)
        header_row = _detect_header_row(raw)
        if header_row is None:
            headers = _unique_headers(raw.iloc[0].tolist())
            frame = pd.DataFrame(raw.iloc[1:].values, columns=headers)
        else:
            headers = _unique_headers(raw.iloc[header_row].tolist())
            frame = pd.DataFrame(raw.iloc[header_row + 1:].values, columns=headers)
        frames.append(frame.dropna(how="all").reset_index(drop=True))
    paragraphs = [
        paragraph.text.strip()
        for paragraph in document.paragraphs
        if paragraph.text.strip()
    ]
    if not frames and paragraphs:
        frames.append(pd.DataFrame({"Document_Text": paragraphs}))
    return frames


def _parse_pdf(content: bytes) -> list[pd.DataFrame]:
    reader = PdfReader(io.BytesIO(content))
    frames: list[pd.DataFrame] = []
    text_rows: list[str] = []
    for page in reader.pages:
        text = page.extract_text(extraction_mode="layout") or ""
        text_rows.extend(line for line in text.splitlines() if line.strip())
    for page_index, page in enumerate(reader.pages):
        text = page.extract_text(extraction_mode="layout") or ""
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if not lines:
            continue
        for line_index, line in enumerate(lines):
            parts = re.split(r"\s{2,}|\t|\s*\|\s*", line)
            parts = [part.strip() for part in parts if part.strip()]
            if len(parts) < 2:
                continue
            raw_rows: list[list[str]] = []
            for following in lines[line_index + 1:]:
                following_parts = re.split(r"\s{2,}|\t|\s*\|\s*", following)
                following_parts = [part.strip() for part in following_parts if part.strip()]
                if len(following_parts) != len(parts):
                    break
                raw_rows.append(following_parts)
            if raw_rows:
                frame = pd.DataFrame(raw_rows, columns=_unique_headers(parts))
                frames.append(frame)
                break
    if not frames and text_rows:
        frames.append(pd.DataFrame({"Document_Text": text_rows}))
    return frames


def _parse_image(content: bytes, filename: str) -> list[pd.DataFrame]:
    with Image.open(io.BytesIO(content)) as image:
        image.verify()
    try:
        from app.services.document_table_extractor import extract_document_tables_with_gemini
        frame = extract_document_tables_with_gemini(
            filename,
            content,
            None,
        )
        if frame is not None and not frame.empty:
            return [frame]
    except Exception:
        pass
    with Image.open(io.BytesIO(content)) as image:
        width, height = image.size
        mode = image.mode
    return [pd.DataFrame([{
        "Document_Type": "Image",
        "Width": width,
        "Height": height,
        "Pixel_Mode": mode,
        "Source_Text": "Image OCR not available; dimensions preserved",
    }])]


def _parse_text(content: bytes) -> list[pd.DataFrame]:
    text = _decode_text(content)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return []
    key_value_rows: list[dict[str, str]] = []
    timestamp_rows: list[dict[str, str]] = []
    for line in lines:
        key_value = re.match(r"^\s*([^:=|]+)\s*[:=|]\s*(.+)$", line)
        if key_value:
            key_value_rows.append({
                "Source_Field": key_value.group(1).strip(),
                "Source_Value": key_value.group(2).strip(),
                "Source_Line": line,
            })
        timestamp_match = re.search(
            r"\b\d{4}-\d{2}-\d{2}[T ][0-9:.+-]+\b",
            line,
        )
        if timestamp_match:
            timestamp_rows.append({
                "Timestamp": timestamp_match.group(0),
                "Log_Line": line,
            })
    if timestamp_rows:
        return [pd.DataFrame(timestamp_rows)]
    if key_value_rows:
        return [pd.DataFrame(key_value_rows)]
    return [pd.DataFrame({"Document_Text": lines})]


def _parse_xlsx(content: bytes) -> list[pd.DataFrame]:
    workbook = load_workbook(io.BytesIO(content), data_only=False)
    frames: list[pd.DataFrame] = []
    for worksheet in workbook.worksheets:
        merged_values: dict[tuple[int, int], Any] = {}
        for merged_range in worksheet.merged_cells.ranges:
            min_row, min_col, max_row, max_col = (
                merged_range.min_row,
                merged_range.min_col,
                merged_range.max_row,
                merged_range.max_col,
            )
            top_left = worksheet.cell(min_row, min_col).value
            for row_number in range(min_row, max_row + 1):
                for column_number in range(min_col, max_col + 1):
                    merged_values[(row_number, column_number)] = top_left
        raw = [
            [
                merged_values.get(
                    (row_number, column_number),
                    worksheet.cell(row_number, column_number).value,
                )
                for column_number in range(1, worksheet.max_column + 1)
            ]
            for row_number in range(1, worksheet.max_row + 1)
        ]
        if not raw:
            continue
        width = max((len(row) for row in raw), default=0)
        padded = [row + [None] * (width - len(row)) for row in raw]
        blocks: list[list[list[Any]]] = []
        current: list[list[Any]] = []
        for row in padded:
            is_blank = all(
                value is None or not str(value).strip()
                for value in row
            )
            if is_blank:
                if current:
                    blocks.append(current)
                    current = []
            else:
                current.append(row)
        if current:
            blocks.append(current)
        for block in blocks:
            dataframe = pd.DataFrame(block)
            header_row = _detect_header_row(dataframe)
            if header_row is None:
                continue
            dataframe.columns = _unique_headers(
                dataframe.iloc[header_row].tolist()
            )
            frame = (
                dataframe.iloc[header_row + 1:]
                .dropna(how="all")
                .reset_index(drop=True)
            )
            if not frame.empty:
                frame["_source_sheet"] = worksheet.title
                frame["_source_row_start"] = header_row + 2
                frames.append(frame)
    return frames


def _parse_parquet(content: bytes) -> list[pd.DataFrame]:
    try:
        frame = pd.read_parquet(io.BytesIO(content))
    except Exception as error:
        raise ValueError(
            "Không thể đọc Parquet. Cần cài pyarrow hoặc fastparquet."
        ) from error
    return [frame.reset_index(drop=False)]


def parse_universal_file(filename: str, content: bytes) -> dict[str, Any]:
    extension = Path(filename).suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            "Định dạng file chưa được hỗ trợ. "
            f"Hỗ trợ: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
        )
    if not content:
        raise ValueError("File tải lên đang trống.")

    if extension == ".csv":
        frames = _parse_delimited(content)
    elif extension == ".xlsx":
        frames = _parse_xlsx(content)
    elif extension == ".json":
        frames = _parse_json(content)
    elif extension == ".xml":
        frames = _parse_xml(content)
    elif extension in {".html", ".htm"}:
        frames = _parse_html(content)
    elif extension == ".docx":
        frames = _parse_docx(content)
    elif extension == ".pdf":
        frames = _parse_pdf(content)
    elif extension in {".png", ".jpg", ".jpeg"}:
        frames = _parse_image(content, filename)
    elif extension == ".parquet":
        frames = _parse_parquet(content)
    else:
        frames = _parse_text(content)

    profiles: list[dict[str, Any]] = []
    merged_frames: list[pd.DataFrame] = []
    for table_index, frame in enumerate(frames, start=1):
        if frame is None or frame.empty:
            continue
        frame = frame.reset_index(drop=True)
        merged_frames.append(frame)
        profiles.append(
            _table_profile(
                frame,
                source=filename,
                table_index=table_index,
                header_row=0,
            )
        )
    merged = (
        pd.concat(merged_frames, ignore_index=True, sort=False)
        if merged_frames
        else pd.DataFrame()
    )
    text = _decode_text(content) if extension in {".txt", ".log", ".html", ".htm", ".xml"} else ""
    domains = sorted({
        domain
        for frame in merged_frames
        for column in frame.columns
        for value in frame[column].tolist()
        for domain in [
            "cpu" if re.search(r"\b(cpu|processor|core|thread)\b", str(column), re.I) else "",
            "gpu" if re.search(r"\b(gpu|graphics|vulkan|cuda|rocm)\b", str(column), re.I) else "",
            "memory" if re.search(r"\b(memory|ram|dram|ddr|lpddr|gddr|hbm|spd)\b", str(column), re.I) else "",
            "temperature" if re.search(r"\b(temp|temperature|thermal)\b", str(column), re.I) else "",
            "voltage" if re.search(r"\b(voltage|volt|vdd)\b", str(column), re.I) else "",
            "motherboard" if re.search(r"\b(motherboard|board|baseboard|bios)\b", str(column), re.I) else "",
            "cpu" if re.search(r"\bcpu\b", str(value), re.I) else "",
            "gpu" if re.search(r"\bgpu\b", str(value), re.I) else "",
            "temperature" if re.search(r"\b\d+(?:\.\d+)?\s*(?:c|°c)\b", str(value), re.I) else "",
        ]
        if domain
    })
    return {
        "filename": filename,
        "extension": extension,
        "supported": True,
        "table_count": len(profiles),
        "row_count": len(merged.index),
        "column_count": len(merged.columns),
        "detected_domains": domains,
        "document_structure": {
            "type": "tabular" if profiles else "unstructured",
            "tables": profiles,
            "source_text_length": len(text),
        },
        "preservation": {
            "raw_values_preserved": True,
            "source_filename": filename,
        },
        "frames": [
            {
                "table_index": profile["table_index"],
                "records": merged_frames[index].fillna("").head(1000).to_dict(
                    orient="records"
                ),
            }
            for index, profile in enumerate(profiles)
        ],
    }
