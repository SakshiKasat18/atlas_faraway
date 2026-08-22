"""End-to-end canonical Atlas execution assurance workflow test."""

import datetime
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import models
import assurance_router
from database import Base, SessionLocal, engine
from main import app


client = TestClient(app)
BACKEND_DIR = Path(__file__).parent


@pytest.fixture(autouse=True)
def clean_database_and_files():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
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
        "bbox": [73.0, 19.0, 73.1, 19.1],
        "latitude": 19.05,
        "longitude": 73.05,
        "planned_start_date": "2024-01-01",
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


def test_complete_assurance_workflow_and_project_journey(monkeypatch):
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

    import satellite
    monkeypatch.setattr(satellite, "analyze_project", lambda project_id, current_date=None, run_ml=False, project_config=None, persist_cache=True: {
        "id": project_id,
        "bbox": project_config["bbox"],
        "satellite_actual_pct": 59,
        "status": "AWAITING_DPR",
        "confidence": 0.88,
        "evidence": "Deterministic satellite observation indicates 59% physical progress.",
        "data_source": "Sentinel-2 L2A via element84 earth-search STAC",
        "stac_url": satellite.STAC_URL,
        "collection": satellite.COLLECTION,
        "method": "Existing satellite engine",
        "baseline_date": "2024-01-01",
        "current_date": "2026-08-28",
        "baseline_scene_id": "BASELINE-SCENE",
        "current_scene_id": "CURRENT-SCENE",
        "scanned_at": "2026-08-28T11:20:00Z",
    })
    satellite_response = client.post(f"/api/v1/assurance-cycles/{cycle_id}/evidence/satellite", json={}, headers=_headers(inspector))
    assert satellite_response.status_code == 200
    assert satellite_response.json()["observed_progress_pct"] == 59

    verification_response = client.post(f"/api/v1/assurance-cycles/{cycle_id}/verify", json={}, headers=_headers(inspector))
    assert verification_response.status_code == 200
    result = verification_response.json()
    assert result["verification"]["status"] == "REVIEW_REQUIRED"
    assert result["verification"]["observed_progress_pct"] == 58.5
    assert result["verification"]["variance_pct"] == 13.5
    assert result["corroboration"]["status"] == "CORROBORATED_CONCERN"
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

    additional_evidence = client.post(
        f"/api/v1/assurance-cycles/{cycle_id}/evidence",
        data={"evidence_type": "FIELD_PROGRESS", "description": "Additional authority-requested field observation.", "observed_progress_pct": "57", "claim_id": claim_id},
        files={"file": ("additional-progress.jpg", b"additional-field-photo", "image/jpeg")},
        headers=_headers(inspector),
    )
    assert additional_evidence.status_code == 200
    reverification = client.post(f"/api/v1/assurance-cycles/{cycle_id}/verify", json={}, headers=_headers(inspector))
    assert reverification.status_code == 200
    assert reverification.json()["verification"]["id"] == result["verification"]["id"]
    assert reverification.json()["finding"]["id"] == finding_id
    assert reverification.json()["finding"]["status"] == "OPEN"

    close = client.post(f"/api/v1/findings/{finding_id}/decisions", json={
        "decision": "CLOSE",
        "reason": "Review concluded after authority assessment.",
    }, headers=_headers(authority))
    assert close.status_code == 200
    assert close.json()["cycle"]["status"] == "CLOSED"

    persisted = client.get(f"/api/v1/assurance-cycles/{cycle_id}", headers=_headers(inspector)).json()
    assert persisted["claim"]["claimed_progress_pct"] == 72
    assert len(persisted["evidence"]) == 3
    assert persisted["verification"]["status"] == "REVIEW_REQUIRED"
    assert persisted["findings"][0]["status"] == "CLOSED"
    assert len(persisted["findings"][0]["decisions"]) == 2
    assert persisted["corroboration"]["status"] == "CORROBORATED_CONCERN"

    generated_report = client.post(f"/api/v1/assurance-cycles/{cycle_id}/report", json={}, headers=_headers(authority))
    assert generated_report.status_code == 200
    report = client.get(f"/api/v1/assurance-cycles/{cycle_id}/report?format=json", headers=_headers(inspector))
    assert report.status_code == 200
    assert report.json()["canonical_workflow"]["claim"]["claimed_progress_pct"] == 72
    html_report = client.get(f"/api/v1/assurance-cycles/{cycle_id}/report?format=html", headers=_headers(inspector))
    assert html_report.status_code == 200
    assert "Atlas Assurance" in html_report.text

    assert client.post(f"/api/v1/assurance-cycles/{cycle_id}/verify", json={}, headers=_headers(inspector)).status_code == 409
    assert client.post(f"/api/v1/assurance-cycles/{cycle_id}/evidence/satellite", json={}, headers=_headers(inspector)).status_code == 409
    assert client.post(f"/api/v1/findings/{finding_id}/decisions", json={"decision": "CONFIRM_CONCERN", "reason": "Too late"}, headers=_headers(authority)).status_code == 409

    journey = client.get("/api/v1/projects/WF-TEST/journey", headers=_headers(inspector)).json()
    event_types = [event["event_type"] for event in journey]
    for event_type in (
        "ASSURANCE_CYCLE_STARTED",
        "CLAIM_SUBMITTED",
        "EVIDENCE_ADDED",
        "SATELLITE_OBSERVATION_ADDED",
        "VERIFICATION_COMPLETED",
        "CORROBORATION_COMPLETED",
        "FINDING_CREATED",
        "AUTHORITY_DECISION_RECORDED",
        "FINDING_STATUS_CHANGED",
        "ASSURANCE_CYCLE_CLOSED",
        "REPORT_GENERATED",
    ):
        assert event_type in event_types


