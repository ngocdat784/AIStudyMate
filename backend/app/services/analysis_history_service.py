import json
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, load_only

from app.models import AnalysisHistory


ANALYSIS_CONTRACT_VERSION = "1.0.0"


def prepare_analysis_history_payload(
    *,
    analysis_type: str,
    result_data: dict[str, Any],
    algorithm_version: str | None = None,
    evidence: list[dict[str, Any]] | None = None,
) -> tuple[str, str | None, dict[str, Any], list[dict[str, Any]]]:
    canonical_type = (
        analysis_type.strip()
        if isinstance(analysis_type, str) and analysis_type.strip()
        else str(result_data.get("analysis_type") or "unknown_analysis")
    )
    normalized_data = dict(result_data)
    normalized_data["analysis_type"] = canonical_type

    def annotate_unlinked_findings(value: Any) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                if key == "findings" and isinstance(child, list):
                    for finding in child:
                        if (
                            isinstance(finding, dict)
                            and not finding.get("evidence")
                            and not finding.get("evidence_status")
                        ):
                            finding["evidence_status"] = "not_available"
                            finding["evidence_explanation"] = (
                                "No source-linked evidence was attached; treat "
                                "this as a note or hypothesis, not a confirmed "
                                "observation."
                            )
                annotate_unlinked_findings(child)
        elif isinstance(value, list):
            for child in value:
                annotate_unlinked_findings(child)

    annotate_unlinked_findings(normalized_data)

    collected_evidence: list[dict[str, Any]] = []
    seen_evidence: set[str] = set()

    def add_evidence(value: Any) -> None:
        if not isinstance(value, (dict, list, str, int, float, bool)):
            return
        if isinstance(value, str) and not value.strip():
            return
        key = json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)
        if key not in seen_evidence:
            seen_evidence.add(key)
            collected_evidence.append(
                value if isinstance(value, dict) else {"reference": value}
            )

    def visit(value: Any) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                if key in {"evidence", "evidence_references"} and isinstance(
                    child, list
                ):
                    for item in child:
                        add_evidence(item)
                        visit(item)
                elif key not in {"analysis_contract", "evidence_traceability"}:
                    visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    if evidence:
        for item in evidence:
            add_evidence(item)
    visit(normalized_data)
    normalized_data["evidence"] = collected_evidence
    normalized_data["evidence_traceability"] = {
        "status": "available" if collected_evidence else "not_available",
        "reference_count": len(collected_evidence),
        "reason": (
            None
            if collected_evidence
            else "No source-linked evidence was emitted by this analysis."
        ),
    }

    recorded_algorithm_version = (
        algorithm_version
        or (
            str(normalized_data["algorithm_version"])
            if normalized_data.get("algorithm_version")
            else None
        )
    )
    rule_versions = normalized_data.get("rule_versions")
    rule_versions = dict(rule_versions) if isinstance(rule_versions, dict) else {}
    specialized = normalized_data.get("specialized_hardware_analysis")
    if isinstance(specialized, dict):
        analyzer_rules = specialized.get("analyzer_rule_versions")
        if isinstance(analyzer_rules, dict):
            rule_versions.update(analyzer_rules)
    standards = normalized_data.get("hardware_standards")
    if isinstance(standards, dict) and standards.get("rule_version"):
        rule_versions["hardware_standards"] = standards["rule_version"]
    profile = normalized_data.get("hardware_profile")
    if isinstance(profile, dict) and isinstance(profile.get("rule_versions"), dict):
        rule_versions.update(profile["rule_versions"])
    execution_status = normalized_data.get(
        "analysis_status",
        normalized_data.get("status"),
    )
    if execution_status not in {"completed", "insufficient_data", "failed"}:
        execution_status = "completed"
    prerequisites = normalized_data.get("analysis_prerequisites", [])
    if not isinstance(prerequisites, list):
        prerequisites = []
    limitations = normalized_data.get(
        "analysis_limitations",
        normalized_data.get("limitations", []),
    )
    if isinstance(limitations, str):
        limitations = [limitations]
    if not isinstance(limitations, list):
        limitations = []
    normalized_data["analysis_contract"] = {
        "contract_version": ANALYSIS_CONTRACT_VERSION,
        "analysis_type": canonical_type,
        "contract_scope": (
            "analyzer_specific"
            if isinstance(normalized_data.get("specialized_hardware_analysis"), dict)
            else "common_history_envelope"
        ),
        "required_inputs": prerequisites,
        "limitations": limitations,
        "error_behavior": (
            "Validation and analyzer exceptions abort analysis; unmet data "
            "prerequisites are represented as insufficient_data."
        ),
        "execution_status": execution_status,
        "algorithm_version": recorded_algorithm_version,
        "rule_versions": rule_versions,
        "rule_version_status": (
            "recorded"
            if rule_versions
            else "algorithm_version_only"
            if recorded_algorithm_version
            else "not_recorded"
        ),
        "deterministic_calculations": "python_owned",
        "ai_role": "interpretation_only",
        "correlation_is_causation": False,
        "standard_detection_confirms_compliance": False,
        "accuracy_claim_status": "uncertified_without_reviewed_ground_truth",
        "replayability": (
            "Requires the original source and matching archived code and "
            "knowledge-base versions."
        ),
        "evidence_status": (
            "available" if collected_evidence else "not_available"
        ),
    }
    return (
        canonical_type,
        recorded_algorithm_version,
        normalized_data,
        collected_evidence,
    )


