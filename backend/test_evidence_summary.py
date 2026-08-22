"""Targeted tests for the read-only Atlas evidence aggregation API."""

import datetime

import pytest
from fastapi.testclient import TestClient

import models
from change_events import record_change_event
from database import Base, SessionLocal, engine
from main import app


client = TestClient(app)


@pytest.fixture(autouse=True)
def clean_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield


def _authority_token() -> str:
    response = client.post("/api/v1/auth/bootstrap-authority", json={
        "email": "evidence-authority@example.com",
        "password": "Password123!",
        "full_name": "Evidence Authority",
        "bootstrap_key": "atlas-authority-bootstrap-secret-2026",
    })
    return response.json()["access_token"]


def _seed_project_evidence() -> tuple[str, str, str]:
    db = SessionLocal()
    try:
        user = db.query(models.User).filter(models.User.email == "evidence-authority@example.com").one()
        project = models.Project(id="EVIDENCE-PROJECT", name="Evidence Project", client_authority="Authority", project_type="road")
        first_dpr = models.DPRDocument(
            project_id=project.id,
            file_name="first.pdf",
            file_path="/tmp/first.pdf",
            file_size_bytes=100,
            sha256_hash="a" * 64,
            validation_status=models.DPRValidationStatus.BASELINE_READY,
            page_count=10,
            validation_details={"total_pages": 10, "text_pages": 9, "ocr_pages": 1, "table_pages": 2, "pages_failed": 0},
            uploaded_by_user_id=user.id,
        )
        second_dpr = models.DPRDocument(
            project_id=project.id,
            file_name="second.pdf",
            file_path="/tmp/second.pdf",
            file_size_bytes=200,
            sha256_hash="b" * 64,
            validation_status=models.DPRValidationStatus.BASELINE_READY,
            page_count=20,
            validation_details={"total_pages": 20, "text_pages": 20, "ocr_pages": 0, "table_pages": 5, "pages_failed": 0},
            uploaded_by_user_id=user.id,
        )
        db.add_all([project, first_dpr, second_dpr])
        db.flush()
        first_baseline = models.ProjectBaseline(
            project_id=project.id,
            dpr_document_id=first_dpr.id,
            version_number=1,
            project_name="First Baseline",
            sanctioned_budget_cr=10,
            technical_specifications={"lanes": 2},
            deterministic_checks={"risk_score": {"total_risk_score": 20, "risk_level": "LOW", "recommendation": "APPROVE"}},
        )
        second_baseline = models.ProjectBaseline(
            project_id=project.id,
            dpr_document_id=second_dpr.id,
            version_number=2,
            project_name="Second Baseline",
            sanctioned_budget_cr=20,
            technical_specifications={"lanes": 4},
            deterministic_checks={"risk_score": {"total_risk_score": 60, "risk_level": "HIGH", "recommendation": "SEND_BACK"}},
        )
        db.add_all([first_baseline, second_baseline])
        db.flush()
        db.add(models.ComplianceFinding(
            project_id=project.id,
            dpr_document_id=second_dpr.id,
            rule_id="ROAD-TEST",
            category="geometry",
            severity="mandatory",
            status="FAIL",
            reason="Extracted value is below the required threshold.",
            evidence_text="Carriageway width: 3.0 m",
            page_number=4,
            confidence=0.9,
        ))
        record_change_event(db, project_id=project.id, event_type="BASELINE_GENERATED", actor=user, entity_type="PROJECT_BASELINE", entity_id=second_baseline.id)
        db.commit()
        return project.id, first_dpr.id, second_dpr.id
    finally:
        db.close()


def test_evidence_summary_tracks_selected_dpr_and_canonical_outputs():
    token = _authority_token()
    project_id, first_dpr_id, second_dpr_id = _seed_project_evidence()
    headers = {"Authorization": f"Bearer {token}"}

    first = client.get(f"/api/v1/projects/{project_id}/evidence-summary?dpr_id={first_dpr_id}", headers=headers)
    second = client.get(f"/api/v1/projects/{project_id}/evidence-summary?dpr_id={second_dpr_id}", headers=headers)
    assert first.status_code == second.status_code == 200

    first_modules = first.json()["modules"]
    second_modules = second.json()["modules"]
    assert first_modules["document"]["data"]["file_name"] == "first.pdf"
    assert second_modules["document"]["data"]["file_name"] == "second.pdf"
    assert first_modules["baseline"]["data"]["sanctioned_budget_cr"] == 10
    assert second_modules["baseline"]["data"]["sanctioned_budget_cr"] == 20
    assert first_modules["compliance"]["state"] == "NOT_RUN"
    assert second_modules["compliance"]["data"]["status_counts"] == {"FAIL": 1}
    assert second_modules["journey"]["data"]["event_count"] == 1
    assert second_modules["satellite"]["state"] == "NOT_RUN"
    assert second_modules["forensics"]["state"] == "NOT_RUN"


