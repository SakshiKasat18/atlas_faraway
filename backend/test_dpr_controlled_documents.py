"""Regression tests for the authored valid and invalid DPR documents."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import models
from api_router import seed_demo_users
from database import Base, SessionLocal, engine
from main import app


BACKEND_DIR = Path(__file__).parent
VALID_PDF = BACKEND_DIR / "static" / "dpr_uploads" / "CMRL_Phase_II_Corridor_4_C4-EV-02_DPR_Demo.pdf"
INVALID_PDF = BACKEND_DIR / "static" / "Pune_Urban_Elevated_Road_DPR_Test_Invalid.pdf"
client = TestClient(app)


@pytest.fixture(autouse=True)
def clean_database_and_uploads():
    assert VALID_PDF.is_file(), f"required fixture missing: {VALID_PDF}"
    assert INVALID_PDF.is_file(), f"required fixture missing: {INVALID_PDF}"
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_demo_users(db)
    finally:
        db.close()
    yield
    upload_root = BACKEND_DIR / "static" / "dpr_uploads"
    for prefix in ("CONTROLLED-VALID_", "CONTROLLED-INVALID_"):
        for path in upload_root.glob(f"{prefix}*"):
            path.unlink(missing_ok=True)


def _headers() -> dict[str, str]:
    token = client.post("/api/v1/auth/demo-login", json={"role": "AUTHORITY"}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _process(project_id: str, source: Path) -> tuple[dict, str, dict[str, str]]:
    headers = _headers()
    created = client.post("/api/v1/projects", json={
        "id": project_id,
        "name": "Registered project name must not replace DPR identity",
        "client_authority": "Registered authority must not replace DPR authority",
        "project_type": "road",
    }, headers=headers)
    assert created.status_code == 200, created.text
    with source.open("rb") as handle:
        uploaded = client.post(f"/api/v1/projects/{project_id}/dprs", files={"file": (source.name, handle, "application/pdf")}, headers=headers)
    assert uploaded.status_code == 200, uploaded.text
    dpr_id = uploaded.json()["dpr_id"]
    processed = client.post(f"/api/v1/dprs/{dpr_id}/process", headers=headers)
    assert processed.status_code == 200, processed.text
    return processed.json(), dpr_id, headers


def test_valid_controlled_dpr_extracts_complete_canonical_baseline():
    processed, dpr_id, headers = _process("CONTROLLED-VALID", VALID_PDF)
    assert processed["status"] == "SUCCESS"
    assert processed["is_valid"] is True
    baseline = client.get(f"/api/v1/dprs/{dpr_id}/baseline", headers=headers)
    assert baseline.status_code == 200
    data = baseline.json()
    assert data["project_name"] == "Chennai Metro Rail Project – Phase II"
    assert data["extracted_project_id"] == "CMRL-P2-C4"
    assert data["authority"] == "Chennai Metro Rail Limited (CMRL)"
    assert data["contractor_name"] == "ABC Metro Infrastructure Pvt. Ltd. (Fictional for software demonstration)"
    assert data["location_name"] == "Chennai, Tamil Nadu, India"
    assert data["start_date"] == "2026-09-01"
    assert data["end_date"] == "2030-01-31"
    assert data["duration_months"] == 41.0
    assert data["sanctioned_budget_cr"] == 1250.0
    assert data["boq_total_cr"] == 1059.32
    assert len(data["milestones"]) == 15
    assert [item["physical_weightage_pct"] for item in data["milestones"]] == [4, 3, 3, 6, 16, 8, 10, 8, 12, 10, 5, 5, 4, 3, 3]
    assert sum(item["physical_weightage_pct"] for item in data["milestones"]) == 100
    assert all(item["start_date"] and item["end_date"] and item["target_date"] for item in data["milestones"])
    assert {check["status"] for check in data["deterministic_checks"]["checks"]} == {"PASS"}


def test_invalid_controlled_dpr_is_review_required_without_baseline():
    processed, dpr_id, headers = _process("CONTROLLED-INVALID", INVALID_PDF)
    assert processed["status"] == "REVIEW_REQUIRED"
    assert processed["is_valid"] is True
    assert processed["requires_review"] is True
    assert processed["baseline_id"] is None
    assert client.get(f"/api/v1/dprs/{dpr_id}/baseline", headers=headers).status_code == 404
    provisional = processed["provisional_intelligence"]
    assert provisional["project_name"] == "Pune Urban Elevated Road Development Project"
    assert provisional["project_id"] == "PUER-2026-07"
    assert provisional["authority"] == "Pune Urban Infrastructure Development Authority"
    assert provisional["contractor_name"] == "XYZ Infrastructure Works Pvt. Ltd."
    assert provisional["location_name"] == "Pune"
    assert provisional["start_date"] == "2026-08-01"
    assert provisional["end_date"] == "2029-01-31"
    assert provisional["duration_months"] == 30
    assert provisional["sanctioned_budget_cr"] == 428.6
    assert len(provisional["milestones"]) == 11
    assert sum(item["physical_weightage_pct"] for item in provisional["milestones"]) == 110
    checks = {item["check_name"]: item for item in provisional["deterministic_checks"]["checks"]}
    for name in (
        "Project Cost Statement Consistency",
        "Project Identity and Location Consistency",
        "Milestone Physical Weightage Sum",
        "Milestone Date Order",
        "BOQ Aggregate Cost Verification",
        "BOQ Line-Item Arithmetic Verification",
        "Duplicate BOQ Line Detection",
    ):
        assert checks[name]["status"] == "FAIL"
    assert checks["Milestone Date Completeness"]["status"] == "WARNING"
    assert db_baseline_count(dpr_id) == 0


def db_baseline_count(dpr_id: str) -> int:
    db = SessionLocal()
    try:
        return db.query(models.ProjectBaseline).filter(models.ProjectBaseline.dpr_document_id == dpr_id).count()
    finally:
        db.close()
