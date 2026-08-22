"""
Project deletion must remove the project's whole canonical footprint.

Atlas persists a lot per project — cycles, claims, evidence, verification,
corroboration, findings, decisions, reports and journey events. If any of those
survive a delete, recreating a project with the same id inherits another
project's history, and the Journey — the product's central claim — starts
lying.

The audit log is deliberately excluded: it is the tamper-evident record of who
did what, including the deletion itself, and must outlive the project.
"""

from __future__ import annotations

import datetime
import io

import pytest
from fastapi.testclient import TestClient

import models
from api_router import seed_demo_users
from database import Base, SessionLocal, engine
from main import app

client = TestClient(app)

PROJECT_ID = "DELETE-LIFECYCLE"

# Everything that is scoped to a project and must not survive it.
PROJECT_SCOPED_MODELS = [
    models.DPRDocument,
    models.ProjectBaseline,
    models.Milestone,
    models.ComplianceFinding,
    models.AssuranceCycle,
    models.ProgressClaim,
    models.EvidenceArtifact,
    models.VerificationResult,
    models.CorroborationResult,
    models.AssuranceFinding,
    models.GovernanceDecision,
    models.AssuranceReport,
    models.ChangeEvent,
]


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


def _png() -> bytes:
    from PIL import Image
    buffer = io.BytesIO()
    Image.new("RGB", (64, 48), (120, 120, 120)).save(buffer, format="PNG")
    return buffer.getvalue()


def _residue(project_id: str) -> dict[str, int]:
    """Rows still referencing the project, per table."""
    db = SessionLocal()
    try:
        return {
            model.__tablename__: db.query(model).filter(model.project_id == project_id).count()
            for model in PROJECT_SCOPED_MODELS
        }
    finally:
        db.close()


def _build_full_lifecycle() -> str:
    """Drive the canonical workflow far enough to populate every table."""
    authority, contractor, inspector = _headers("AUTHORITY"), _headers("CONTRACTOR"), _headers("INSPECTOR")

    assert client.post("/api/v1/projects", json={
        "id": PROJECT_ID, "name": "Deletion Lifecycle", "client_authority": "Test Authority",
        "project_type": "road", "bbox": [80.08, 13.03, 80.13, 13.07],
        "planned_start_date": "2021-01-01",
    }, headers=authority).status_code == 200

    # A baseline and cycle are seeded directly: this test is about deletion, not
    # about re-running DPR extraction.
    db = SessionLocal()
    try:
        dpr = models.DPRDocument(
            project_id=PROJECT_ID, file_name="d.pdf", file_path="/tmp/d.pdf",
            file_size_bytes=10, sha256_hash="d" * 64,
        )
        db.add(dpr); db.flush()
        baseline = models.ProjectBaseline(
            project_id=PROJECT_ID, dpr_document_id=dpr.id, version_number=1, is_approved=True,
        )
        db.add(baseline); db.flush()
        db.add(models.Milestone(
            project_id=PROJECT_ID, baseline_id=baseline.id, sequence_order=1, name="M1",
        ))
        db.add(models.ComplianceFinding(
            project_id=PROJECT_ID, dpr_document_id=dpr.id, rule_id="R-1",
            category="Test", status="PASS",
        ))
        db.commit()
    finally:
        db.close()

    cycle = client.post(f"/api/v1/projects/{PROJECT_ID}/assurance-cycles", json={
        "period_start": "2026-08-01", "period_end": "2026-08-22", "baseline_progress_pct": 60.0,
    }, headers=authority).json()
    cycle_id = cycle["id"]

    client.post(f"/api/v1/assurance-cycles/{cycle_id}/claims",
                json={"claimed_progress_pct": 72.0}, headers=contractor)
    client.post(f"/api/v1/assurance-cycles/{cycle_id}/evidence",
                data={"evidence_type": "FIELD_PROGRESS", "observed_progress_pct": "40",
                      "description": "Site inspection"},
                files={"file": ("site.png", _png(), "image/png")}, headers=inspector)

    verify = client.post(f"/api/v1/assurance-cycles/{cycle_id}/verify", headers=inspector).json()
    finding = verify.get("finding")
    if finding:
        client.post(f"/api/v1/findings/{finding['id']}/decisions",
                    json={"decision": "CLOSE", "reason": "Closed for the deletion test."},
                    headers=authority)
    else:
        client.post(f"/api/v1/assurance-cycles/{cycle_id}/close",
                    json={"reason": "Closed for the deletion test."}, headers=authority)
    client.post(f"/api/v1/assurance-cycles/{cycle_id}/report", headers=authority)
    return cycle_id


def test_01_the_lifecycle_populates_every_project_scoped_table():
    """Precondition: without data in each table, the deletion test proves nothing."""
    _build_full_lifecycle()
    residue = _residue(PROJECT_ID)
    empty = [table for table, count in residue.items() if count == 0]
    assert not empty, f"the fixture failed to populate: {empty} — deletion coverage would be vacuous"