def test_evidence_summary_rejects_dpr_from_another_project():
    token = _authority_token()
    project_id, _, _ = _seed_project_evidence()
    db = SessionLocal()
    try:
        other = models.Project(id="OTHER-PROJECT", name="Other", client_authority="Authority")
        other_dpr = models.DPRDocument(project_id=other.id, file_name="other.pdf", file_path="/tmp/other.pdf", file_size_bytes=1, sha256_hash="c" * 64)
        db.add_all([other, other_dpr])
        db.commit()
        other_id = other_dpr.id
    finally:
        db.close()
    response = client.get(
        f"/api/v1/projects/{project_id}/evidence-summary?dpr_id={other_id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 404


def test_canonical_assurance_records_populate_execution_evidence_modules():
    token = _authority_token()
    db = SessionLocal()
    try:
        user = db.query(models.User).filter(models.User.email == "evidence-authority@example.com").one()
        contractor = models.Contractor(company_name="Canonical Contractor", ncri_score=82)
        project = models.Project(id="LINKED-PROJECT", name="Linked", client_authority="Authority", contractor=contractor)
        dpr = models.DPRDocument(project=project, file_name="linked.pdf", file_path="/tmp/linked.pdf", file_size_bytes=1, sha256_hash="e" * 64, validation_status=models.DPRValidationStatus.BASELINE_READY)
        baseline = models.ProjectBaseline(project=project, dpr_document=dpr, version_number=1, is_approved=True, approved_by_user_id=user.id)
        db.add_all([contractor, project, dpr, baseline])
        db.flush()
        cycle = models.AssuranceCycle(project=project, baseline=baseline, sequence_number=1, period_start=datetime.date(2026, 1, 1), period_end=datetime.date(2026, 1, 7), baseline_progress_pct=30, status="CLOSED", created_by_user_id=user.id)
        db.add(cycle)
        db.flush()
        claim = models.ProgressClaim(project=project, cycle=cycle, claimed_progress_pct=42, submitted_by_user_id=user.id)
        db.add(claim)
        db.flush()
        satellite = models.EvidenceArtifact(project=project, cycle=cycle, claim=claim, evidence_type="SATELLITE_OBSERVATION", source="SATELLITE", observed_progress_pct=40, observation={"status": "NORMAL"}, analysis_status="COMPLETED")
        analyzed_image = models.EvidenceArtifact(project=project, cycle=cycle, claim=claim, evidence_type="SAFETY_PHOTO", source="INSPECTOR", observation={"ppe": {"violations": ["NO-Hardhat"]}, "forensics": {"tampering_detected": False}}, analysis_status="COMPLETED", integrity_status="VERIFIED")
        db.add_all([satellite, analyzed_image])
        db.flush()
        verification = models.VerificationResult(project=project, cycle=cycle, claim=claim, status="ALIGNED", claimed_progress_pct=42, observed_progress_pct=40, variance_pct=2, threshold_pct=10, confidence=0.9, method="TEST", method_version="1", summary="Aligned", evidence_ids=[satellite.id])
        db.add(verification)
        db.flush()
        corroboration = models.CorroborationResult(project=project, cycle=cycle, verification=verification, status="CLEAR", source_evidence_ids=[satellite.id], source_types=["SATELLITE_OBSERVATION"], confidence=0.9, summary="Clear")
        report = models.AssuranceReport(project=project, cycle=cycle, report_data={"canonical_workflow": {}}, generated_by_user_id=user.id)
        db.add_all([corroboration, report])
        db.commit()
    finally:
        db.close()
    response = client.get("/api/v1/projects/LINKED-PROJECT/evidence-summary", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    modules = response.json()["modules"]
    assert modules["satellite"]["state"] == "AVAILABLE"
    assert modules["progress_claim"]["data"]["reported_progress_pct"] == 42
    assert modules["ppe_safety"]["state"] == "AVAILABLE"
    assert modules["ncri"]["state"] == "AVAILABLE"
    assert modules["forensics"]["state"] == "AVAILABLE"
    assert modules["assurance_cycle"]["data"]["sequence_number"] == 1
    assert modules["investigations"]["state"] == "NOT_RUN"
    assert modules["cross_evidence"]["state"] == "AVAILABLE"
    assert modules["cross_evidence"]["data"][0]["status"] == "CLEAR"
    assert modules["assurance_risk"]["state"] == "NOT_RUN"
    assert modules["report"]["state"] == "AVAILABLE"
