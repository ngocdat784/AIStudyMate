from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import Any

from app.routes.hardware import _parse_hardware_content
from app.services.hardware_qa_evaluator import (
    build_hardware_qa_report,
    evaluate_hardware_qa_case,
    failed_hardware_qa_case,
)
from app.services.hardware_service import analyze_hardware_dataframe


BACKEND_ROOT = Path(__file__).resolve().parents[1]
SUITE_PATH = BACKEND_ROOT / "test_data" / "hardware_intelligence_benchmark.json"
DEFAULT_REPORT_PATH = BACKEND_ROOT / "test_data" / "hardware_qa_report.json"
logger = logging.getLogger(__name__)


def run_hardware_qa(
    suite_path: Path = SUITE_PATH,
) -> dict[str, Any]:
    suite = json.loads(suite_path.read_text(encoding="utf-8"))
    case_results = []
    for case in suite["cases"]:
        try:
            fixture_path = suite_path.parent / case["fixture"]
            content = fixture_path.read_bytes()
            dataframe = _parse_hardware_content(fixture_path.name, content)
            analysis = analyze_hardware_dataframe(dataframe)
            case_results.append(
                evaluate_hardware_qa_case(case, dataframe, analysis)
            )
        except Exception as error:
            logger.exception(
                "Hardware QA case execution failed: case_id=%s",
                case.get("case_id", "unknown"),
            )
            case_results.append(
                failed_hardware_qa_case(
                    case,
                    error_type=type(error).__name__,
                )
            )
    return build_hardware_qa_report(suite, case_results)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Run HardwareAI labeled regression cases and report measured "
            "metrics without certifying unsupported targets."
        )
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_REPORT_PATH,
        help="Output JSON report path.",
    )
    parser.add_argument(
        "--suite",
        type=Path,
        default=SUITE_PATH,
        help="Benchmark suite JSON path.",
    )
    arguments = parser.parse_args()
    report = run_hardware_qa(arguments.suite)
    serialized = json.dumps(
        report,
        ensure_ascii=False,
        indent=2,
        allow_nan=False,
    )
    arguments.output.parent.mkdir(parents=True, exist_ok=True)
    arguments.output.write_text(serialized + "\n", encoding="utf-8")
    print(serialized)
    return 0 if not report["failed_case_ids"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