def test_verification_without_independent_observation_is_insufficient_evidence():
    authority, contractor, inspector = _users()
    _, baseline_id = _seed_approved_baseline(authority)
    cycle = client.post("/api/v1/projects/WF-TEST/assurance-cycles", json={
        "baseline_id": baseline_id,
        "period_start": "2026-09-01",
        "period_end": "2026-09-07",
        "baseline_progress_pct": 60,
    }, headers=_headers(authority)).json()
    client.post(f"/api/v1/assurance-cycles/{cycle['id']}/claims", json={"claimed_progress_pct": 70}, headers=_headers(contractor))
    result = client.post(f"/api/v1/assurance-cycles/{cycle['id']}/verify", json={}, headers=_headers(inspector))
    assert result.status_code == 200
    assert result.json()["verification"]["status"] == "INSUFFICIENT_EVIDENCE"
    assert result.json()["corroboration"]["status"] == "INSUFFICIENT_EVIDENCE"
    assert result.json()["finding"] is None
    premature_report = client.post(f"/api/v1/assurance-cycles/{cycle['id']}/report", json={}, headers=_headers(authority))
    assert premature_report.status_code == 409
    closed = client.post(f"/api/v1/assurance-cycles/{cycle['id']}/close", json={"reason": "Authority accepts the insufficient-evidence outcome for this period."}, headers=_headers(authority))
    assert closed.status_code == 200
    assert closed.json()["status"] == "CLOSED"
    report = client.post(f"/api/v1/assurance-cycles/{cycle['id']}/report", json={}, headers=_headers(authority))
    assert report.status_code == 200
    next_cycle = client.post("/api/v1/projects/WF-TEST/assurance-cycles", json={
        "baseline_id": baseline_id,
        "period_start": "2026-09-08",
        "period_end": "2026-09-14",
        "baseline_progress_pct": 60,
    }, headers=_headers(authority))
    assert next_cycle.status_code == 200