def test_02_deleting_a_project_leaves_no_orphaned_records():
    _build_full_lifecycle()
    response = client.delete(f"/api/v1/projects/{PROJECT_ID}", headers=_headers("AUTHORITY"))
    assert response.status_code == 200, response.text

    residue = _residue(PROJECT_ID)
    leftovers = {table: count for table, count in residue.items() if count}
    assert not leftovers, f"orphaned rows survived project deletion: {leftovers}"

    db = SessionLocal()
    try:
        assert db.query(models.Project).filter_by(id=PROJECT_ID).first() is None
    finally:
        db.close()


def test_03_deleted_project_data_is_unreachable_through_the_api():
    cycle_id = _build_full_lifecycle()
    client.delete(f"/api/v1/projects/{PROJECT_ID}", headers=_headers("AUTHORITY"))
    authority = _headers("AUTHORITY")

    assert client.get(f"/api/v1/projects/{PROJECT_ID}", headers=authority).status_code == 404
    assert client.get(f"/api/v1/projects/{PROJECT_ID}/journey", headers=authority).status_code == 404
    assert client.get(f"/api/v1/assurance-cycles/{cycle_id}", headers=authority).status_code == 404
    assert client.get(f"/api/v1/assurance-cycles/{cycle_id}/report?format=json",
                      headers=authority).status_code == 404
    assert PROJECT_ID not in [p["id"] for p in client.get("/api/v1/projects", headers=authority).json()]


def test_04_recreating_the_same_id_starts_from_a_clean_slate():
    """
    The scenario that makes orphans dangerous: the same project id comes back
    and silently adopts the previous project's assurance history.
    """
    _build_full_lifecycle()
    client.delete(f"/api/v1/projects/{PROJECT_ID}", headers=_headers("AUTHORITY"))

    authority = _headers("AUTHORITY")
    recreated = client.post("/api/v1/projects", json={
        "id": PROJECT_ID, "name": "Recreated", "client_authority": "Test Authority",
        "project_type": "road",
    }, headers=authority)
    assert recreated.status_code == 200, recreated.text

    residue = _residue(PROJECT_ID)
    inherited = {table: count for table, count in residue.items()
                 if count and table != "change_events"}
    assert not inherited, f"the recreated project inherited: {inherited}"

    journey = client.get(f"/api/v1/projects/{PROJECT_ID}/journey", headers=authority).json()
    assert [event["event_type"] for event in journey] == ["PROJECT_CREATED"], (
        f"a recreated project must start with only its own creation event, got {journey}"
    )
    assert client.get(f"/api/v1/projects/{PROJECT_ID}/assurance-cycles",
                      headers=authority).json() == []


def test_05_deletion_requires_authority():
    _build_full_lifecycle()
    for role in ("CONTRACTOR", "INSPECTOR"):
        response = client.delete(f"/api/v1/projects/{PROJECT_ID}", headers=_headers(role))
        assert response.status_code == 403, f"{role} was allowed to delete a project"
    assert client.delete(f"/api/v1/projects/{PROJECT_ID}").status_code == 401

    db = SessionLocal()
    try:
        assert db.query(models.Project).filter_by(id=PROJECT_ID).first() is not None
    finally:
        db.close()


def test_06_deleting_an_unknown_project_is_a_404():
    assert client.delete("/api/v1/projects/NO-SUCH-PROJECT",
                         headers=_headers("AUTHORITY")).status_code == 404


def test_07_the_audit_trail_survives_the_project():
    """
    Deliberate asymmetry: project memory (the Journey) goes with the project,
    but the tamper-evident audit record of who deleted it must remain.
    """
    _build_full_lifecycle()
    client.delete(f"/api/v1/projects/{PROJECT_ID}", headers=_headers("AUTHORITY"))

    db = SessionLocal()
    try:
        entries = db.query(models.AuditLog).filter(
            models.AuditLog.object_id == PROJECT_ID,
            models.AuditLog.action == "PROJECT_DELETED",
        ).all()
        assert entries, "the deletion itself was not recorded in the audit log"
    finally:
        db.close()


def test_08_deleting_one_project_does_not_touch_another():
    _build_full_lifecycle()
    authority = _headers("AUTHORITY")
    client.post("/api/v1/projects", json={
        "id": "BYSTANDER", "name": "Bystander", "client_authority": "Test Authority",
        "project_type": "road",
    }, headers=authority)

    client.delete(f"/api/v1/projects/{PROJECT_ID}", headers=authority)

    assert client.get("/api/v1/projects/BYSTANDER", headers=authority).status_code == 200
    journey = client.get("/api/v1/projects/BYSTANDER/journey", headers=authority).json()
    assert len(journey) == 1
