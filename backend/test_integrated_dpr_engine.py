"""
test_integrated_dpr_engine.py
==============================
Test suite validating the integration of Abhay's DPR extraction vocabulary,
439-rule master corpus, and 0-100 deterministic risk scoring into Atlas Assurance.

Validates:
1. Multi-sector extraction vocabulary (Building, Road, Bridge, Drainage)
2. Page-level provenance on extracted facts
3. Merged 439-rule corpus evaluation
4. Non-FAIL semantics (INSUFFICIENT_EVIDENCE instead of hard FAIL on missing parameters)
5. 0-100 deterministic risk scoring (Cost 40% + Tech 30% + Clearances 30%)
6. Risk recommendation mappings (APPROVE, APPROVE_WITH_CONDITIONS, SEND_BACK, ESCALATE_TO_VIGILANCE)
7. End-to-end DPR lifecycle: Ingestion -> Facts -> Rules -> Risk -> Baseline -> Authority Approval -> Lock
"""

import pytest
import os
import json
from pathlib import Path
from dpr_engine import (
    _extract_technical_facts,
    calculate_deterministic_risk_score,
    process_dpr_file_v2,
)
from compliance_corpus import (
    load_rules_master,
    evaluate_project_compliance,
    evaluate_single_rule,
)


def test_rule_corpus_merged_count():
    """Verify that rules_master.json contains 439 unique rules."""
    corpus = load_rules_master()
    rules = corpus.get("rules", [])
    assert len(rules) >= 439, f"Expected at least 439 rules, got {len(rules)}"
    
    # Check diverse sectors
    rule_ids = [r["rule_id"] for r in rules]
    assert any("CAG-" in r for r in rule_ids), "Missing CAG audit rules"
    assert any("BLD-" in r for r in rule_ids), "Missing Building rules"
    assert any("RD-" in r for r in rule_ids), "Missing Road rules"
    assert any("BR-" in r for r in rule_ids), "Missing Bridge rules"
    assert any("DR-" in r for r in rule_ids), "Missing Drainage rules"


def test_multi_sector_field_extraction():
    """Verify extraction across Building, Road, Bridge, Drainage with page provenance."""
    sample_pages = [
        {
            "page": 1,
            "text": (
                "DETAILED PROJECT REPORT\n"
                "Project: Construction of Commercial High-Rise Complex\n"
                "Building Height: 24.5 m with G+6 floors\n"
                "Front Setback: 6.0 m, Rear Setback: 4.5 m, Side Setback: 3.0 m\n"
                "Staircase Width: 1.5 m, Corridor Width: 2.0 m\n"
                "Floor Area Ratio (FAR): 2.25 on Plot Area 1500 sqm\n"
            )
        },
        {
            "page": 2,
            "text": (
                "INFRASTRUCTURE & UTILITY SPECIFICATIONS\n"
                "Access Road: 4-lane Highway with Carriageway Width: 14.0 m\n"
                "Design Speed: 80 kmph, Total Project Length: 12.5 km\n"
                "Pavement Thickness: 650 mm\n"
                "Bridge Span: 45.0 m with Girder Depth: 2.2 m\n"
                "Drainage Sewer Diameter: 450 mm, Peak Discharge: 120 lps\n"
            )
        }
    ]

    facts = _extract_technical_facts(sample_pages)

    # Building assertions
    assert "building_height_m" in facts
    assert facts["building_height_m"]["value"] == 24.5
    assert facts["building_height_m"]["page"] == 1

    assert "floor_count" in facts
    assert facts["floor_count"]["value"] == 6

    assert "setback_front_m" in facts
    assert facts["setback_front_m"]["value"] == 6.0

    assert "staircase_width_m" in facts
    assert facts["staircase_width_m"]["value"] == 1.5

    assert "far" in facts
    assert facts["far"]["value"] == 2.25

    # Road & Bridge assertions
    assert "carriageway_width_m" in facts
    assert facts["carriageway_width_m"]["value"] == 14.0
    assert facts["carriageway_width_m"]["page"] == 2

    assert "lanes" in facts
    assert facts["lanes"]["value"] == 4

    assert "design_speed_kmph" in facts
    assert facts["design_speed_kmph"]["value"] == 80

    assert "bridge_span_m" in facts
    assert facts["bridge_span_m"]["value"] == 45.0

    assert "min_sewer_diameter_mm" in facts
    assert facts["min_sewer_diameter_mm"]["value"] == 450.0


def test_non_fail_semantics_on_missing_data():
    """Verify that missing fields produce INSUFFICIENT_EVIDENCE, not FAIL."""
    sample_rule = {
        "rule_id": "BLD-FIRE-STAIR-01",
        "category": "Fire Safety",
        "project_type": "building",
        "requires": {
            "field": "fire_escape_staircase_width_m",
            "operator": ">=",
            "value": 1.5
        },
        "severity": "mandatory"
    }

    # Field absent in facts
    empty_facts = {}
    finding = evaluate_single_rule(sample_rule, empty_facts)
    assert finding is not None
    assert finding["status"] == "INSUFFICIENT_EVIDENCE"
    assert finding["actual"] is None
    assert "could not be extracted" in finding["reason"].lower()


def test_deterministic_risk_scoring_low_risk():
    """Verify low risk DPR receives APPROVE recommendation."""
    score_res = calculate_deterministic_risk_score(
        cost_variance_pct=2.5,
        boq_completeness="COMPLETE",
        technical_findings=[{"status": "PASS", "severity": "mandatory"}],
        clearance_findings=[
            {"status": "PRESENT", "severity": "mandatory"},
            {"status": "PRESENT", "severity": "mandatory"},
        ]
    )

    assert score_res["total_risk_score"] == 0.0
    assert score_res["compliance_pct"] == 100.0
    assert score_res["risk_level"] == "LOW"
    assert score_res["recommendation"] == "APPROVE"