def test_safety_and_forensic_analysis_persist_structured_results(monkeypatch):
    authority, _, inspector = _users()
    _, baseline_id = _seed_approved_baseline(authority)
    cycle = client.post("/api/v1/projects/WF-TEST/assurance-cycles", json={
        "baseline_id": baseline_id,
        "period_start": "2026-10-01",
        "period_end": "2026-10-07",
        "baseline_progress_pct": 20,
    }, headers=_headers(authority)).json()

    image_buffer = BytesIO()
    Image.new("RGB", (64, 64), color=(180, 170, 120)).save(image_buffer, format="JPEG")
    image_bytes = image_buffer.getvalue()
    monkeypatch.setattr(assurance_router, "analyze_ppe_image", lambda path: ({
        "analysis_type": "PPE_SITE_SAFETY",
        "analysis_status": "COMPLETED",
        "violation_detected": True,
        "violations": ["NO-Hardhat"],
        "severity": "CRITICAL",
        "objects": [{"label": "NO-Hardhat", "confidence": 0.91}],
        "object_count": 1,
        "confidence": 0.91,
        "model": "test-existing-engine",
        "method": "existing PPE adapter",
    }, image_bytes))

    safety = client.post(
        f"/api/v1/assurance-cycles/{cycle['id']}/evidence",
        data={"evidence_type": "SAFETY_PHOTO", "description": "Safety inspection image"},
        files={"file": ("safety.jpg", image_bytes, "image/jpeg")},
        headers=_headers(inspector),
    )
    assert safety.status_code == 200
    payload = safety.json()
    assert payload["analysis_status"] == "COMPLETED"
    assert payload["observation"]["ppe"]["violations"] == ["NO-Hardhat"]
    assert payload["observation"]["forensics"]["analysis_type"] == "IMAGE_INTEGRITY"
    assert payload["integrity_status"] in {"VERIFIED", "TAMPERING_DETECTED"}

    unsupported = client.post(
        f"/api/v1/assurance-cycles/{cycle['id']}/evidence",
        data={"evidence_type": "FIELD_PROGRESS", "description": "Unsupported image", "observed_progress_pct": "10"},
        files={"file": ("bad.jpg", b"not-an-image", "image/jpeg")},
        headers=_headers(inspector),
    )
    assert unsupported.status_code == 200
    assert unsupported.json()["analysis_status"] == "FAILED"
    assert unsupported.json()["analysis_error"]

    journey = client.get("/api/v1/projects/WF-TEST/journey", headers=_headers(inspector)).json()
    event_types = [event["event_type"] for event in journey]
    assert "PPE_ANALYSIS_COMPLETED" in event_types
    assert "FORENSIC_ANALYSIS_COMPLETED" in event_types
    assert "FORENSIC_ANALYSIS_FAILED" in event_types


def test_satellite_adapter_uses_canonical_sql_project_configuration(monkeypatch):
    authority, _, inspector = _users()
    _, baseline_id = _seed_approved_baseline(authority)
    db = SessionLocal()
    try:
        project = db.query(models.Project).filter(models.Project.id == "WF-TEST").one()
        project.bbox = [73.0, 19.0, 73.1, 19.1]
        project.latitude = 19.05
        project.longitude = 73.05
        project.planned_start_date = datetime.date(2024, 1, 1)
        db.commit()
    finally:
        db.close()
    cycle = client.post("/api/v1/projects/WF-TEST/assurance-cycles", json={
        "baseline_id": baseline_id,
        "period_start": "2026-11-01",
        "period_end": "2026-11-07",
        "baseline_progress_pct": 25,
    }, headers=_headers(authority)).json()
    captured = {}
    import satellite
    def fake_analyze(project_id, current_date=None, run_ml=False, project_config=None, persist_cache=True):
        captured["project_id"] = project_id
        captured["config"] = project_config
        captured["persist_cache"] = persist_cache
        return {
            "id": project_id,
            "bbox": project_config["bbox"],
            "satellite_actual_pct": 24,
            "reported_progress_pct": None,
            "discrepancy_pct": None,
            "status": "NORMAL",
            "confidence": 0.8,
            "evidence": "Live canonical project observation.",
            "data_source": "Sentinel-2 L2A via element84 earth-search STAC",
            "stac_url": satellite.STAC_URL,
            "collection": satellite.COLLECTION,
            "method": "Existing satellite engine",
            "baseline_date": "2024-01-01",
            "current_date": "2026-11-07",
            "baseline_scene_id": "S2-BASELINE-TEST-SCENE",
            "current_scene_id": "S2-CURRENT-TEST-SCENE",
            "scanned_at": "2026-11-07T10:00:00Z",
        }
    monkeypatch.setattr(satellite, "analyze_project", fake_analyze)
    result = client.post(f"/api/v1/assurance-cycles/{cycle['id']}/evidence/satellite?refresh=true", json={}, headers=_headers(inspector))
    assert result.status_code == 200
    assert captured["project_id"] == "WF-TEST"
    assert captured["config"]["bbox"] == [73.0, 19.0, 73.1, 19.1]
    assert captured["persist_cache"] is False
    assert result.json()["metadata"]["observation_mode"] == "LIVE"
    assert result.json()["source"] == "SATELLITE"


