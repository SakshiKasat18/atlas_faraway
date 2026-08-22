"""Targeted tests for the read-only Atlas evidence aggregation API."""

import json

import pytest
from fastapi.testclient import TestClient

import evidence_summary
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
    assert second_modules["satellite"]["state"] == "NOT_LINKED"
    assert second_modules["forensics"]["state"] == "NOT_LINKED"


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


def test_existing_legacy_artifacts_are_exposed_only_by_exact_project_id(tmp_path, monkeypatch):
    registry = tmp_path / "projects_registry.json"
    cache = tmp_path / "satellite_cache"
    twins = tmp_path / "digital_twins"
    storage = tmp_path / "storage"
    cache.mkdir()
    (cache / "dpr").mkdir()
    (twins / "LINKED-PROJECT").mkdir(parents=True)
    storage.mkdir()
    registry.write_text(json.dumps({"projects": {"LINKED-PROJECT": {"id": "LINKED-PROJECT"}}}))
    (cache / "LINKED-PROJECT.json").write_text(json.dumps({"id": "LINKED-PROJECT", "status": "NORMAL", "satellite_actual_pct": 40}))
    (cache / "dpr" / "LINKED-PROJECT.json").write_text(json.dumps({"project_id": "LINKED-PROJECT", "reported_progress_pct": 42}))
    ledger = {"LINKED-PROJECT": {"active_violations": [{"type": "SAFETY_VIOLATION", "description": "Missing hardhat"}], "timeline": [], "audit_ledger": []}}
    (storage / "audit_ledgers.json").write_text(json.dumps(ledger))
    cycle = {"cycle_id": "cycle-001", "project_id": "LINKED-PROJECT", "assurance_status": "COMPLETED", "dpr_analysis": {"investigations": [{"title": "Site concern", "severity": "HIGH"}]}, "cross_evidence": [{"rule_id": "CE-1", "title": "Correlated concern"}], "unified_risk": {"score": 55, "tier": "HIGH"}, "governance": {"status": "PENDING_REVIEW"}}
    (twins / "LINKED-PROJECT" / "cycle-001.json").write_text(json.dumps(cycle))

    monkeypatch.setattr(evidence_summary, "_PROJECT_REGISTRY_PATH", registry)
    monkeypatch.setattr(evidence_summary, "_SATELLITE_CACHE_DIR", cache)
    monkeypatch.setattr(evidence_summary, "_DIGITAL_TWINS_DIR", twins)
    monkeypatch.setattr(evidence_summary, "_LEDGER_PATHS", (storage / "audit_ledgers.json",))

    db = SessionLocal()
    try:
        project = models.Project(id="LINKED-PROJECT", name="Linked", client_authority="Authority")
        db.add(project)
        db.commit()
        result = evidence_summary.build_evidence_summary(db, project)
    finally:
        db.close()

    modules = result["modules"]
    assert modules["satellite"]["state"] == "AVAILABLE"
    assert modules["progress_claim"]["data"]["reported_progress_pct"] == 42
    assert modules["ppe_safety"]["state"] == "AVAILABLE"
    assert modules["ncri"]["state"] == "AVAILABLE"
    assert modules["investigations"]["state"] == "AVAILABLE"
    assert modules["cross_evidence"]["state"] == "AVAILABLE"
    assert modules["assurance_risk"]["data"]["score"] == 55
    assert modules["report"]["state"] == "AVAILABLE"
