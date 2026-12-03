from __future__ import annotations

import math
import re
import statistics
from collections import defaultdict
from datetime import datetime
from typing import Any

import pandas as pd

from app.services.hardware_knowledge_base import load_knowledge_json
from app.services.telemetry_interoperability import (
    validate_instance_against_schema,
)


_TIMESTAMP_NAMES = {
    "timestamp",
    "timestamp utc",
    "sample time",
    "observed at",
    "date time",
    "datetime",
}
_DEVICE_NAMES = {
    "device",
    "device name",
    "hardware device",
    "device label",
    "component",
    "component name",
    "host",
    "hostname",
}
_BENCHMARK_NAMES = {"benchmark", "benchmark name", "test name"}
_WORKLOAD_NAMES = {"workload", "benchmark workload", "test workload"}
_VERSION_NAMES = {"benchmark version", "test version", "software version"}
_CONDITION_NAMES = {
    "test conditions",
    "test configuration",
    "power mode",
    "resolution",
    "quality preset",
}
_SCORE_NAMES = {"score", "benchmark score", "result score", "performance score"}
_UNIT_NAMES = {"unit", "units", "uom", "measurement unit"}
_VALUE_NAMES = {"value", "reading", "measurement value", "raw value"}
_PROPERTY_NAMES = {"sensor", "metric", "property", "attribute", "measurement"}
_METRIC_NAMES = {
    "fps": ("gpu.frames_per_second", "higher"),
    "frames per second": ("gpu.frames_per_second", "higher"),
    "gpu benchmark score": ("gpu.benchmark_score", "higher"),
    "cpu benchmark score": ("cpu.spec_score", "higher"),
    "benchmark score": ("performance.benchmark_score", "higher"),
    "throughput": ("performance.throughput", "higher"),
    "read throughput": ("storage.read_throughput", "higher"),
    "write throughput": ("storage.write_throughput", "higher"),
    "storage read throughput": ("storage.read_throughput", "higher"),
    "storage write throughput": ("storage.write_throughput", "higher"),
    "latency": ("performance.latency", "lower"),
    "read latency": ("storage.read_latency", "lower"),
    "write latency": ("storage.write_latency", "lower"),
}
_HEALTH_NAMES = {
    "health score",
    "device health score",
    "health percent",
    "health percentage",
    "smart health percent",
    "storage health percent",
    "drive health percent",
    "ssd life remaining",
    "storage life remaining",
    "available spare",
    "available spare percent",
    "available spare percentage",
}
_MIN_REGRESSION_POINTS = 6
_MIN_FORECAST_POINTS = 5
_REGRESSION_SCREENING_PERCENT = 10.0
_FORECAST_STEPS = 3
_MIN_FEEDBACK_SAMPLES = 5


def _normalize(value: Any) -> str:
    text = re.sub(r"\s*[\[(][^\])]+[\])]\s*$", "", str(value).casefold())
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def _source_row(frame: pd.DataFrame, row_index: Any, position: int) -> int:
    if frame.attrs.get("source_rows_are_excel_indices"):
        try:
            return int(row_index) + 1
        except (TypeError, ValueError):
            pass
    return position + 2


def _row_scope(
    row: pd.Series,
    source_id: str,
    host_column: str | None,
) -> str:
    host = _text(row[host_column]) if host_column else None
    return f"host:{host.casefold()}" if host else f"source:{source_id}"


def _header_unit(column: str) -> str | None:
    match = re.search(r"[\[(]([^\])]+)[\])]\s*$", column)
    return match.group(1).strip() if match else None


def _text(value: Any) -> str | None:
    if not pd.api.types.is_scalar(value) or pd.isna(value):
        return None
    result = str(value).strip()
    return result or None


def _number(value: Any) -> float | None:
    parsed = pd.to_numeric(value, errors="coerce")
    if pd.isna(parsed):
        return None
    number = float(parsed)
    return number if math.isfinite(number) else None