def test_milestone_to_cycle_linkage_valid_submission():
    """
    Focused regression test for CMRL-P2-C4 canonical milestone submission:
    - Active assurance cycle (e.g. 2026-09-01 -> 2026-12-31)
    - Milestone 05 on cycle baseline submitted via canonical UUID, sequence string ('5' / '05'), or name ('Milestone 05')
    - Verifies proper linkage and persistence with canonical milestone UUID.
    """
    authority, contractor, _ = _users()
    db = SessionLocal()
    try:
        # Create dedicated project and baseline
        proj = models.Project(
            id="CMRL-P2-C4",
            name="Chennai Metro Rail Phase II Corridor 4",
            client_authority="Chennai Metro Rail Limited (CMRL)",
            project_type="rail",
        )
        db.merge(proj)
        db.commit()

        authority_user = db.query(models.User).filter(models.User.email == "workflow-authority@example.com").one()
        dpr = models.DPRDocument(
            id="dpr-cmrl-p2-c4",
            project_id="CMRL-P2-C4",
            file_name="CMRL_Phase_II_Corridor_4.pdf",
            file_path="/tmp/cmrl.pdf",
            file_size_bytes=1000,
            sha256_hash="c" * 64,
            validation_status=models.DPRValidationStatus.BASELINE_READY,
            page_count=20,
            uploaded_by_user_id=authority_user.id,
        )
        db.merge(dpr)
        db.flush()

        baseline = models.ProjectBaseline(
            id="baseline-cmrl-p2-c4-v1",
            project_id="CMRL-P2-C4",
            dpr_document_id=dpr.id,
            version_number=1,
            is_approved=True,
            approved_by_user_id=authority_user.id,
            project_name="Chennai Metro Rail Phase II Corridor 4",
            sanctioned_budget_cr=5400.0,
        )
        db.merge(baseline)
        db.flush()

        # Seed milestones 1 through 5
        m5 = models.Milestone(
            id="ms-cmrl-05-uuid",
            project_id="CMRL-P2-C4",
            baseline_id=baseline.id,
            sequence_order=5,
            name="Milestone 05",
            description="Underground Station Box & Cross-over Structure",
            physical_weightage_pct=20.0,
            financial_value_cr=1080.0,
        )
        db.merge(m5)
        db.commit()
    finally:
        db.close()

    # Start active assurance cycle: 2026-09-01 -> 2026-12-31
    cycle_res = client.post("/api/v1/projects/CMRL-P2-C4/assurance-cycles", json={
        "baseline_id": "baseline-cmrl-p2-c4-v1",
        "period_start": "2026-09-01",
        "period_end": "2026-12-31",
        "baseline_progress_pct": 45,
    }, headers=_headers(authority))
    assert cycle_res.status_code == 200
    cycle_id = cycle_res.json()["id"]

    # 1. Submit claim using sequence number string (as sent by dropdowns rendering sequence)
    claim_res1 = client.post(f"/api/v1/assurance-cycles/{cycle_id}/claims", json={
        "claimed_progress_pct": 50,
        "milestone_id": "5",
        "completed_milestone_ids": ["5"],
        "issues": "None",
    }, headers=_headers(contractor))
    assert claim_res1.status_code == 200
    claim1 = claim_res1.json()
    assert claim1["milestone_id"] == "ms-cmrl-05-uuid", "Should resolve to canonical milestone UUID"
    assert claim1["completed_milestone_ids"] == ["ms-cmrl-05-uuid"]


