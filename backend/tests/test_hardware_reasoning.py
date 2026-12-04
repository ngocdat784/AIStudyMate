import pandas as pd

from app.services.cross_domain_hardware_intelligence import (
    analyze_cross_domain_hardware,
)
from app.services.hardware_knowledge_base import profile_hardware_dataframe
from app.services.hardware_reasoning_service import (
    build_hardware_reasoning,
    retrieve_hardware_knowledge,
)
from app.services.hardware_service import analyze_hardware_dataframe
from app.services.specialized_hardware_analyzers import (
    analyze_specialized_hardware,
)


def _source(frame: pd.DataFrame, source_id: str) -> dict:
    frame.attrs["source_filename"] = source_id
    profile = profile_hardware_dataframe(frame)
    return {
        "source_id": source_id,
        "dataframe": frame,
        "hardware_profile": profile,
        "specialized_hardware_analysis": analyze_specialized_hardware(
            frame,
            hardware_profile=profile,
        ),
    }


def test_nvme_question_retrieves_only_provenanced_project_content():
    result = retrieve_hardware_knowledge(
        "Why does NVMe SSD write speed drop during sustained writes?"
    )

    hit = next(
        item
        for item in result["hits"]
        if item["knowledge_id"] == "ssd-sustained-write-investigation"
    )
    assert result["status"] == "available"
    assert hit["claim_status"] == "hypothesis_guidance"
    assert hit["provenance"]["source_id"] == "hardwareai_project_curated"
    assert hit["provenance"]["license_status"] == "internal_project_content"
    assert result["policy"]["external_document_text_embedded"] is False
    assert all(
        item["provenance"]["source_id"] == "hardwareai_project_curated"
        for item in result["hits"]
    )


def test_reasoning_pipeline_keeps_single_snapshot_bottleneck_as_hypothesis():
    frame = pd.DataFrame({
        "CPU Utilization (%)": [98],
        "GPU Utilization (%)": [55],
        "Memory Utilization (%)": [90],
        "FPS": [42],
    })
    source = _source(frame, "snapshot.csv")
    cross_domain = analyze_cross_domain_hardware([source])
    profile = source["hardware_profile"]
    result = build_hardware_reasoning({
        "hardware_profile": profile,
        "specialized_hardware_analysis": (
            source["specialized_hardware_analysis"]
        ),
        "cross_domain_hardware_intelligence": cross_domain,
    }, query="Is this a CPU bottleneck?")

    epistemic = result["epistemic_assessment"]
    assert result["status"] == "evidence_available"
    assert [stage["stage"] for stage in result["stages"]] == [
        "understand",
        "retrieve",
        "analyze",
        "correlate",
        "verify",
        "conclude",
    ]
    assert any(
        item["hypothesis_id"]
        and item["status"] == "hypothesis_requires_validation"
        for item in epistemic["hypotheses"]
        if item["source_module"] == "bottleneck"
    )
    assert result["confidence_assessment"]["probability_calibrated"] is False
    assert result["stages"][4]["status"] == "passed"


def test_reasoning_reports_static_value_conflicts_only_with_explicit_host_scope():
    first = _source(
        pd.DataFrame({
            "Host": ["LAB-01"],
            "Device": ["System CPU"],
            "CPU Socket": ["LGA 1700"],
        }),
        "inventory-a.csv",
    )
    second = _source(
        pd.DataFrame({
            "Host": ["LAB-01"],
            "Device": ["System CPU"],
            "CPU Socket": ["AM5"],
        }),
        "inventory-b.csv",
    )
    cross_domain = analyze_cross_domain_hardware([first, second])
    result = build_hardware_reasoning({
        "cross_domain_hardware_intelligence": cross_domain,
    })

    conflicts = result["epistemic_assessment"]["conflicting_sources"]
    assert len(conflicts) == 1
    assert conflicts[0]["attribute"] == "cpu.socket"
    assert len(conflicts[0]["values"]) == 2
    assert all(
        item["evidence_ids"]
        for item in conflicts[0]["values"]
    )
    cross_domain_reasoning = cross_domain["modules"]["reasoning"]
    assert cross_domain_reasoning["contradictions"]
    assert cross_domain_reasoning["recommendations"][0]["evidence_ids"]


def test_dataframe_hardware_response_exposes_reasoning_pipeline():
    result = analyze_hardware_dataframe(pd.DataFrame({
        "Device": ["Intel Core i7"],
        "CPU Package Temperature (deg C)": [82],
    }))

    assert result["hardware_reasoning"]["stages"][-1]["stage"] == "conclude"
    assert result["hardware_reasoning"]["status"] == "evidence_available"