def _first_column(
    columns: list[Any],
    aliases: set[str],
) -> str | None:
    for column in columns:
        if _normalize(column) in aliases:
            return str(column)
    return None


def _timestamp(value: Any) -> datetime | None:
    if not pd.api.types.is_scalar(value) or pd.isna(value):
        return None
    parsed = pd.to_datetime(value, errors="coerce", utc=True)
    if pd.isna(parsed):
        return None
    return parsed.to_pydatetime()


def _source_id(source: dict[str, Any], index: int) -> str:
    return str(source.get("source_id") or f"source_{index + 1}")


def _evidence_index(
    analysis: dict[str, Any],
) -> dict[tuple[str, int | None], set[str]]:
    result: dict[tuple[str, int | None], set[str]] = defaultdict(set)
    cross_domain = analysis.get("cross_domain_hardware_intelligence") or {}
    for item in cross_domain.get("evidence", []):
        if not isinstance(item, dict):
            continue
        key = (str(item.get("source_id")), item.get("source_row"))
        if item.get("evidence_id"):
            result[key].add(str(item["evidence_id"]))
    return result


def _analyze_benchmarks(
    sources: list[dict[str, Any]],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    grouped: dict[tuple[str, str, str, str, str | None], list[dict[str, Any]]] = defaultdict(list)
    missing_comparability: list[dict[str, Any]] = []
    for source_index, source in enumerate(sources):
        frame = source.get("dataframe")
        if not isinstance(frame, pd.DataFrame):
            continue
        columns = list(frame.columns)
        benchmark_column = _first_column(columns, _BENCHMARK_NAMES)
        workload_column = _first_column(columns, _WORKLOAD_NAMES)
        version_column = _first_column(columns, _VERSION_NAMES)
        score_column = _first_column(columns, _SCORE_NAMES)
        device_column = _first_column(columns, _DEVICE_NAMES)
        conditions_column = _first_column(columns, _CONDITION_NAMES)
        unit_column = _first_column(columns, _UNIT_NAMES)
        source_id = _source_id(source, source_index)
        if score_column is None:
            continue
        for position, (row_index, row) in enumerate(frame.iterrows()):
            score = _number(row[score_column])
            if score is None:
                continue
            benchmark = _text(row[benchmark_column]) if benchmark_column else None
            workload = _text(row[workload_column]) if workload_column else None
            version = _text(row[version_column]) if version_column else None
            device = _text(row[device_column]) if device_column else None
            conditions = _text(row[conditions_column]) if conditions_column else None
            score_unit = (
                _text(row[unit_column])
                if unit_column
                else _header_unit(score_column)
            )
            if not all((benchmark, workload, version, device, conditions)):
                missing_comparability.append({
                    "source_id": source_id,
                    "source_row": _source_row(frame, row_index, position),
                    "missing": [
                        name
                        for name, value in (
                            ("benchmark", benchmark),
                            ("workload", workload),
                            ("benchmark_version", version),
                            ("device", device),
                            ("test_conditions", conditions),
                        )
                        if value is None
                    ],
                    "status": "not_comparable",
                })
                continue
            key = (
                benchmark.casefold(),
                workload.casefold(),
                version.casefold(),
                conditions.casefold(),
                score_unit.casefold() if score_unit else "",
            )
            grouped[key].append({
                "benchmark": benchmark,
                "workload": workload,
                "benchmark_version": version,
                "test_conditions": conditions,
                "score_unit": score_unit,
                "device": device,
                "score": score,
                "source_id": source_id,
                "source_row": _source_row(frame, row_index, position),
            })

    comparisons = []
    for key, items in sorted(grouped.items()):
        by_device: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for item in items:
            by_device[item["device"]].append(item)
        if len(by_device) < 2:
            continue
        device_results = []
        for device, records in sorted(by_device.items()):
            scores = [item["score"] for item in records]
            device_results.append({
                "device": device,
                "score": round(statistics.median(scores), 4),
                "score_unit": records[0]["score_unit"],
                "run_count": len(scores),
                "source_references": [
                    {
                        "source_id": item["source_id"],
                        "source_row": item["source_row"],
                    }
                    for item in records
                ],
            })
        comparisons.append({
            "benchmark": items[0]["benchmark"],
            "workload": items[0]["workload"],
            "benchmark_version": items[0]["benchmark_version"],
            "test_conditions": items[0]["test_conditions"],
            "score_unit": items[0]["score_unit"],
            "comparability": "matched_declared_conditions",
            "devices": device_results,
            "limitations": [
                "Matched declared labels do not independently verify the benchmark implementation or physical device identity."
            ],
        })

    return ({
        "status": "available" if comparisons else (
            "not_comparable" if missing_comparability else "insufficient_data"
        ),
        "method": "median score per device, grouped by explicit benchmark, workload, version, and test conditions",
        "comparisons": comparisons,
        "not_comparable_records": missing_comparability,
    }, comparisons)


def _collect_performance_series(
    sources: list[dict[str, Any]],
) -> dict[tuple[str, str, str, str], list[dict[str, Any]]]:
    series: dict[tuple[str, str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for source_index, source in enumerate(sources):
        frame = source.get("dataframe")
        if not isinstance(frame, pd.DataFrame) or frame.empty:
            continue
        columns = list(frame.columns)
        timestamp_column = _first_column(columns, _TIMESTAMP_NAMES)
        device_column = _first_column(columns, _DEVICE_NAMES)
        host_column = _first_column(
            columns,
            {"host", "hostname", "system id", "asset tag"},
        )
        if timestamp_column is None:
            continue
        unit_column = _first_column(columns, _UNIT_NAMES)
        source_id = _source_id(source, source_index)
        source_sheet = source.get("source_sheet")
        metric_columns = [
            str(column)
            for column in columns
            if _normalize(column) in _METRIC_NAMES
        ]
        property_column = _first_column(columns, _PROPERTY_NAMES)
        value_column = _first_column(columns, _VALUE_NAMES)
        for position, (row_index, row) in enumerate(frame.iterrows()):
            timestamp = _timestamp(row[timestamp_column])
            if timestamp is None:
                continue
            device = (
                _text(row[device_column])
                if device_column
                else f"{source_id}:{source_sheet or 'data'}"
            )
            scope = _row_scope(row, source_id, host_column)
            source_row = _source_row(frame, row_index, position)
            unit = _text(row[unit_column]) if unit_column else None
            metric_readings = [
                (
                    column,
                    column,
                    None,
                    _number(row[column]),
                    unit or _header_unit(column),
                )
                for column in metric_columns
            ]
            if property_column and value_column:
                label = _text(row[property_column])
                metric_definition = _METRIC_NAMES.get(_normalize(label))
                if metric_definition:
                    metric, direction = metric_definition
                    metric_readings.append((
                        value_column,
                        str(row[property_column]),
                        metric,
                        _number(row[value_column]),
                        unit,
                    ))
            for (
                source_column,
                metric_label,
                metric_override,
                value,
                metric_unit,
            ) in metric_readings:
                if value is None:
                    continue
                if metric_override:
                    metric = metric_override
                    direction = _METRIC_NAMES[_normalize(metric_label)][1]
                else:
                    metric, direction = _METRIC_NAMES.get(
                        _normalize(metric_label),
                        (metric_label, "higher"),
                    )
                series[(scope, device, metric, direction)].append({
                    "timestamp": timestamp,
                    "value": value,
                    "unit": metric_unit,
                    "source_id": source_id,
                    "source_sheet": source_sheet,
                    "source_row": source_row,
                    "source_column": source_column,
                    "source_label_column": (
                        property_column if metric_override else None
                    ),
                    "point_index": position,
                })
    return series


def _regression_and_forecast(
    sources: list[dict[str, Any]],
    evidence_index: dict[tuple[str, int | None], set[str]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    regressions = []
    forecasts = []
    for (scope, device, metric, direction), points in sorted(
        _collect_performance_series(sources).items()
    ):
        points.sort(key=lambda point: point["timestamp"])
        timestamps = sorted({point["timestamp"] for point in points})
        if len(timestamps) < _MIN_FORECAST_POINTS:
            continue
        units = {point["unit"] for point in points}
        if len(units) > 1:
            continue
        by_timestamp: dict[datetime, list[float]] = defaultdict(list)
        for point in points:
            by_timestamp[point["timestamp"]].append(point["value"])
        timestamps = sorted(by_timestamp)
        values = [
            statistics.median(by_timestamp[timestamp])
            for timestamp in timestamps
        ]
        evidence_ids = sorted({
            evidence_id
            for point in points
            for evidence_id in evidence_index.get(
                (point["source_id"], point["source_row"]),
                set(),
            )
        })
        forecast: dict[str, Any] = {
            "system_scope": scope,
            "device": device,
            "metric": metric,
            "unit": next(iter(units)) if units else None,
            "observation_count": len(timestamps),
            "status": (
                "available" if len(points) >= _MIN_FORECAST_POINTS
                else "insufficient_data"
            ),
            "method": "ordinary_least_squares_on_elapsed_time",
            "forecast_steps": _FORECAST_STEPS,
            "forecast_values": [],
            "evidence_ids": evidence_ids,
            "forecast_is_failure_probability": False,
        }
        x_values = [
            (timestamp - timestamps[0]).total_seconds()
            for timestamp in timestamps
        ]
        x_mean = statistics.mean(x_values)
        y_mean = statistics.mean(values)
        denominator = sum((value - x_mean) ** 2 for value in x_values)
        if denominator == 0:
            continue
        slope = (
            sum(
                (x_value - x_mean) * (value - y_mean)
                for x_value, value in zip(x_values, values)
            ) / denominator
            if denominator else 0.0
        )
        forecast["slope_per_observation"] = round(slope, 6)
        cadence_seconds = statistics.median([
            (current - previous).total_seconds()
            for previous, current in zip(timestamps, timestamps[1:])
        ])
        forecast["forecast_values"] = [
            round(
                y_mean + slope * (
                    x_values[-1] + cadence_seconds * step - x_mean
                ),
                6,
            )
            for step in range(1, _FORECAST_STEPS + 1)
        ]
        forecast["direction"] = (
            "increasing"
            if slope > 0
            else "decreasing"
            if slope < 0
            else "stable"
        )
        forecast["limitations"] = [
            "Directional extrapolation only; observation cadence and future operating conditions are assumed unchanged.",
            "No failure probability is estimated.",
        ]
        forecasts.append(forecast)

        if len(points) < _MIN_REGRESSION_POINTS:
            continue
        split = len(values) // 2
        baseline_values = values[:split]
        recent_values = values[split:]
        baseline = statistics.median(baseline_values)
        recent = statistics.median(recent_values)
        if baseline == 0:
            continue
        change_percent = (recent - baseline) / abs(baseline) * 100
        adverse_percent = (
            -change_percent if direction == "higher" else change_percent
        )
        if adverse_percent < _REGRESSION_SCREENING_PERCENT:
            continue
        regressions.append({
            "device": device,
            "system_scope": scope,
            "metric": metric,
            "unit": next(iter(units)) if units else None,
            "baseline_median": round(baseline, 6),
            "recent_median": round(recent, 6),
            "change_percent": round(change_percent, 2),
            "adverse_change_percent": round(adverse_percent, 2),
            "screening_threshold_percent": _REGRESSION_SCREENING_PERCENT,
            "status": "regression_candidate",
            "sample_count": len(points),
            "baseline_count": len(baseline_values),
            "recent_count": len(recent_values),
            "evidence_ids": evidence_ids,
            "source_references": [
                {
                    "source_id": point["source_id"],
                    "source_sheet": point["source_sheet"],
                    "source_row": point["source_row"],
                    "source_column": point["source_column"],
                    "timestamp_utc": point["timestamp"].isoformat(),
                    "value": point["value"],
                }
                for point in points
            ],
            "limitations": [
                "A screening candidate is not a device-failure diagnosis.",
                "Benchmark workload, software version, and operating conditions should be verified before remediation.",
            ],
        })
    return regressions, forecasts


def _health_assessment(
    sources: list[dict[str, Any]],
) -> dict[str, Any]:
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for source_index, source in enumerate(sources):
        frame = source.get("dataframe")
        if not isinstance(frame, pd.DataFrame):
            continue
        columns = list(frame.columns)
        device_column = _first_column(columns, _DEVICE_NAMES)
        host_column = _first_column(
            columns,
            {"host", "hostname", "system id", "asset tag"},
        )
        health_columns = [
            str(column)
            for column in columns
            if _normalize(column) in _HEALTH_NAMES
        ]
        property_column = _first_column(columns, _PROPERTY_NAMES)
        value_column = _first_column(columns, _VALUE_NAMES)
        for position, (row_index, row) in enumerate(frame.iterrows()):
            device = (
                _text(row[device_column])
                if device_column
                else _source_id(source, source_index)
            )
            scope = _row_scope(row, _source_id(source, source_index), host_column)
            health_readings = [
                (column, column, _number(row[column]), None)
                for column in health_columns
            ]
            if property_column and value_column:
                label = _text(row[property_column])
                if label and _normalize(label) in _HEALTH_NAMES:
                    health_readings.append((
                        label,
                        value_column,
                        _number(row[value_column]),
                        property_column,
                    ))
            for indicator, source_column, value, label_column in health_readings:
                if value is None or not 0 <= value <= 100:
                    continue
                normalized_indicator = _normalize(indicator)
                groups[(scope, device, normalized_indicator)].append({
                    "system_scope": scope,
                    "device": device,
                    "indicator": normalized_indicator,
                    "value": value,
                    "source_id": _source_id(source, source_index),
                    "source_row": _source_row(frame, row_index, position),
                    "source_column": source_column,
                    "source_label_column": label_column,
                })
    devices = []
    for (scope, device, indicator), observations in sorted(groups.items()):
        score = round(statistics.median(
            item["value"] for item in observations
        ), 2)
        devices.append({
            "system_scope": scope,
            "device": device,
            "indicator": indicator,
            "score": score,
            "score_type": "reported_indicator_median",
            "status": "reported_indicator",
            "observation_count": len(observations),
            "indicators": observations,
            "limitations": [
                "Score summarizes one explicitly named 0–100 indicator and is not a comprehensive or certified device-health score.",
                "Compare values only for the same indicator and conditions.",
            ],
        })
    return {
        "status": "available" if devices else "insufficient_data",
        "method": "median of explicitly declared health/life/spare percentages",
        "devices": devices,
        "limitations": (
            []
            if devices
            else [
                "No explicit health score, remaining-life, or available-spare percentage in the input."
            ]
        ),
    }


def _diagnostics(
    analysis: dict[str, Any],
    regressions: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    findings = []
    specialized = analysis.get("specialized_hardware_analysis") or {}
    for analyzer in specialized.get("analyzers", []):
        for anomaly in analyzer.get("anomalies", []):
            findings.append({
                "diagnostic_id": (
                    f"{analyzer.get('analyzer_id', 'hardware')}:"
                    f"{anomaly.get('id', anomaly.get('rule_id', 'anomaly'))}"
                ),
                "source": "specialized_analyzer",
                "status": "screening_finding",
                "analyzer_id": analyzer.get("analyzer_id"),
                "finding": anomaly,
                "evidence": anomaly.get("evidence", []),
            })
    cross_domain = analysis.get("cross_domain_hardware_intelligence") or {}
    modules = cross_domain.get("modules", {})
    for module_name in ("bottleneck", "root_cause", "compatibility"):
        module = modules.get(module_name, {})
        for hypothesis in module.get("hypotheses", []):
            findings.append({
                "diagnostic_id": hypothesis.get("id", module_name),
                "source": f"cross_domain.{module_name}",
                "status": hypothesis.get("assessment", "hypothesis"),
                "finding": hypothesis,
                "evidence_ids": hypothesis.get("evidence_ids", []),
            })
        for check in module.get("checks", []):
            if check.get("status") in {"incompatible", "needs_review"}:
                findings.append({
                    "diagnostic_id": check.get("id", module_name),
                    "source": f"cross_domain.{module_name}",
                    "status": check.get("status"),
                    "finding": check,
                    "evidence_ids": check.get("evidence_ids", []),
                })
    for item in regressions:
        findings.append({
            "diagnostic_id": f"performance_regression:{item['metric']}",
            "source": "performance_regression",
            "status": "regression_candidate",
            "finding": item,
            "evidence_ids": item["evidence_ids"],
        })
    return findings


def _recommendations(
    diagnostics: list[dict[str, Any]],
    regressions: list[dict[str, Any]],
    forecasts: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    recommendations: list[dict[str, Any]] = []
    for item in regressions:
        recommendations.append({
            "priority": "review",
            "action": (
                "Repeat the same workload with matching benchmark version, "
                "device configuration, and thermal/power conditions."
            ),
            "reason": (
                f"{item['metric']} triggered a screening regression candidate; "
                "this is not a failure diagnosis."
            ),
            "evidence_ids": item["evidence_ids"],
        })
    for item in diagnostics:
        if item["status"] in {"incompatible", "error"}:
            recommendations.append({
                "priority": "high",
                "action": "Inspect the cited hardware finding and verify the source specification before changing the system.",
                "reason": f"Evidence-backed diagnostic status: {item['status']}.",
                "evidence_ids": item.get("evidence_ids", []),
            })
    for forecast in forecasts:
        if forecast["direction"] != "stable":
            recommendations.append({
                "priority": "monitor",
                "action": "Collect additional samples at a consistent cadence and retain workload and environment metadata.",
                "reason": (
                    f"{forecast['metric']} shows a directional trend; "
                    "the projection is not a failure probability."
                ),
                "evidence_ids": forecast["evidence_ids"],
            })
    deduped = []
    seen = set()
    for item in recommendations:
        key = (item["action"], tuple(item["evidence_ids"]))
        if key not in seen:
            seen.add(key)
            deduped.append(item)
    return deduped


def _continuous_learning(
    validated_feedback: list[dict[str, Any]] | None,
    known_evidence_ids: set[str],
) -> dict[str, Any]:
    accepted = []
    rejected = 0
    for item in validated_feedback or []:
        if (
            isinstance(item, dict)
            and item.get("validation_status") == "validated"
            and item.get("label") in {
                "useful",
                "false_positive",
                "duplicate",
                "confirmed_issue",
                "not_reproduced",
            }
            and item.get("reviewer_id") is not None
            and item.get("evidence_ids")
            and {
                str(evidence_id)
                for evidence_id in item["evidence_ids"]
            }.issubset(known_evidence_ids)
        ):
            accepted.append({
                "label": item["label"],
                "reviewer_id": str(item["reviewer_id"]),
                "evidence_ids": sorted({
                    str(evidence_id)
                    for evidence_id in item["evidence_ids"]
                    if evidence_id
                }),
                "source_id": item.get("source_id"),
            })
        else:
            rejected += 1
    return {
        "status": (
            "validated_feedback_available"
            if len(accepted) >= _MIN_FEEDBACK_SAMPLES
            else "awaiting_validated_feedback"
        ),
        "validated_sample_count": len(accepted),
        "rejected_unvalidated_sample_count": rejected,
        "minimum_samples_for_review": _MIN_FEEDBACK_SAMPLES,
        "samples": accepted,
        "model_update_performed": False,
        "policy": (
            "Human-reviewed feedback is retained as a candidate evaluation "
            "set; it does not automatically alter rules or train a model."
        ),
    }


def analyze_advanced_hardware_intelligence(
    analysis: dict[str, Any],
    *,
    sources: list[dict[str, Any]] | None = None,
    validated_feedback: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if not isinstance(analysis, dict):
        raise TypeError("Hardware analysis context must be a dictionary.")
    source_list = list(sources or [])
    if not source_list and isinstance(analysis.get("dataframe"), pd.DataFrame):
        source_list = [{
            "source_id": str(
                analysis["dataframe"].attrs.get(
                    "source_filename",
                    "hardware_upload",
                )
            ),
            "dataframe": analysis["dataframe"],
        }]

    benchmarks, comparisons = _analyze_benchmarks(source_list)
    evidence_index = _evidence_index(analysis)
    regressions, forecasts = _regression_and_forecast(
        source_list,
        evidence_index,
    )
    health = _health_assessment(source_list)
    diagnostics = _diagnostics(analysis, regressions)
    evidence_ids = {
        evidence_id
        for values in evidence_index.values()
        for evidence_id in values
    }
    result = {
        "schema_version": "1.0.0",
        "benchmark_intelligence": benchmarks,
        "performance_regression": {
            "status": "available" if regressions else "insufficient_data",
            "screening_threshold_percent": _REGRESSION_SCREENING_PERCENT,
            "minimum_timestamped_points": _MIN_REGRESSION_POINTS,
            "findings": regressions,
            "limitations": [
                "Regression candidates require explicit per-row timestamps, consistent units, at least six samples, and a 10% median shift between the first and second half of the series.",
                "The percentage is a screening threshold, not a device limit or failure threshold.",
            ],
        },
        "predictive_monitoring": {
            "status": "available" if forecasts else "insufficient_data",
            "minimum_timestamped_points": _MIN_FORECAST_POINTS,
            "forecasts": forecasts,
            "limitations": [
                "Forecasts are short directional extrapolations from observed values; no remaining-life or failure probability is estimated."
            ],
        },
        "hardware_health_score": health,
        "multi_device_comparison": {
            "status": "available" if comparisons else "insufficient_data",
            "comparisons": comparisons,
            "limitations": [
                "Devices are compared only within matching declared benchmark, workload, version, and test-condition labels."
            ],
        },
        "automated_diagnostics": {
            "status": "available" if diagnostics else "insufficient_data",
            "findings": diagnostics,
            "limitations": [
                "Automated findings are screening results or hypotheses, not a substitute for manufacturer diagnostics."
            ],
        },
        "hardware_recommendations": _recommendations(
            diagnostics,
            regressions,
            forecasts,
        ),
        "continuous_learning": _continuous_learning(
            validated_feedback,
            evidence_ids,
        ),
        "monitoring_integration": {
            "status": "foundation_available",
            "continuous_hardware_feed_configured": False,
            "analysis_mode": "on_demand_file_or_dataset_analysis",
            "existing_capabilities": [
                "hardware_trend_analysis",
                "monitoring_alert_lifecycle",
                "human_alert_feedback",
            ],
            "new_measurements_require": [
                "explicit per-row timestamp",
                "stable device identifier or label",
                "consistent metric name and unit",
                "benchmark workload and version for benchmark comparisons",
            ],
            "limitations": [
                "The existing scheduler and alert lifecycle are reused as platform foundations; this change does not add a persistent hardware sensor collector or scheduled device polling.",
            ],
        },
    }
    validation = validate_instance_against_schema(
        result,
        load_knowledge_json(
            "schemas/advanced_hardware_intelligence_schema.json"
        ),
    )
    if not validation["valid"]:
        raise ValueError(
            "Advanced hardware intelligence output failed schema validation: "
            f"{validation['errors']}"
        )
    return result
