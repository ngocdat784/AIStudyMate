from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from functools import lru_cache
from typing import Any

from app.services.hardware_knowledge_base import load_knowledge_json
from app.services.telemetry_interoperability import (
    validate_instance_against_schema,
)


_INTERNAL_RAG_POLICY = "internal_project_content"
_STATIC_CONFLICT_ATTRIBUTES = {
    "cpu.socket",
    "motherboard.socket",
    "memory_type",
    "motherboard.memory_support",
    "gpu.pcie_interface",
    "motherboard.pcie_support",
    "power_thermal.psu_capacity",
    "power_thermal.gpu_connector_requirement",
    "power_thermal.psu_available_connectors",
    "motherboard.form_factor",
    "case.supported_form_factor",
}


def _normalize_text(value: Any) -> str:
    decomposed = unicodedata.normalize("NFKD", str(value).casefold())
    without_accents = "".join(
        character
        for character in decomposed
        if not unicodedata.combining(character)
    )
    return re.sub(r"[^a-z0-9]+", " ", without_accents).strip()


def _tokens(value: Any) -> set[str]:
    return {
        token
        for token in _normalize_text(value).split()
        if len(token) > 1
    }


@lru_cache(maxsize=1)
def _knowledge_index() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    catalog = load_knowledge_json("reasoning/hardware_knowledge_catalog.json")
    licenses = load_knowledge_json("metadata/licenses.json")
    license_by_source = {
        item["source_id"]: item
        for item in licenses.get("sources", [])
        if isinstance(item, dict) and isinstance(item.get("source_id"), str)
    }
    internal_source = catalog.get("source_id")
    internal_license = license_by_source.get(internal_source, {})
    if internal_license.get("rag_use") != _INTERNAL_RAG_POLICY:
        raise ValueError(
            "HardwareAI curated knowledge is not authorized by the RAG policy."
        )

    documents: list[dict[str, Any]] = []
    for record in catalog.get("records", []):
        if not isinstance(record, dict):
            continue
        if record.get("source_id") != internal_source:
            continue
        documents.append({
            "knowledge_id": record["id"],
            "title": record["title"],
            "knowledge_type": record["knowledge_type"],
            "summary": record["summary"],
            "topics": record.get("topics", []),
            "claim_status": record.get("claim_status", "unclassified"),
            "evidence_to_confirm": record.get("evidence_to_confirm", []),
            "source_id": internal_source,
            "source_version": catalog.get("version", "unknown"),
            "source_path": "reasoning/hardware_knowledge_catalog.json",
            "license_status": "internal_project_content",
        })

    attributes = load_knowledge_json("dictionaries/attribute_dictionary.json")
    for attribute in attributes.get("attributes", []):
        if not isinstance(attribute, dict):
            continue
        summary = "; ".join(
            value
            for value in (
                attribute.get("label"),
                f"category: {attribute.get('category')}"
                if attribute.get("category")
                else None,
                f"type: {attribute.get('data_type')}"
                if attribute.get("data_type")
                else None,
                f"unit: {attribute.get('unit')}"
                if attribute.get("unit")
                else None,
                attribute.get("semantic_note"),
            )
            if isinstance(value, str) and value
        )
        documents.append({
            "knowledge_id": f"attribute:{attribute['id']}",
            "title": str(attribute.get("label") or attribute["id"]),
            "knowledge_type": "hardware_attribute",
            "summary": summary,
            "topics": [
                attribute.get("id", ""),
                attribute.get("category", ""),
                attribute.get("label", ""),
            ],
            "claim_status": "catalogued_attribute_mapping",
            "evidence_to_confirm": [
                "match the source field and its unit to the mapped attribute"
            ],
            "source_id": internal_source,
            "source_version": attributes.get("version", "unknown"),
            "source_path": "dictionaries/attribute_dictionary.json",
            "license_status": "internal_project_content",
        })
    return documents, catalog


