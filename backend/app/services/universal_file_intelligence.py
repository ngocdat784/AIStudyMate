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

from app.services.telemetry_interoperability import (
    detect_telemetry_source_profiles,
    extract_document_metadata,
    normalize_telemetry_frames,
    validate_instance_against_schema,
    validate_telemetry_records,
)


SUPPORTED_EXTENSIONS = {
    ".xlsx", ".csv", ".pdf", ".docx", ".json", ".xml", ".txt",
    ".log", ".html", ".htm", ".png", ".jpg", ".jpeg", ".parquet",
    ".prom", ".metrics", ".openmetrics",
}

_UNIT_PATTERN = re.compile(
    r"(?:°[cf]|%|rpm|mhz|mt/s|ghz|gb/s|gt/s|mb/s|"
    r"gib|mib|kib|gb|mb|tb|w|v|a|mv|ma|kw|hz|kib|mib|tib|"
    r"deg(?:ree)?s?\s*[°]?[cf]|celsius|fahrenheit|cel|by|"
    r"wh|kwh|mwh|j|kj|s|ms|min|h|count|counts|percent|"
    r"revolutions per minute|megatransfers/s|gigatransfers/s)",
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
    source_columns = [
        column
        for column in dataframe.columns
        if not str(column).startswith("_source_")
    ]
    for column in source_columns:
        column_name = str(column)
        normalized_column = re.sub(
            r"[\W]+",
            "_",
            column_name.strip().casefold(),
        ).strip("_")
        values = [
            value
            for value in dataframe[column].tolist()
            if value is not None
            and not (
                pd.api.types.is_scalar(value)
                and bool(pd.isna(value))
            )
            and str(value).strip() not in {"", "-", "n/a", "N/A"}
        ]
        header_unit = re.search(r"[\[(]([^\])]+)[\])]\s*$", column_name)
        if header_unit and _UNIT_PATTERN.fullmatch(header_unit.group(1).strip()):
            units = [header_unit.group(1).strip().casefold()]
        elif normalized_column in {
            "unit",
            "units",
            "uom",
            "measurement_unit",
            "reading_unit",
            "metric_unit",
        }:
            units = sorted({
                str(value).strip().casefold()
                for value in values
                if _UNIT_PATTERN.fullmatch(str(value).strip())
            })
        else:
            units = []
        types: set[str] = set()
        for value in values:
            text = str(value).strip()
            if re.fullmatch(r"[+-]?\d+(?:\.\d+)?", text):
                types.add("integer" if re.fullmatch(r"[+-]?\d+", text) else "number")
            elif re.search(r"\d{4}-\d{2}-\d{2}", text):
                types.add("datetime")
            elif re.fullmatch(r"(?:true|false|yes|no|on|off)", text, re.I):
                types.add("boolean")
            else:
                types.add("string")
        if re.search(r"\b(version|bios|smbios|firmware)\b", column_name, re.I) and (
            values
            and all(
                re.fullmatch(r"[vV]?\d+(?:\.\d+)+(?:[-+][\w.-]+)?", str(value).strip())
                for value in values
            )
        ):
            inferred_type = "version"
        elif types == {"integer", "number"}:
            inferred_type = "number"
        elif len(types) == 1:
            inferred_type = next(iter(types))
        elif types:
            inferred_type = "mixed"
        else:
            inferred_type = "unknown"
        columns.append({
            "name": column_name,
            "inferred_type": inferred_type,
            "units": units,
            "nonempty_values": len(values),
            "missing_values": int(
                dataframe[column].isna().sum()
                + dataframe[column].astype(str).str.strip().eq("").sum()
            ),
        })
    quality_frame = dataframe[source_columns]
    return {
        "source": source,
        "source_sheet": dataframe.attrs.get("source_sheet"),
        "table_index": table_index,
        "header_row": header_row,
        "row_count": len(dataframe.index),
        "column_count": len(source_columns),
        "headers": [str(column) for column in source_columns],
        "columns": columns,
        "duplicate_rows": int(
            quality_frame.apply(
                lambda row: repr(tuple(
                    (type(value).__name__, repr(value))
                    for value in row
                )),
                axis=1,
            ).duplicated().sum()
        ),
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
    lines = [
        line
        for line in text.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ][:50]
    totals = {
        delimiter: sum(line.count(delimiter) for line in lines)
        for delimiter in candidates
    }
    return max(candidates, key=lambda delimiter: totals[delimiter])


def detect_delimited_header(lines: list[str], delimiter: str) -> int | None:
    candidates: list[tuple[tuple[int, int, int, int], int]] = []
    for row_index, line in enumerate(lines):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            cells = next(csv.reader([line], delimiter=delimiter, quotechar='"'))
        except csv.Error:
            continue
        nonempty = [cell.strip() for cell in cells if cell.strip()]
        if len(nonempty) < 2:
            continue

        following_rows = 0
        for following in lines[row_index + 1:]:
            if not following.strip() or following.lstrip().startswith("#"):
                continue
            try:
                following_cells = next(
                    csv.reader(
                        [following],
                        delimiter=delimiter,
                        quotechar='"',
                    )
                )
            except csv.Error:
                break
            if len(following_cells) != len(cells):
                if following_rows:
                    break
                continue
            if any(cell.strip() for cell in following_cells):
                following_rows += 1
            if following_rows >= 5:
                break

        textual_cells = sum(
            not re.fullmatch(r"[+-]?\d+(?:\.\d+)?", cell)
            for cell in nonempty
        )
        score = (
            following_rows,
            textual_cells,
            len(nonempty),
            -row_index,
        )
        candidates.append((score, row_index))

    if not candidates:
        return None
    return max(candidates, key=lambda item: item[0])[1]


def _parse_delimited(content: bytes) -> list[pd.DataFrame]:
    text = _decode_text(content)
    if not text.strip():
        return []
    lines = text.splitlines()
    delimiter = _detect_delimiter(text)
    header_index = detect_delimited_header(lines, delimiter)
    metadata_lines = [
        line.strip()
        for line_index, line in enumerate(lines)
        if line.strip().startswith("#")
        and (header_index is None or line_index < header_index)
    ]
    if header_index is None:
        usable_lines = [
            line for line in lines
            if not line.lstrip().startswith("#")
        ]
        try:
            raw = pd.read_csv(
                io.StringIO("\n".join(usable_lines)),
                sep=delimiter,
                header=None,
                dtype=object,
                engine="python",
                keep_default_na=False,
                na_values=[""],
                nrows=100_000,
            )
        except Exception:
            return [pd.DataFrame({"Document_Text": [line for line in lines if line.strip()]})]
        header_row = _detect_header_row(raw)
        if header_row is None:
            headers = _unique_headers([f"Column_{index + 1}" for index in range(raw.shape[1])])
            raw.columns = headers
            frame = raw.dropna(how="all").reset_index(drop=True)
            frame.attrs["document_metadata_lines"] = metadata_lines
            frame.attrs["header_row"] = None
            return [frame]
        raw.columns = _unique_headers(raw.iloc[header_row].tolist())
        frame = raw.iloc[header_row + 1:].dropna(how="all").reset_index(drop=True)
        frame.attrs["document_metadata_lines"] = metadata_lines
        frame.attrs["header_row"] = header_row
        return [frame]

    usable_text = "\n".join(lines[header_index:])
    try:
        raw = pd.read_csv(
            io.StringIO(usable_text),
            sep=delimiter,
            header=0,
            dtype=object,
            engine="python",
            keep_default_na=False,
            na_values=[""],
            nrows=100_000,
        )
    except Exception:
        return [pd.DataFrame({"Document_Text": [line for line in lines if line.strip()]})]
    raw.columns = _unique_headers([str(column).strip() for column in raw.columns])
    frame = raw.dropna(how="all").reset_index(drop=True)
    frame.attrs["document_metadata_lines"] = metadata_lines
    frame.attrs["header_row"] = header_index
    return [frame]


def _expand_nested_json_arrays(dataframe: pd.DataFrame) -> pd.DataFrame:
    expanded = dataframe
    while True:
        array_column = next(
            (
                str(column)
                for column in expanded.columns
                if any(
                    isinstance(value, list)
                    and value
                    and any(isinstance(item, dict) for item in value)
                    for value in expanded[column].tolist()
                )
            ),
            None,
        )
        if array_column is None:
            return expanded

        expanded = expanded.explode(array_column, ignore_index=True)
        nested_values = [
            value if isinstance(value, dict) else {}
            for value in expanded[array_column].tolist()
        ]
        nested = pd.json_normalize(nested_values, sep=".")
        nested.columns = [
            f"{array_column}.{column}"
            for column in nested.columns
        ]
        expanded = pd.concat(
            [
                expanded.drop(columns=[array_column]).reset_index(drop=True),
                nested.reset_index(drop=True),
            ],
            axis=1,
        )


def _parse_json(content: bytes) -> list[pd.DataFrame]:
    payload = json.loads(_decode_text(content))
    resource_metrics = payload.get("resourceMetrics") if isinstance(payload, dict) else None
    if isinstance(resource_metrics, list):
        def otel_attributes(value: Any) -> dict[str, Any]:
            if isinstance(value, dict):
                return value
            if not isinstance(value, list):
                return {}
            attributes: dict[str, Any] = {}
            for item in value:
                if not isinstance(item, dict) or not isinstance(item.get("key"), str):
                    continue
                attribute_value = item.get("value")
                if isinstance(attribute_value, dict) and len(attribute_value) == 1:
                    attribute_value = next(iter(attribute_value.values()))
                attributes[item["key"]] = attribute_value
            return attributes

        rows: list[dict[str, Any]] = []
        for resource_metric in resource_metrics:
            if not isinstance(resource_metric, dict):
                continue
            resource = resource_metric.get("resource")
            resource_attributes = (
                otel_attributes(resource.get("attributes", []))
                if isinstance(resource, dict)
                else {}
            )
            for scope_metric in resource_metric.get("scopeMetrics", []):
                if not isinstance(scope_metric, dict):
                    continue
                scope = scope_metric.get("scope")
                scope_name = scope.get("name") if isinstance(scope, dict) else None
                scope_version = scope.get("version") if isinstance(scope, dict) else None
                for metric in scope_metric.get("metrics", []):
                    if not isinstance(metric, dict) or not isinstance(metric.get("name"), str):
                        continue
                    for data_type in (
                        "gauge",
                        "sum",
                        "histogram",
                        "exponentialHistogram",
                        "summary",
                    ):
                        container = metric.get(data_type)
                        if not isinstance(container, dict):
                            continue
                        temporality_value = container.get("aggregationTemporality")
                        temporality = {
                            1: "delta",
                            2: "cumulative",
                            "AGGREGATION_TEMPORALITY_DELTA": "delta",
                            "AGGREGATION_TEMPORALITY_CUMULATIVE": "cumulative",
                        }.get(temporality_value, "unspecified")
                        data_points = container.get("dataPoints", [])
                        if not isinstance(data_points, list):
                            continue
                        for point in data_points:
                            if not isinstance(point, dict):
                                continue
                            if data_type in {"gauge", "sum"}:
                                value = point.get("asInt", point.get("asDouble"))
                            else:
                                value = {
                                    key: point[key]
                                    for key in (
                                        "count",
                                        "sum",
                                        "min",
                                        "max",
                                        "explicitBounds",
                                        "bucketCounts",
                                        "quantileValues",
                                        "scale",
                                        "zeroCount",
                                        "zeroThreshold",
                                        "positive",
                                        "negative",
                                    )
                                    if key in point
                                }
                            rows.append({
                                "Metric Name": metric["name"],
                                "Value": value,
                                "Unit": metric.get("unit"),
                                "Timestamp": point.get(
                                    "timeUnixNano",
                                    point.get("time"),
                                ),
                                "Start Timestamp": point.get("startTimeUnixNano"),
                                "Metric Type": data_type,
                                "Temporality": temporality,
                                "Monotonic": container.get("isMonotonic"),
                                "Metric Attributes": otel_attributes(
                                    point.get("attributes", [])
                                ),
                                "Resource Attributes": resource_attributes,
                                "Scope Name": scope_name,
                                "Scope Version": scope_version,
                                "Schema URL": scope_metric.get(
                                    "schemaUrl",
                                    resource_metric.get("schemaUrl"),
                                ),
                                "Raw Data Point": point,
                            })
        frame = pd.DataFrame(rows)
        frame.attrs["opentelemetry_json"] = True
        return [frame]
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
        frame = pd.json_normalize(payload, sep=".")
        return [_expand_nested_json_arrays(frame)]
    return [pd.DataFrame({"Value": [payload]})]


def _parse_prometheus(content: bytes) -> list[pd.DataFrame]:
    lines = _decode_text(content).splitlines()
    metric_types: dict[str, str] = {}
    metric_units: dict[str, str] = {}
    metric_help: dict[str, str] = {}
    samples: list[dict[str, Any]] = []

    def parse_labels(text: str) -> dict[str, str]:
        labels: dict[str, str] = {}
        position = 0
        pattern = re.compile(
            r'\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*=\s*"((?:\\.|[^"\\])*)"\s*'
        )
        while position < len(text):
            match = pattern.match(text, position)
            if match is None:
                raise ValueError("Invalid Prometheus label set.")
            label_value = re.sub(
                r'\\([\\n"])',
                lambda escape: {
                    "\\": "\\",
                    "n": "\n",
                    '"': '"',
                }[escape.group(1)],
                match.group(2),
            )
            labels[match.group(1)] = label_value
            position = match.end()
            if position == len(text):
                break
            if text[position] != ",":
                raise ValueError("Invalid Prometheus label separator.")
            position += 1
        return labels

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        metadata = re.match(
            r"^#\s+(HELP|TYPE|UNIT)\s+([a-zA-Z_:][a-zA-Z0-9_:]*)(?:\s+(.*))?$",
            stripped,
        )
        if metadata:
            kind, metric_name, detail = metadata.groups()
            if kind == "TYPE" and detail:
                metric_types[metric_name] = detail.casefold()
            elif kind == "UNIT" and detail:
                metric_units[metric_name] = detail
            elif kind == "HELP" and detail:
                metric_help[metric_name] = detail
            continue
        if stripped.startswith("#"):
            continue

        sample_head = re.match(r"^([a-zA-Z_:][a-zA-Z0-9_:]*)(.*)$", stripped)
        if sample_head is None:
            raise ValueError("Invalid Prometheus sample line.")
        metric_name, remainder = sample_head.groups()
        labels: dict[str, str] = {}
        if remainder.startswith("{"):
            in_quotes = False
            escaped = False
            closing = None
            for position, character in enumerate(remainder[1:], start=1):
                if escaped:
                    escaped = False
                elif character == "\\" and in_quotes:
                    escaped = True
                elif character == '"':
                    in_quotes = not in_quotes
                elif character == "}" and not in_quotes:
                    closing = position
                    break
            if closing is None:
                raise ValueError("Unterminated Prometheus label set.")
            labels = parse_labels(remainder[1:closing])
            remainder = remainder[closing + 1:]
        sample_text = re.split(r"\s+#\s+\{", remainder, maxsplit=1)[0].strip()
        value_and_timestamp = sample_text.split()
        if not value_and_timestamp or len(value_and_timestamp) > 2:
            raise ValueError("Invalid Prometheus sample value or timestamp.")
        samples.append({
            "Metric Name": metric_name,
            "Value": value_and_timestamp[0],
            "Timestamp": value_and_timestamp[1] if len(value_and_timestamp) == 2 else None,
            "Unit": metric_units.get(metric_name),
            "Metric Type": metric_types.get(metric_name, "unknown"),
            "Labels": labels,
            "Description": metric_help.get(metric_name),
            "Source Line": line,
        })

    frame = pd.DataFrame(samples)
    frame.attrs["prometheus_exposition"] = True
    return [frame]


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
                frame.attrs["header_row"] = header_row
                frame.attrs["source_sheet"] = worksheet.title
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


def parse_universal_file(
    filename: str,
    content: bytes,
    *,
    json_schema: dict[str, Any] | None = None,
) -> dict[str, Any]:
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
    elif extension in {".prom", ".metrics", ".openmetrics"}:
        frames = _parse_prometheus(content)
    else:
        frames = _parse_text(content)

    prometheus_exposition = any(
        frame.attrs.get("prometheus_exposition") for frame in frames
    )
    opentelemetry_json = any(
        frame.attrs.get("opentelemetry_json") for frame in frames
    )
    profiles: list[dict[str, Any]] = []
    merged_frames: list[pd.DataFrame] = []
    document_metadata_lines: list[str] = []
    for table_index, frame in enumerate(frames, start=1):
        if frame is None or frame.empty:
            continue
        document_metadata_lines.extend(
            str(line)
            for line in frame.attrs.get("document_metadata_lines", [])
        )
        frame_attributes = dict(frame.attrs)
        frame = frame.reset_index(drop=True)
        frame.attrs.update(frame_attributes)
        merged_frames.append(frame)
        profiles.append(
            _table_profile(
                frame,
                source=filename,
                table_index=table_index,
                header_row=frame.attrs.get("header_row", 0),
            )
        )
    merged = (
        pd.concat(merged_frames, ignore_index=True, sort=False)
        if merged_frames
        else pd.DataFrame()
    )
    document_metadata = extract_document_metadata(merged_frames)
    source_profiles = detect_telemetry_source_profiles(
        filename,
        merged_frames,
        prometheus_exposition=prometheus_exposition,
        opentelemetry_json=opentelemetry_json,
    )
    telemetry_records = normalize_telemetry_frames(
        merged_frames,
        source_profiles,
        filename=filename,
        document_metadata=document_metadata,
    )
    telemetry = {
        "source_profiles": source_profiles,
        "records": telemetry_records,
        "metadata": document_metadata,
        "resource_attributes": document_metadata["resource_attributes"],
        "collection_timestamp_raw": document_metadata[
            "collection_timestamp_raw"
        ],
        "timestamp_scope": document_metadata["timestamp_scope"],
        "record_validation": validate_telemetry_records(telemetry_records),
        "raw_values_preserved": True,
        "unit_conversion_applied": False,
    }
    input_schema_validation: dict[str, Any] | None = None
    if json_schema is not None:
        if extension == ".json":
            instance = json.loads(_decode_text(content))
        else:
            instance = [
                frame.where(pd.notna(frame), None).to_dict(orient="records")
                for frame in merged_frames
            ]
        input_schema_validation = validate_instance_against_schema(
            instance,
            json_schema,
        )
    text = _decode_text(content) if extension in {".txt", ".log", ".html", ".htm", ".xml"} else ""
    domain_patterns = {
        "cpu": re.compile(r"\b(cpu|processor|core|thread)\b", re.I),
        "gpu": re.compile(r"\b(gpu|graphics|vulkan|cuda|rocm|nvidia|radeon)\b", re.I),
        "memory": re.compile(r"\b(memory|ram|dram|ddr[0-9]?|lpddr|gddr|hbm|spd)\b", re.I),
        "temperature": re.compile(r"\b(temp|temperature|thermal)\b", re.I),
        "voltage": re.compile(r"\b(voltage|volt|vdd)\b", re.I),
        "motherboard": re.compile(r"\b(motherboard|baseboard|bios|uefi|chipset)\b", re.I),
        "storage": re.compile(r"\b(storage|nvme|ssd|hdd|smart|sas|sata|scsi)\b", re.I),
        "connectivity": re.compile(r"\b(pcie|pci express|usb|thunderbolt|sdio|ethernet)\b", re.I),
        "power_thermal": re.compile(r"\b(fan|pump|power supply|psu|thermal|humidity|watt|rpm)\b", re.I),
        "telemetry": re.compile(r"\b(sensor|telemetry|hwmon|sysfs|prometheus|opentelemetry|hwinfo)\b", re.I),
    }
    detected_domains: set[str] = set()
    for frame in merged_frames:
        for column in frame.columns:
            values = [str(column), *(str(value) for value in frame[column].tolist())]
            for domain, pattern in domain_patterns.items():
                if any(pattern.search(value) for value in values):
                    detected_domains.add(domain)
    domains = sorted(detected_domains)
    return {
        "filename": filename,
        "extension": extension,
        "supported": True,
        "table_count": len(profiles),
        "row_count": len(merged.index),
        "column_count": len({
            header
            for profile in profiles
            for header in profile["headers"]
        }),
        "detected_domains": domains,
        "document_structure": {
            "type": "tabular" if profiles else "unstructured",
            "tables": profiles,
            "source_text_length": len(text),
            "metadata_lines": list(dict.fromkeys(document_metadata_lines)),
        },
        "preservation": {
            "raw_values_preserved": True,
            "source_filename": filename,
        },
        "telemetry": telemetry,
        "input_schema_validation": input_schema_validation,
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
