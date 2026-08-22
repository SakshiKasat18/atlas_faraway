"""End-to-end canonical Atlas execution assurance workflow test."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import models
from database import Base, SessionLocal, engine
from main import app


client = TestClient(app)
BACKEND_DIR = Path(__file__).parent
SATELLITE_FILE = BACKEND_DIR / "satellite_cache" / "WF-TEST.json"


@pytest.fixture(autouse=True)
def clean_database_and_files():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    SATELLITE_FILE.unlink(missing_ok=True)
    evidence_root = BACKEND_DIR / "static" / "dpr_uploads" / "evidence" / "WF-TEST"
    if evidence_root.exists():
        for path in sorted(evidence_root.rglob("*"), reverse=True):
            if path.is_file():
                path.unlink()
            elif path.is_dir():
                path.rmdir()
        evidence_root.rmdir()


def _users() -> tuple[dict, dict, dict]:
    authority = client.post("/api/v1/auth/bootstrap-authority", json={
        "email": "workflow-authority@example.com",
        "password": "Password123!",
        "full_name": "Workflow Authority",
        "bootstrap_key": "atlas-authority-bootstrap-secret-2026",
    }).json()
    contractor = client.post("/api/v1/auth/register", json={
        "email": "workflow-contractor@example.com",
        "password": "Password123!",
        "full_name": "Workflow Contractor",
        "role": "CONTRACTOR",
    }).json()
    inspector = client.post("/api/v1/auth/register", json={
        "email": "workflow-inspector@example.com",
        "password": "Password123!",
        "full_name": "Workflow Inspector",
        "role": "INSPECTOR",
    }).json()
    return authority, contractor, inspector


def _headers(user: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {user['access_token']}"}


def _seed_approved_baseline(authority: dict) -> tuple[str, str]:
    project = client.post("/api/v1/projects", json={
        "id": "WF-TEST",
        "name": "Workflow Test Project",
        "client_authority": "Workflow Authority",
        "project_type": "road",
    }, headers=_headers(authority))
    assert project.status_code == 200
    db = SessionLocal()
    try:
        authority_user = db.query(models.User).filter(models.User.email == "workflow-authority@example.com").one()
        dpr = models.DPRDocument(
            project_id="WF-TEST",
            file_name="workflow.pdf",
            file_path="/tmp/workflow.pdf",
            file_size_bytes=100,
            sha256_hash="d" * 64,
            validation_status=models.DPRValidationStatus.BASELINE_READY,
            page_count=10,
            uploaded_by_user_id=authority_user.id,
        )
        db.add(dpr)
        db.flush()
        baseline = models.ProjectBaseline(
            project_id="WF-TEST",
            dpr_document_id=dpr.id,
            version_number=1,
            is_approved=True,
            approved_by_user_id=authority_user.id,
            project_name="Workflow Test Project",
            sanctioned_budget_cr=100,
        )
        db.add(baseline)
        db.commit()
        return dpr.id, baseline.id
    finally:
        db.close()


def test_complete_assurance_workflow_and_project_journey():
    authority, contractor, inspector = _users()
    _, baseline_id = _seed_approved_baseline(authority)

    cycle_response = client.post("/api/v1/projects/WF-TEST/assurance-cycles", json={
        "baseline_id": baseline_id,
        "period_start": "2026-08-22",
        "period_end": "2026-08-28",
        "baseline_progress_pct": 60,
    }, headers=_headers(authority))
    assert cycle_response.status_code == 200
    cycle = cycle_response.json()
    cycle_id = cycle["id"]
    assert cycle["status"] == "OPEN"

    forbidden_claim = client.post(f"/api/v1/assurance-cycles/{cycle_id}/claims", json={"claimed_progress_pct": 72}, headers=_headers(inspector))
    assert forbidden_claim.status_code == 403

    claim_response = client.post(f"/api/v1/assurance-cycles/{cycle_id}/claims", json={
        "claimed_progress_pct": 72,
        "issues": "Utility relocation remains open.",
        "delays": "Access delay at one work front.",
        "supporting_information": "Weekly progress statement attached separately.",
    }, headers=_headers(contractor))
    assert claim_response.status_code == 200
    claim_id = claim_response.json()["id"]

    field_response = client.post(
        f"/api/v1/assurance-cycles/{cycle_id}/evidence",
        data={"evidence_type": "FIELD_PROGRESS", "description": "Inspector-observed physical progress.", "observed_progress_pct": "58", "claim_id": claim_id},
        files={"file": ("progress.jpg", b"real-field-photo-bytes", "image/jpeg")},
        headers=_headers(inspector),
    )
    assert field_response.status_code == 200
    field = field_response.json()
    assert field["observed_progress_pct"] == 58
    assert field["sha256"]
    assert field["file_url"]

    SATELLITE_FILE.write_text(json.dumps({
        "id": "WF-TEST",
        "satellite_actual_pct": 59,
        "reported_progress_pct": 72,
        "discrepancy_pct": 13,
        "status": "LAG_WARNING",
        "confidence": 0.88,
        "evidence": "Persisted Sentinel observation indicates 59% physical progress.",
        "scanned_at": "2026-08-28T11:20:00Z",
    }))
    satellite_response = client.post(f"/api/v1/assurance-cycles/{cycle_id}/evidence/satellite", json={}, headers=_headers(inspector))
    assert satellite_response.status_code == 200
    assert satellite_response.json()["observed_progress_pct"] == 59

    verification_response = client.post(f"/api/v1/assurance-cycles/{cycle_id}/verify", json={}, headers=_headers(inspector))
    assert verification_response.status_code == 200
    result = verification_response.json()
    assert result["verification"]["status"] == "REVIEW_REQUIRED"
    assert result["verification"]["observed_progress_pct"] == 58.5
    assert result["verification"]["variance_pct"] == 13.5
    assert result["finding"]["title"] == "CORROBORATED CONCERN"
    finding_id = result["finding"]["id"]

    contractor_decision = client.post(f"/api/v1/findings/{finding_id}/decisions", json={"decision": "CONFIRM_CONCERN", "reason": "Not authorized"}, headers=_headers(contractor))
    assert contractor_decision.status_code == 403

    request_evidence = client.post(f"/api/v1/findings/{finding_id}/decisions", json={
        "decision": "REQUEST_EVIDENCE",
        "reason": "Provide measurement sheets supporting the reported progress.",
    }, headers=_headers(authority))
    assert request_evidence.status_code == 200
    assert request_evidence.json()["finding"]["status"] == "EVIDENCE_REQUESTED"

    close = client.post(f"/api/v1/findings/{finding_id}/decisions", json={
        "decision": "CLOSE",
        "reason": "Review concluded after authority assessment.",
    }, headers=_headers(authority))
    assert close.status_code == 200
    assert close.json()["cycle"]["status"] == "CLOSED"

    persisted = client.get(f"/api/v1/assurance-cycles/{cycle_id}", headers=_headers(inspector)).json()
    assert persisted["claim"]["claimed_progress_pct"] == 72
    assert len(persisted["evidence"]) == 2
    assert persisted["verification"]["status"] == "REVIEW_REQUIRED"
    assert persisted["findings"][0]["status"] == "CLOSED"
    assert len(persisted["findings"][0]["decisions"]) == 2

    journey = client.get("/api/v1/projects/WF-TEST/journey", headers=_headers(inspector)).json()
    event_types = [event["event_type"] for event in journey]
    for event_type in (
        "ASSURANCE_CYCLE_STARTED",
        "CLAIM_SUBMITTED",
        "EVIDENCE_ADDED",
        "SATELLITE_EVIDENCE_ADDED",
        "VERIFICATION_COMPLETED",
        "FINDING_CREATED",
        "AUTHORITY_DECISION",
        "FINDING_STATUS_CHANGED",
        "ASSURANCE_CYCLE_CLOSED",
    ):
        assert event_type in event_types