def retrieve_hardware_knowledge(
    query: str,
    *,
    limit: int = 6,
) -> dict[str, Any]:
    if not isinstance(query, str):
        raise TypeError("Hardware knowledge query must be a string.")
    if not 1 <= limit <= 20:
        raise ValueError("Hardware knowledge retrieval limit must be 1..20.")

    documents, catalog = _knowledge_index()
    query_tokens = _tokens(query)
    ranked: list[tuple[int, str, dict[str, Any]]] = []
    if query_tokens:
        for document in documents:
            title_tokens = _tokens(document["title"])
            topic_tokens = _tokens(" ".join(document["topics"]))
            summary_tokens = _tokens(document["summary"])
            title_matches = query_tokens & title_tokens
            topic_matches = query_tokens & topic_tokens
            summary_matches = query_tokens & summary_tokens
            score = (
                3 * len(title_matches)
                + 2 * len(topic_matches)
                + len(summary_matches)
            )
            if score:
                ranked.append((score, document["knowledge_id"], document))
    ranked.sort(key=lambda item: (-item[0], item[1]))

    hits = []
    for score, _, document in ranked[:limit]:
        hits.append({
            "knowledge_id": document["knowledge_id"],
            "title": document["title"],
            "knowledge_type": document["knowledge_type"],
            "summary": document["summary"],
            "claim_status": document["claim_status"],
            "evidence_to_confirm": document["evidence_to_confirm"],
            "match_score": score,
            "provenance": {
                "source_id": document["source_id"],
                "source_version": document["source_version"],
                "source_path": document["source_path"],
                "license_status": document["license_status"],
            },
        })
    return {
        "status": "available" if hits else "no_authorized_match",
        "query": query,
        "hits": hits,
        "coverage": catalog.get("coverage", {}),
        "policy": {
            "external_document_text_embedded": False,
            "retrieval_scope": "internal_project_content_only",
            "restricted_or_unreviewed_external_sources_used": False,
        },
    }


def _evidence_list(analysis: dict[str, Any]) -> list[dict[str, Any]]:
    cross_domain = analysis.get("cross_domain_hardware_intelligence") or {}
    evidence = cross_domain.get("evidence", [])
    if not isinstance(evidence, list):
        return []
    return [
        item
        for item in evidence
        if isinstance(item, dict) and item.get("evidence_id")
    ]