def create_analysis_history(
    db: Session,
    *,
    analysis_type: str,
    result_data: dict[str, Any],
    creator_user_id: int | None = None,
    source_file_sha256: str | None = None,
    dataset_version: int | None = None,
    algorithm_version: str | None = None,
    ai_status: str | None = None,
    evidence: list[dict[str, Any]] | None = None,
    title: str | None = None,
    summary: str | None = None,
    source_filename: str | None = None,
    dataset_id: str | None = None,
    plant_id: int | None = None,
) -> AnalysisHistory:
    """Save one analysis result to the database."""
    (
        canonical_analysis_type,
        recorded_algorithm_version,
        normalized_result_data,
        collected_evidence,
    ) = prepare_analysis_history_payload(
        analysis_type=analysis_type,
        result_data=result_data,
        algorithm_version=algorithm_version,
        evidence=evidence,
    )
    history = AnalysisHistory(
        analysis_type=canonical_analysis_type,
        title=title,
        summary=summary,
        source_filename=source_filename,
        dataset_id=dataset_id,
        result_data=normalized_result_data,
        creator_user_id=creator_user_id,
        plant_id=plant_id,
        source_file_sha256=source_file_sha256,
        dataset_version=dataset_version,
        algorithm_version=recorded_algorithm_version,
        ai_status=ai_status,
        evidence=collected_evidence,
    )

    try:
        db.add(history)
        db.commit()
        db.refresh(history)
        return history
    except Exception:
        db.rollback()
        raise


def list_analysis_history(
    db: Session,
    *,
    page: int = 1,
    page_size: int = 10,
    analysis_type: str | None = None,
    creator_user_id: int | None = None,
) -> dict[str, Any]:
    """Return paginated history, newest first."""
    filters = []
    if analysis_type:
        filters.append(AnalysisHistory.analysis_type == analysis_type)
    if creator_user_id is not None:
        filters.append(AnalysisHistory.creator_user_id == creator_user_id)

    count_statement = select(func.count()).select_from(AnalysisHistory)
    data_statement = select(AnalysisHistory)
    if filters:
        count_statement = count_statement.where(*filters)
        data_statement = data_statement.where(*filters)

    total = db.scalar(count_statement) or 0
    data_statement = (
        data_statement
        .options(
            load_only(
                AnalysisHistory.id,
                AnalysisHistory.analysis_type,
                AnalysisHistory.title,
                AnalysisHistory.summary,
                AnalysisHistory.source_filename,
                AnalysisHistory.dataset_id,
                AnalysisHistory.algorithm_version,
                AnalysisHistory.created_at,
            )
        )
        .order_by(
            AnalysisHistory.created_at.desc(),
            AnalysisHistory.id.desc(),
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    items = list(db.scalars(data_statement).all())

    return {
        "items": items,
        "page": page,
        "page_size": page_size,
        "total": total,
        "total_pages": (total + page_size - 1) // page_size,
    }


def get_analysis_history(
    db: Session,
    history_id: int,
) -> AnalysisHistory | None:
    """Return one history record by ID."""
    return db.get(AnalysisHistory, history_id)


def delete_analysis_history(
    db: Session,
    history_id: int,
) -> bool:
    """Delete one history record; return False if it does not exist."""
    history = db.get(AnalysisHistory, history_id)
    if history is None:
        return False

    try:
        db.delete(history)
        db.commit()
        return True
    except Exception:
        db.rollback()
        raise