def test_milestone_to_cycle_linkage_rejects_other_baseline_milestone():
    """
    Focused regression test verifying that milestones from another baseline or project
    are strictly rejected with 404 "Milestone does not belong to the cycle baseline".
    """
    authority, contractor, _ = _users()
    db = SessionLocal()
    try:
        authority_user = db.query(models.User).filter(models.User.email == "workflow-authority@example.com").one()
        # Create Project A & Baseline A
        proj_a = models.Project(id="PROJ-A", name="Project A", client_authority="Auth A", project_type="road")
        db.merge(proj_a)
        dpr_a = models.DPRDocument(
            id="dpr-a", project_id="PROJ-A", file_name="a.pdf", file_path="/tmp/a.pdf",
            file_size_bytes=100, sha256_hash="a" * 64, validation_status=models.DPRValidationStatus.BASELINE_READY,
            uploaded_by_user_id=authority_user.id,
        )
        db.merge(dpr_a)
        bl_a = models.ProjectBaseline(
            id="bl-a", project_id="PROJ-A", dpr_document_id=dpr_a.id, version_number=1,
            is_approved=True, approved_by_user_id=authority_user.id,
        )
        db.merge(bl_a)
        m_a = models.Milestone(
            id="ms-a-01", project_id="PROJ-A", baseline_id=bl_a.id, sequence_order=1, name="Milestone A1"
        )
        db.merge(m_a)

        # Create Project B & Baseline B with milestone B1
        proj_b = models.Project(id="PROJ-B", name="Project B", client_authority="Auth B", project_type="road")
        db.merge(proj_b)
        dpr_b = models.DPRDocument(
            id="dpr-b", project_id="PROJ-B", file_name="b.pdf", file_path="/tmp/b.pdf",
            file_size_bytes=100, sha256_hash="b" * 64, validation_status=models.DPRValidationStatus.BASELINE_READY,
            uploaded_by_user_id=authority_user.id,
        )
        db.merge(dpr_b)
        bl_b = models.ProjectBaseline(
            id="bl-b", project_id="PROJ-B", dpr_document_id=dpr_b.id, version_number=1,
            is_approved=True, approved_by_user_id=authority_user.id,
        )
        db.merge(bl_b)
        m_b = models.Milestone(
            id="ms-b-01", project_id="PROJ-B", baseline_id=bl_b.id, sequence_order=1, name="Milestone B1"
        )
        db.merge(m_b)
        db.commit()
    finally:
        db.close()

    # Start cycle for Project A
    cycle_a = client.post("/api/v1/projects/PROJ-A/assurance-cycles", json={
        "baseline_id": "bl-a",
        "period_start": "2026-09-01",
        "period_end": "2026-09-30",
        "baseline_progress_pct": 10,
    }, headers=_headers(authority)).json()

    # 1. Attempt to submit claim on Cycle A with Milestone from Baseline B
    res_foreign = client.post(f"/api/v1/assurance-cycles/{cycle_a['id']}/claims", json={
        "claimed_progress_pct": 15,
        "milestone_id": "ms-b-01",
    }, headers=_headers(contractor))
    assert res_foreign.status_code == 404
    assert res_foreign.json()["detail"] == "Milestone does not belong to the cycle baseline"

    # 2. Attempt to submit claim with fake/non-existent milestone ID
    res_fake = client.post(f"/api/v1/assurance-cycles/{cycle_a['id']}/claims", json={
        "claimed_progress_pct": 15,
        "milestone_id": "non-existent-milestone-99",
    }, headers=_headers(contractor))
    assert res_fake.status_code == 404
    assert res_fake.json()["detail"] == "Milestone does not belong to the cycle baseline"