def _source_conflicts(
    evidence: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for item in evidence:
        attribute = item.get("attribute")
        scope = str(item.get("system_scope") or "")
        device = _normalize_text(item.get("device") or "")
        source_id = item.get("source_id")
        if (
            attribute not in _STATIC_CONFLICT_ATTRIBUTES
            or not scope.startswith("host:")
            or not device
            or not source_id
        ):
            continue
        grouped[(scope, device, attribute)].append(item)

    conflicts = []
    for (scope, device, attribute), observations in sorted(grouped.items()):
        by_value: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for item in observations:
            normalized_value = re.sub(
                r"[^a-z0-9]+",
                "",
                _normalize_text(item.get("raw_value", "")),
            )
            if normalized_value:
                by_value[normalized_value].append(item)
        source_ids = {
            str(item.get("source_id"))
            for items in by_value.values()
            for item in items
        }
        if len(by_value) < 2 or len(source_ids) < 2:
            continue
        conflicts.append({
            "attribute": attribute,
            "system_scope": scope,
            "device": device,
            "values": [
                {
                    "raw_value": items[0].get("raw_value"),
                    "source_ids": sorted({
                        str(item["source_id"]) for item in items
                    }),
                    "evidence_ids": sorted({
                        str(item["evidence_id"]) for item in items
                    }),
                }
                for _, items in sorted(by_value.items())
            ],
            "status": "conflicting_source_values",
            "interpretation": (
                "Values differ across sources for the same explicit host, "
                "device label, and static attribute; verify source freshness "
                "and device identity."
            ),
        })
    return conflicts


def _module_hypotheses(
    modules: dict[str, Any],
    valid_evidence_ids: set[str],
) -> list[dict[str, Any]]:
    hypotheses = []
    for module_name in ("bottleneck", "root_cause"):
        module = modules.get(module_name, {})
        if not isinstance(module, dict):
            continue
        for candidate in module.get("hypotheses", []):
            if not isinstance(candidate, dict):
                continue
            references = sorted({
                str(item)
                for item in candidate.get("evidence_ids", [])
                if str(item) in valid_evidence_ids
            })
            if not references:
                continue
            hypotheses.append({
                "source_module": module_name,
                "hypothesis_id": candidate.get("id"),
                "assessment": candidate.get("assessment", "unverified"),
                "evidence_ids": references,
                "status": "hypothesis_requires_validation",
            })
    return hypotheses


def build_hardware_reasoning(
    analysis: dict[str, Any],
    *,
    query: str | None = None,
) -> dict[str, Any]:
    if not isinstance(analysis, dict):
        raise TypeError("Hardware analysis context must be a dictionary.")

    cross_domain = analysis.get("cross_domain_hardware_intelligence") or {}
    evidence = _evidence_list(analysis)
    evidence_by_id = {
        str(item["evidence_id"]): item
        for item in evidence
    }
    evidence_ids = set(evidence_by_id)
    observed_domains = sorted({
        str(domain)
        for item in evidence
        for domain in item.get("domains", [])
    })
    if not observed_domains:
        observed_domains = sorted({
            str(domain)
            for domain in cross_domain.get("observed_domains", [])
        })
    query_text = (query or "").strip()
    if not query_text:
        terms = [
            str(item.get("attribute") or "")
            for item in evidence
            if item.get("attribute")
        ]
        query_text = " ".join([*observed_domains, *terms])
    retrieval = retrieve_hardware_knowledge(query_text or "hardware", limit=8)

    confirmed_observations = []
    for domain in observed_domains:
        domain_evidence = [
            item
            for item in evidence
            if domain in item.get("domains", [])
        ]
        if not domain_evidence:
            continue
        confirmed_observations.append({
            "kind": "observed_hardware_domain",
            "value": domain,
            "status": "observed_in_input",
            "evidence_ids": sorted({
                str(item["evidence_id"]) for item in domain_evidence
            }),
        })

    modules = cross_domain.get("modules", {})
    if not isinstance(modules, dict):
        modules = {}
    cross_domain_reasoning = modules.get("reasoning", {})
    if not isinstance(cross_domain_reasoning, dict):
        cross_domain_reasoning = {}
    inferred_findings = []
    for check in modules.get("compatibility", {}).get("checks", []):
        if not isinstance(check, dict):
            continue
        references = sorted({
            str(item)
            for item in check.get("evidence_ids", [])
            if str(item) in evidence_ids
        })
        if not references:
            continue
        inferred_findings.append({
            "kind": "deterministic_compatibility_check",
            "finding_id": check.get("id"),
            "status": check.get("status", "not_evaluated"),
            "evidence_ids": references,
            "interpretation": check.get("interpretation"),
        })
    for finding in cross_domain_reasoning.get("findings", []):
        if not isinstance(finding, dict):
            continue
        references = sorted({
            str(item)
            for item in finding.get("evidence_ids", [])
            if str(item) in evidence_ids
        })
        if not references:
            continue
        inferred_findings.append({
            "kind": finding.get("finding_type", "cross_domain_finding"),
            "finding_id": finding.get("finding_id"),
            "status": finding.get("status", "requires_review"),
            "severity": finding.get("severity"),
            "evidence_ids": references,
            "interpretation": finding.get("interpretation"),
        })

    hypotheses = _module_hypotheses(modules, evidence_ids)
    for hit in retrieval["hits"]:
        if hit["claim_status"] == "hypothesis_guidance":
            hypotheses.append({
                "source_module": "retrieved_knowledge",
                "hypothesis_id": hit["knowledge_id"],
                "assessment": "general_diagnostic_hypothesis",
                "knowledge_ids": [hit["knowledge_id"]],
                "evidence_ids": [],
                "status": "not_verified_for_this_device",
            })

    missing_information = []
    for module_name, module in modules.items():
        if not isinstance(module, dict):
            continue
        if module.get("status") in {"insufficient_data", "not_evaluated"}:
            missing_information.append({
                "source_module": module_name,
                "status": module.get("status"),
                "required_data": module.get(
                    "required_data",
                    module.get("missing_data", []),
                ),
            })
    if retrieval["status"] != "available":
        missing_information.append({
            "source_module": "knowledge_retrieval",
            "status": "no_authorized_match",
            "required_data": [
                "A permitted, versioned source or a matching project-curated record."
            ],
        })

    query_terms = _tokens(query_text)
    coverage = retrieval["coverage"]
    if query_terms.intersection({"model", "firmware", "bios", "version"}):
        for coverage_key in ("device_models", "firmware_information"):
            coverage_status = coverage.get(coverage_key)
            if coverage_status and "no_" in coverage_status:
                missing_information.append({
                    "source_module": "knowledge_base",
                    "status": "not_curated",
                    "required_data": [coverage_key, coverage_status],
                })
    if query_terms.intersection({"error", "code", "lỗi", "ma"}):
        code_coverage = coverage.get("error_code_dictionary", "")
        if "no_" in code_coverage:
            missing_information.append({
                "source_module": "knowledge_base",
                "status": "not_curated",
                "required_data": ["error_code_dictionary", code_coverage],
            })

    conflicts = _source_conflicts(evidence)
    referenced_ids: set[str] = set()
    for module in modules.values():
        if not isinstance(module, dict):
            continue
        for items in module.values():
            if not isinstance(items, list):
                continue
            for item in items:
                if isinstance(item, dict):
                    referenced_ids.update(
                        str(reference)
                        for reference in item.get("evidence_ids", [])
                    )
    valid_references = referenced_ids.issubset(evidence_ids)
    if not valid_references:
        missing_information.append({
            "source_module": "evidence_verification",
            "status": "invalid_evidence_reference",
            "required_data": sorted(referenced_ids - evidence_ids),
        })

    stages = [
        {
            "stage": "understand",
            "status": "complete" if query_text or observed_domains else "insufficient_data",
            "summary": (
                f"Question/data scope resolved across {len(observed_domains)} "
                "observed hardware domains."
                if observed_domains
                else "No hardware domain could be established from evidence."
            ),
            "evidence_ids": sorted(evidence_ids),
        },
        {
            "stage": "retrieve",
            "status": retrieval["status"],
            "summary": f"Retrieved {len(retrieval['hits'])} permitted knowledge records.",
            "knowledge_ids": [
                hit["knowledge_id"] for hit in retrieval["hits"]
            ],
        },
        {
            "stage": "analyze",
            "status": (
                "available"
                if analysis.get("specialized_hardware_analysis")
                else "partial"
                if analysis.get("domain_analyses")
                else "not_run"
            ),
            "summary": (
                "Used deterministic analyzer outputs where supplied; "
                "unverified rules remain hypotheses."
            ),
            "evidence_ids": sorted(evidence_ids),
        },
        {
            "stage": "correlate",
            "status": (
                "available"
                if any(
                    isinstance(module, dict)
                    and module.get("status") == "available"
                    for module in modules.values()
                )
                else "insufficient_data"
            ),
            "summary": (
                "Cross-domain relationships are reported only when supported "
                "by aligned or explicitly paired evidence."
            ),
            "evidence_ids": sorted(evidence_ids),
        },
        {
            "stage": "verify",
            "status": "passed" if valid_references else "failed",
            "summary": (
                "All referenced hardware evidence IDs resolve to input evidence."
                if valid_references
                else "One or more analyzer references do not resolve to input evidence."
            ),
            "evidence_ids": sorted(evidence_ids),
        },
        {
            "stage": "conclude",
            "status": (
                "evidence_available" if evidence else "insufficient_evidence"
            ),
            "summary": (
                "Conclusions are restricted to traceable observations, "
                "rule-based findings, and explicitly labeled hypotheses."
                if evidence
                else "No source-linked hardware evidence is available for a conclusion."
            ),
            "evidence_ids": sorted(evidence_ids),
        },
    ]

    limitations = list(dict.fromkeys(
        str(item)
        for item in cross_domain.get("limitations", [])
        if item
    ))
    limitations.append(
        "Knowledge retrieval is lexical over project-curated content; "
        "no external standard or vendor document text is embedded."
    )
    if not evidence:
        limitations.append(
            "No traceable analyzer evidence was supplied; findings cannot be verified."
        )

    output = {
        "schema_version": "1.1.0",
        "status": "evidence_available" if evidence else "insufficient_evidence",
        "stages": stages,
        "knowledge_retrieval": retrieval,
        "epistemic_assessment": {
            "confirmed_observations": confirmed_observations,
            "inferred_findings": inferred_findings,
            "hypotheses": hypotheses,
            "missing_information": missing_information,
            "conflicting_sources": conflicts,
        },
        "recommendations": [
            item
            for item in cross_domain_reasoning.get("recommendations", [])
            if isinstance(item, dict)
            and item.get("evidence_ids")
            and set(item["evidence_ids"]).issubset(evidence_ids)
        ],
        "reasoning_contract": {
            "engine": "deterministic_python",
            "ai_explanation": "interpretation_only",
            "recommendations": "evidence_bound_review_actions",
            "causal_claims": False,
            "thresholds_require_governed_source": True,
            "report_generation": "separate_report_service",
        },
        "confidence_assessment": {
            "status": (
                "source_traceable" if evidence and valid_references
                else "insufficient_evidence"
            ),
            "probability_calibrated": False,
            "basis": [
                f"{len(evidence)} source-linked evidence records.",
                (
                    "Analyzer evidence references were verified."
                    if valid_references
                    else "At least one evidence reference did not resolve."
                ),
                "Hypotheses and inferred findings are not presented as confirmed facts.",
            ],
        },
        "limitations": list(dict.fromkeys(limitations)),
    }
    schema = load_knowledge_json("schemas/hardware_reasoning_output_schema.json")
    validation = validate_instance_against_schema(output, schema)
    if not validation["valid"]:
        raise ValueError(
            f"Hardware reasoning output failed schema validation: {validation['errors']}"
        )
    return output
