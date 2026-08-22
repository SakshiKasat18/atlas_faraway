"""Focused tests for the canonical active satellite observation rule."""

from __future__ import annotations

import datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import models
from api_router import seed_demo_users
from database import Base, SessionLocal, engine
from main import app
from satellite_evidence import active_satellite_observation


client = TestClient(app)
PROJECT_ID = "ACTIVE-SAT-TEST"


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


def _headers(role: str) -> dict[str, str]:
    token = client.post("/api/v1/auth/demo-login", json={"role": role}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _artifact(artifact_id: str, created_at: datetime.datetime, evidence_type: str = "SATELLITE_OBSERVATION"):
    return SimpleNamespace(id=artifact_id, created_at=created_at, evidence_type=evidence_type)


def _seed_cycle(*, include_field: bool, satellites: list[tuple[str, float, datetime.datetime]]) -> str:
    db = SessionLocal()
    try:
        authority = db.query(models.User).filter(models.User.role == models.UserRole.AUTHORITY).first()
        project = models.Project(id=PROJECT_ID, name="Active Satellite Test", client_authority="Authority", project_type="road")
        dpr = models.DPRDocument(project=project, file_name="dpr.pdf", file_path="/tmp/dpr.pdf", file_size_bytes=1, sha256_hash="a" * 64)
        baseline = models.ProjectBaseline(project=project, dpr_document=dpr, version_number=1, is_approved=True)
        cycle = models.AssuranceCycle(project=project, baseline=baseline, sequence_number=1, period_start=datetime.date(2026, 8, 1), period_end=datetime.date(2026, 8, 7), baseline_progress_pct=70)
        claim = models.ProgressClaim(project=project, cycle=cycle, claimed_progress_pct=80, submitted_by_user_id=authority.id)
        db.add_all([project, dpr, baseline, cycle, claim])
        db.flush()
        if include_field:
            db.add(models.EvidenceArtifact(
                id="field-current", project=project, cycle=cycle, claim=claim,
                evidence_type="FIELD_PROGRESS", observed_progress_pct=80,
                created_at=datetime.datetime(2026, 8, 7, 9), analysis_status="COMPLETED",
            ))
        for index, (artifact_id, observed, created_at) in enumerate(satellites):
            db.add(models.EvidenceArtifact(
                id=artifact_id, project=project, cycle=cycle, claim=claim,
                evidence_type="SATELLITE_OBSERVATION", observed_progress_pct=observed,
                created_at=created_at, source="SATELLITE", actor_type="SYSTEM",
                metadata_json={"id": artifact_id, "satellite_actual_pct": observed, "status": "NORMAL", "observation_mode": "LIVE" if index == 0 else "LIVE_REFRESH"},
                provenance={"current_scene_id": f"scene-{artifact_id}"},
                analysis_status="COMPLETED",
            ))
        db.commit()
        return cycle.id
    finally:
        db.close()


def test_one_and_three_observations_select_latest_by_created_at():
    first = _artifact("sat-1", datetime.datetime(2026, 1, 1))
    second = _artifact("sat-2", datetime.datetime(2026, 1, 2))
    third = _artifact("sat-3", datetime.datetime(2026, 1, 3))
    assert active_satellite_observation([first]) is first
    assert active_satellite_observation([third, first, second]) is third


def test_same_created_at_uses_highest_id_and_preserves_history():
    timestamp = datetime.datetime(2026, 1, 1)
    history = [_artifact("00000000-0000-0000-0000-000000000001", timestamp), _artifact("ffffffff-ffff-ffff-ffff-ffffffffffff", timestamp)]
    selected = active_satellite_observation(history)
    assert selected.id == "ffffffff-ffff-ffff-ffff-ffffffffffff"
    assert [item.id for item in history] == ["00000000-0000-0000-0000-000000000001", "ffffffff-ffff-ffff-ffff-ffffffffffff"]


def test_all_canonical_consumers_use_latest_without_refresh_weighting():
    cycle_id = _seed_cycle(include_field=True, satellites=[
        ("sat-old", 20, datetime.datetime(2026, 8, 5, 10)),
        ("sat-active", 80, datetime.datetime(2026, 8, 6, 10)),
    ])

    verified = client.post(f"/api/v1/assurance-cycles/{cycle_id}/verify", headers=_headers("INSPECTOR"))
    assert verified.status_code == 200, verified.text
    result = verified.json()
    assert result["verification"]["observed_progress_pct"] == 80
    assert result["verification"]["status"] == "ALIGNED"
    assert result["verification"]["evidence_ids"] == ["field-current", "sat-active"]
    assert result["corroboration"]["source_evidence_ids"] == ["field-current", "sat-active"]
    assert result["corroboration"]["status"] == "CLEAR"

    summary = client.get(f"/api/v1/projects/{PROJECT_ID}/evidence-summary", headers=_headers("AUTHORITY"))
    assert summary.status_code == 200
    assert summary.json()["modules"]["satellite"]["data"]["id"] == "sat-active"

    closed = client.post(f"/api/v1/assurance-cycles/{cycle_id}/close", json={"reason": "Close deterministic selection test."}, headers=_headers("AUTHORITY"))
    assert closed.status_code == 200, closed.text
    generated = client.post(f"/api/v1/assurance-cycles/{cycle_id}/report", headers=_headers("AUTHORITY"))
    assert generated.status_code == 200, generated.text
    report = client.get(f"/api/v1/assurance-cycles/{cycle_id}/report?format=json", headers=_headers("AUTHORITY")).json()
    assert report["section_4_satellite_intelligence"]["progress_indicators"]["satellite_actual_pct"] == 80
    chain_ids = [item["id"] for item in report["canonical_workflow"]["evidence"]]
    assert "sat-old" in chain_ids
    assert "sat-active" in chain_ids

    db = SessionLocal()
    try:
        history = db.query(models.EvidenceArtifact).filter(
            models.EvidenceArtifact.cycle_id == cycle_id,
            models.EvidenceArtifact.evidence_type == "SATELLITE_OBSERVATION",
        ).all()
        assert {item.id for item in history} == {"sat-old", "sat-active"}
    finally:
        db.close()


def test_no_satellite_preserves_insufficient_and_not_run_semantics():
    cycle_id = _seed_cycle(include_field=False, satellites=[])
    verified = client.post(f"/api/v1/assurance-cycles/{cycle_id}/verify", headers=_headers("INSPECTOR"))
    assert verified.status_code == 200
    result = verified.json()
    assert result["verification"]["status"] == "INSUFFICIENT_EVIDENCE"
    assert result["verification"]["observed_progress_pct"] is None
    assert result["corroboration"]["status"] == "INSUFFICIENT_EVIDENCE"
    summary = client.get(f"/api/v1/projects/{PROJECT_ID}/evidence-summary", headers=_headers("AUTHORITY"))
    assert summary.json()["modules"]["satellite"]["state"] == "NOT_RUN"
