"""
Focused tests for the canonical assurance report.

Covers what the report must guarantee: it can only exist for a closed cycle, it
is persisted, it carries the whole canonical chain, it is reachable only with a
valid session, and it is built purely from SQL records — never from the legacy
digital-twin JSON or the projects registry.
"""

from __future__ import annotations

import datetime

import pytest
from fastapi.testclient import TestClient

import assurance_router
import models
import report_generator
from api_router import seed_demo_users
from database import Base, SessionLocal, engine
from main import app

client = TestClient(app)

PROJECT_ID = "REPORT-TEST"


@pytest.fixture(autouse=True)
def clean_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_demo_users(db)
    finally:
        db.close()
    yield


def _headers(role: str) -> dict:
    token = client.post("/api/v1/auth/demo-login", json={"role": role}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _seed_full_cycle(close: bool = True) -> str:
    """Build a complete cycle directly in SQL and return the cycle id."""
    db = SessionLocal()
    try:
        inspector = db.query(models.User).filter(models.User.role == models.UserRole.INSPECTOR).first()
        project = models.Project(
            id=PROJECT_ID, name="Report Test Corridor", client_authority="Test Authority",
            project_type="building", latitude=13.05, longitude=80.10,
            bbox=[80.08, 13.03, 80.13, 13.07], planned_start_date=datetime.date(2021, 1, 1),
        )
        db.add(project)
        dpr = models.DPRDocument(
            project_id=PROJECT_ID, file_name="dpr.pdf", file_path="/tmp/dpr.pdf",
            file_size_bytes=2048, sha256_hash="a" * 64, page_count=42,
            validation_details={"total_chars": 12345},
        )
        db.add(dpr)
        db.flush()
        baseline = models.ProjectBaseline(
            project_id=PROJECT_ID, dpr_document_id=dpr.id, version_number=1, is_approved=True,
            sanctioned_budget_cr=1200.0, duration_months=48.0,
            deterministic_checks={"risk_score": {"total_risk_score": 20.0, "risk_level": "LOW"}},
        )
        db.add(baseline)
        db.flush()
        cycle = models.AssuranceCycle(
            project_id=PROJECT_ID, baseline_id=baseline.id, sequence_number=1,
            period_start=datetime.date(2026, 8, 1), period_end=datetime.date(2026, 8, 22),
            baseline_progress_pct=60.0, status="OPEN",
        )
        db.add(cycle)
        db.flush()
        claim = models.ProgressClaim(
            project_id=PROJECT_ID, cycle_id=cycle.id, claimed_progress_pct=72.0,
            submitted_by_user_id=inspector.id if inspector else None,
        )
        db.add(claim)
        db.flush()
        evidence = models.EvidenceArtifact(
            project_id=PROJECT_ID, cycle_id=cycle.id, claim_id=claim.id,
            evidence_type="SATELLITE_OBSERVATION", description="Sentinel-2 observation.",
            observed_progress_pct=16.87, actor_type="SYSTEM", source="SATELLITE",
            analysis_status="COMPLETED", integrity_status="VERIFIED",
            metadata_json={"data_source": "Sentinel-2 L2A via element84 earth-search STAC"},
            provenance={"current_scene_id": "S2A_44PLV_20260715_0_L2A",
                        "data_source": "Sentinel-2 L2A via element84 earth-search STAC"},
        )
        db.add(evidence)
        verification = models.VerificationResult(
            project_id=PROJECT_ID, cycle_id=cycle.id, claim_id=claim.id,
            status="REVIEW_REQUIRED", claimed_progress_pct=72.0, observed_progress_pct=37.44,
            variance_pct=34.56, threshold_pct=10.0, confidence=0.9,
            method="CLAIM_OBSERVATION_VARIANCE", method_version="1.0",
            summary="Claimed progress exceeds observed progress.",
        )
        db.add(verification)
        db.flush()
        corroboration = models.CorroborationResult(
            project_id=PROJECT_ID, cycle_id=cycle.id, verification_id=verification.id,
            status="INCONCLUSIVE", confidence=0.5, source_types=["FIELD_PROGRESS", "SATELLITE_OBSERVATION"],
            source_evidence_ids=[evidence.id], summary="Independent observations disagree.",
        )
        db.add(corroboration)
        finding = models.AssuranceFinding(
            project_id=PROJECT_ID, cycle_id=cycle.id, verification_id=verification.id,
            finding_type="PROGRESS_VARIANCE", title="PROGRESS VARIANCE REQUIRES REVIEW",
            summary="Claimed progress materially exceeds observed progress.",
            severity="HIGH", confidence=0.9, status="CLOSED" if close else "OPEN",
        )
        db.add(finding)
        if close:
            cycle.status = "CLOSED"
            cycle.closed_at = datetime.datetime.utcnow()
        db.commit()
        return cycle.id
    finally:
        db.close()


def test_01_report_requires_a_closed_cycle():
    cycle_id = _seed_full_cycle(close=False)
    response = client.post(f"/api/v1/assurance-cycles/{cycle_id}/report", headers=_headers("AUTHORITY"))
    assert response.status_code == 409
    assert "closed" in response.json()["detail"].lower()

    db = SessionLocal()
    try:
        assert db.query(models.AssuranceReport).count() == 0, "no report may be persisted for an open cycle"
    finally:
        db.close()


def test_02_report_is_persisted_and_carries_the_canonical_chain():
    cycle_id = _seed_full_cycle()
    created = client.post(f"/api/v1/assurance-cycles/{cycle_id}/report", headers=_headers("AUTHORITY"))
    assert created.status_code == 200, created.text

    db = SessionLocal()
    try:
        stored = db.query(models.AssuranceReport).one()
        assert stored.cycle_id == cycle_id
        data = stored.report_data
    finally:
        db.close()

    chain = data["canonical_workflow"]
    assert chain["cycle"]["status"] == "CLOSED"
    assert chain["claim"]["claimed_progress_pct"] == 72.0
    assert any(item["evidence_type"] == "SATELLITE_OBSERVATION" for item in chain["evidence"])
    assert chain["verification"]["status"] == "REVIEW_REQUIRED"
    assert chain["corroboration"]["status"] == "INCONCLUSIVE"
    assert chain["findings"][0]["finding_type"] == "PROGRESS_VARIANCE"
    # DPR and project identity travel with it
    assert data["section_2_project_overview"]
    assert data["section_3_dpr_intelligence"]


def test_03_report_requires_authentication():
    """
    A plain browser link cannot attach a JWT. The endpoint must stay protected
    regardless — the frontend fetches it through the authenticated API client.
    """
    cycle_id = _seed_full_cycle()
    client.post(f"/api/v1/assurance-cycles/{cycle_id}/report", headers=_headers("AUTHORITY"))

    for fmt in ("json", "html"):
        anonymous = client.get(f"/api/v1/assurance-cycles/{cycle_id}/report?format={fmt}")
        assert anonymous.status_code == 401, f"format={fmt} was reachable without a session"

        authorised = client.get(f"/api/v1/assurance-cycles/{cycle_id}/report?format={fmt}",
                                headers=_headers("AUTHORITY"))
        assert authorised.status_code == 200
    assert "text/html" in authorised.headers["content-type"]


def test_04_report_generation_is_idempotent_per_cycle():
    """A closed cycle is immutable, so the persisted snapshot must not be duplicated."""
    cycle_id = _seed_full_cycle()
    first = client.post(f"/api/v1/assurance-cycles/{cycle_id}/report", headers=_headers("AUTHORITY")).json()
    second = client.post(f"/api/v1/assurance-cycles/{cycle_id}/report", headers=_headers("AUTHORITY")).json()
    assert first["id"] == second["id"]

    db = SessionLocal()
    try:
        assert db.query(models.AssuranceReport).count() == 1
    finally:
        db.close()


def test_05_report_never_falls_back_to_the_legacy_digital_twin(monkeypatch):
    """
    report_generator still supports its legacy JSON sources for the old CLI path.
    The canonical route must never reach them.
    """
    def _boom(*args, **kwargs):
        raise AssertionError("canonical report consulted a legacy JSON source")

    monkeypatch.setattr(report_generator.digital_twin, "load_project_cycles", _boom)
    monkeypatch.setattr(report_generator.policy_loader, "get_projects_registry", _boom)

    cycle_id = _seed_full_cycle()
    response = client.post(f"/api/v1/assurance-cycles/{cycle_id}/report", headers=_headers("AUTHORITY"))
    assert response.status_code == 200, response.text


def test_06_missing_report_is_reported_not_invented():
    cycle_id = _seed_full_cycle()
    response = client.get(f"/api/v1/assurance-cycles/{cycle_id}/report?format=json",
                          headers=_headers("AUTHORITY"))
    assert response.status_code == 404
    assert "not been generated" in response.json()["detail"]


def test_07_unsupported_format_is_rejected():
    cycle_id = _seed_full_cycle()
    client.post(f"/api/v1/assurance-cycles/{cycle_id}/report", headers=_headers("AUTHORITY"))
    response = client.get(f"/api/v1/assurance-cycles/{cycle_id}/report?format=pdf",
                          headers=_headers("AUTHORITY"))
    assert response.status_code == 400


def test_08_closed_cycle_narrative_does_not_claim_actions_are_pending():
    """
    The renderer's status vocabulary predates the canonical state machine. A
    CLOSED cycle fell through to the default and the executive summary read
    "Governance actions remain pending review" under a CLOSED heading.
    """
    cycle_id = _seed_full_cycle()
    client.post(f"/api/v1/assurance-cycles/{cycle_id}/report", headers=_headers("AUTHORITY"))
    data = client.get(f"/api/v1/assurance-cycles/{cycle_id}/report?format=json",
                      headers=_headers("AUTHORITY")).json()

    summary = data["section_1_executive_summary"]
    assert summary["governance_status"] == "CLOSED"
    # Only the governance clause is under test. "Unified risk was classified as
    # PENDING REVIEW" is a separate field and legitimately pending — no
    # canonical unified-risk model exists, and it is not invented.
    governance_clause = summary["summary_text"].lower().split("governance actions", 1)[1]
    assert "pending" not in governance_clause, summary["summary_text"]
    assert "closed" in governance_clause