def test_deterministic_risk_scoring_high_risk():
    """Real defects drive the defect score; unread evidence does not."""
    score_res = calculate_deterministic_risk_score(
        cost_variance_pct=18.0,
        boq_completeness="NO_BOQ",
        technical_findings=[
            {"status": "FAIL", "severity": "mandatory"},
            {"status": "FAIL", "severity": "mandatory"},
        ],
        clearance_findings=[
            {"status": "INSUFFICIENT_EVIDENCE", "severity": "mandatory"},
            {"status": "INSUFFICIENT_EVIDENCE", "severity": "mandatory"},
            {"status": "INSUFFICIENT_EVIDENCE", "severity": "mandatory"},
        ]
    )

    # Defects only: variance > 10% (+20) + 2 mandatory FAILs (2 * 20) = 60.
    # The 3 unfound clearances and the unread BOQ add NOTHING to the defect
    # score — they are gaps in what Atlas could read, not proven wrongdoing.
    # They surface on the coverage axis instead.
    assert score_res["defect_score"] == 60.0
    assert score_res["total_risk_score"] == 60.0      # legacy alias
    assert score_res["risk_level"] == "HIGH"
    assert score_res["recommendation"] == "SEND_BACK"

    # Coverage: 2 technical slots read, 3 clearances + BOQ unread → 2/6.
    assert score_res["evidence_coverage_pct"] == pytest.approx(33.3, abs=0.1)
    assert score_res["assessability"] == "PARTIALLY_ASSESSABLE"
    assert score_res["breakdown"]["clearance_defects"]["uncovered"] == 3


def test_missing_evidence_is_not_scored_as_failure():
    """
    The governance invariant: a DPR Atlas cannot read must not be reported as a
    corrupt DPR. No defects + low coverage → INSUFFICIENT_EVIDENCE, never
    ESCALATE_TO_VIGILANCE.
    """
    score_res = calculate_deterministic_risk_score(
        cost_variance_pct=None,
        boq_completeness="UNREADABLE_BOQ",
        technical_findings=[{"status": "INSUFFICIENT_EVIDENCE", "severity": "mandatory"}] * 40,
        clearance_findings=[{"status": "INSUFFICIENT_EVIDENCE", "severity": "mandatory"}] * 5,
    )

    assert score_res["defect_score"] == 0.0
    assert score_res["recommendation"] == "INSUFFICIENT_EVIDENCE"
    assert score_res["risk_level"] == "UNKNOWN"
    assert score_res["assessability"] == "INSUFFICIENT_EVIDENCE"
    assert score_res["evidence_coverage_pct"] == 0.0


def test_e2e_real_dpr_lifecycle():
    """
    End-to-end verification of the integrated DPR pipeline:
    UPLOAD -> PROCESS -> EXTRACTION -> RULES -> FINDINGS -> RISK -> BASELINE -> AUTHORITY APPROVAL
    """
    # Locate a real DPR fixture in static uploads. Match on the _DPR suffix, not
    # on "NH48": every upload is prefixed with its project id (PRJ-NH48-...), so
    # a bare "*NH48*" also matches the KERC order fixture sitting alongside it,
    # and whichever the filesystem returns first decides whether the test passes.
    static_uploads = Path(__file__).parent / "static" / "dpr_uploads"
    pdf_files = sorted(static_uploads.glob("*_DPR.pdf"))
    if not pdf_files:
        pdf_files = [p for p in sorted(static_uploads.glob("*.pdf")) if "KERC" not in p.name]
    
    assert len(pdf_files) > 0, "No sample PDF found in static uploads"
    sample_pdf = str(pdf_files[0])

    # 1. Process DPR file through integrated pipeline
    result = process_dpr_file_v2(sample_pdf, file_name=Path(sample_pdf).name, project_type="road")

    assert result["is_valid"] is True, f"DPR failed validation: {result.get('validation_errors')}"
    assert result["baseline"] is not None, "Baseline not generated"

    baseline = result["baseline"]
    checks = baseline["deterministic_checks"]

    # 2. Verify deterministic risk score attachment
    assert "risk_score" in checks, "Deterministic risk score missing from baseline checks"
    risk_info = checks["risk_score"]
    assert 0.0 <= risk_info["total_risk_score"] <= 100.0
    assert risk_info["recommendation"] in (
        "APPROVE", "APPROVE_WITH_CONDITIONS", "SEND_BACK",
        "ESCALATE_TO_VIGILANCE", "INSUFFICIENT_EVIDENCE",
    )

    # 3. Verify compliance findings evaluated
    findings = result["compliance_findings"]
    assert len(findings) > 0, "No compliance findings generated"
    assert all("status" in f for f in findings)
    assert all("rule_id" in f for f in findings)
    
    # Verify non-FAIL semantics (no missing/None actual is marked as FAIL)
    for f in findings:
        if f.get("actual") is None and not f.get("rule_id", "").startswith("CLR-"):
            assert f["status"] in ("INSUFFICIENT_EVIDENCE", "NOT_CHECKED", "NOT_APPLICABLE"), \
                f"Technical rule {f['rule_id']} with None actual was incorrectly marked {f['status']}"
        elif f.get("status") == "FAIL":
            assert f.get("actual") is not None, f"Rule {f['rule_id']} marked FAIL without actual value"

