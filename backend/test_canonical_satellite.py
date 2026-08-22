"""Focused canonical satellite orchestration and persistence tests."""

import datetime
import inspect

import pytest
from fastapi.testclient import TestClient

import models
import satellite
from assurance_router import import_satellite_evidence
from database import Base, SessionLocal, engine
from main import app


client = TestClient(app)


@pytest.fixture(autouse=True)
def clean_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield


def _setup_cycle(bbox=None, start_date=datetime.date(2024, 1, 1)) -> tuple[dict, str]:
    authority = client.post("/api/v1/auth/bootstrap-authority", json={
        "email": "satellite-authority@example.com",
        "password": "Password123!",
        "full_name": "Satellite Authority",
        "bootstrap_key": "atlas-authority-bootstrap-secret-2026",
    }).json()
    inspector = client.post("/api/v1/auth/register", json={
        "email": "satellite-inspector@example.com",
        "password": "Password123!",
        "full_name": "Satellite Inspector",
        "role": "INSPECTOR",
    }).json()
    db = SessionLocal()
    try:
        authority_user = db.query(models.User).filter(models.User.email == "satellite-authority@example.com").one()
        project = models.Project(
            id="SAT-CANONICAL",
            name="Canonical Satellite Project",
            client_authority="Authority",
            bbox=bbox,
            latitude=19.05,
            longitude=73.05,
            planned_start_date=start_date,
        )
        dpr = models.DPRDocument(project=project, file_name="satellite.pdf", file_path="/tmp/satellite.pdf", file_size_bytes=1, sha256_hash="s" * 64)
        baseline = models.ProjectBaseline(project=project, dpr_document=dpr, version_number=1, is_approved=True, approved_by_user_id=authority_user.id)
        cycle = models.AssuranceCycle(project=project, baseline=baseline, sequence_number=1, period_start=datetime.date(2026, 1, 1), period_end=datetime.date(2026, 1, 7), baseline_progress_pct=20, created_by_user_id=authority_user.id)
        db.add_all([project, dpr, baseline, cycle])
        db.commit()
        cycle_id = cycle.id
    finally:
        db.close()
    return inspector, cycle_id


def _headers(user: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {user['access_token']}"}


def test_refresh_semantics_use_sql_project_and_persist_new_observation(monkeypatch):
    inspector, cycle_id = _setup_cycle([73.0, 19.0, 73.1, 19.1])
    calls = []

    def fake_analyze(project_id, current_date=None, run_ml=False, project_config=None, persist_cache=True):
        calls.append({"project_id": project_id, "config": project_config, "persist_cache": persist_cache})
        observed = 30 if len(calls) == 1 else 40
        return {
            "id": project_id,
            "bbox": project_config["bbox"],
            "satellite_actual_pct": observed,
            "status": "AWAITING_DPR",
            "confidence": 0.8,
            "evidence": f"Observation {observed}%",
            "data_source": "Sentinel-2 L2A via element84 earth-search STAC",
            "stac_url": satellite.STAC_URL,
            "collection": satellite.COLLECTION,
            "method": "Existing satellite engine",
            "baseline_date": project_config["baseline_date"],
            "current_date": "2026-01-07",
            "baseline_scene_id": "B1",
            "current_scene_id": f"C{len(calls)}",
            "scanned_at": f"2026-01-07T10:00:0{len(calls)}Z",
        }

    monkeypatch.setattr(satellite, "analyze_project", fake_analyze)
    first = client.post(f"/api/v1/assurance-cycles/{cycle_id}/evidence/satellite", json={}, headers=_headers(inspector))
    assert first.status_code == 200
    first_payload = first.json()
    assert calls[0]["project_id"] == "SAT-CANONICAL"
    assert calls[0]["config"]["bbox"] == [73.0, 19.0, 73.1, 19.1]
    assert calls[0]["config"]["baseline_date"] == "2024-01-01"
    assert calls[0]["persist_cache"] is False
    assert first_payload["observed_progress_pct"] == 30
    assert first_payload["provenance"]["current_scene_id"] == "C1"

    reused = client.post(f"/api/v1/assurance-cycles/{cycle_id}/evidence/satellite?refresh=false", json={}, headers=_headers(inspector))
    assert reused.status_code == 200
    assert reused.json()["id"] == first_payload["id"]
    assert len(calls) == 1

    refreshed = client.post(f"/api/v1/assurance-cycles/{cycle_id}/evidence/satellite?refresh=true", json={}, headers=_headers(inspector))
    assert refreshed.status_code == 200
    assert refreshed.json()["id"] != first_payload["id"]
    assert refreshed.json()["observed_progress_pct"] == 40
    assert refreshed.json()["metadata"]["observation_mode"] == "LIVE_REFRESH"
    assert len(calls) == 2

    db = SessionLocal()
    try:
        evidence = db.query(models.EvidenceArtifact).filter(models.EvidenceArtifact.cycle_id == cycle_id, models.EvidenceArtifact.evidence_type == "SATELLITE_OBSERVATION").all()
        events = db.query(models.ChangeEvent).filter(models.ChangeEvent.project_id == "SAT-CANONICAL", models.ChangeEvent.event_type == "SATELLITE_OBSERVATION_ADDED").all()
        assert len(evidence) == 2
        assert len(events) == 2
        assert all(item.project_id == "SAT-CANONICAL" and item.cycle_id == cycle_id for item in evidence)
        cycle = db.query(models.AssuranceCycle).filter(models.AssuranceCycle.id == cycle_id).one()
        cycle.status = "CLOSED"
        cycle.closed_at = datetime.datetime.utcnow()
        db.commit()
    finally:
        db.close()

    blocked = client.post(f"/api/v1/assurance-cycles/{cycle_id}/evidence/satellite?refresh=true", json={}, headers=_headers(inspector))
    assert blocked.status_code == 409
    assert len(calls) == 2


@pytest.mark.parametrize("bbox,start_date", [
    (None, datetime.date(2024, 1, 1)),
    ([73.0, 19.0, 72.0, 19.1], datetime.date(2024, 1, 1)),
    ([73.0, 19.0, 73.1, 19.1], None),
])
def test_missing_or_invalid_sql_geometry_date_fails_without_engine_call(monkeypatch, bbox, start_date):
    inspector, cycle_id = _setup_cycle(bbox, start_date)
    called = False

    def fail_if_called(*args, **kwargs):
        nonlocal called
        called = True
        raise AssertionError("Satellite engine should not be called")

    monkeypatch.setattr(satellite, "analyze_project", fail_if_called)
    response = client.post(f"/api/v1/assurance-cycles/{cycle_id}/evidence/satellite?refresh=true", json={}, headers=_headers(inspector))
    assert response.status_code == 409
    assert called is False


def test_canonical_route_has_no_registry_or_cache_reads():
    source = inspect.getsource(import_satellite_evidence)
    assert "projects_registry" not in source
    assert "satellite_cache" not in source
    assert "read_text" not in source


def test_cmrl_chennai_metro_satellite_bbox_resolution(monkeypatch):
    """
    Focused test verifying that CMRL-P2-C4 resolves its canonical 4-value bbox
    [80.15, 13.02, 80.27, 13.08] without error and satellite verification succeeds.
    """
    authority = client.post("/api/v1/auth/bootstrap-authority", json={
        "email": "satellite-authority@example.com",
        "password": "Password123!",
        "full_name": "Satellite Authority",
        "bootstrap_key": "atlas-authority-bootstrap-secret-2026",
    }).json()
    inspector = client.post("/api/v1/auth/register", json={
        "email": "satellite-inspector@example.com",
        "password": "Password123!",
        "full_name": "Satellite Inspector",
        "role": "INSPECTOR",
    }).json()
    db = SessionLocal()
    try:
        authority_user = db.query(models.User).filter(models.User.email == "satellite-authority@example.com").one()
        project = models.Project(
            id="CMRL-P2-C4",
            name="Chennai Metro Rail Phase II Corridor 4",
            client_authority="Chennai Metro Rail Limited (CMRL)",
            project_type="rail",
        )
        dpr = models.DPRDocument(project=project, file_name="cmrl.pdf", file_path="/tmp/cmrl.pdf", file_size_bytes=1, sha256_hash="c" * 64)
        baseline = models.ProjectBaseline(project=project, dpr_document=dpr, version_number=1, is_approved=True, approved_by_user_id=authority_user.id)
        cycle = models.AssuranceCycle(project=project, baseline=baseline, sequence_number=1, period_start=datetime.date(2026, 9, 1), period_end=datetime.date(2026, 12, 31), baseline_progress_pct=45, created_by_user_id=authority_user.id)
        db.add_all([project, dpr, baseline, cycle])
        db.commit()
        cycle_id = cycle.id
    finally:
        db.close()

    captured_config = {}
    def fake_analyze(project_id, current_date=None, run_ml=False, project_config=None, persist_cache=True):
        captured_config.update(project_config)
        return {
            "id": project_id,
            "bbox": project_config["bbox"],
            "satellite_actual_pct": 42,
            "status": "NORMAL",
            "confidence": 0.85,
            "evidence": "CMRL Corridor 4 observation.",
            "data_source": "Sentinel-2 L2A via element84 earth-search STAC",
            "stac_url": satellite.STAC_URL,
            "collection": satellite.COLLECTION,
            "method": "Existing satellite engine",
            "baseline_date": project_config["baseline_date"],
            "current_date": "2026-12-31",
            "baseline_scene_id": "B_CMRL",
            "current_scene_id": "C_CMRL",
            "scanned_at": "2026-12-31T10:00:00Z",
        }
    monkeypatch.setattr(satellite, "analyze_project", fake_analyze)
    res = client.post(f"/api/v1/assurance-cycles/{cycle_id}/evidence/satellite?refresh=true", json={}, headers=_headers(inspector))
    assert res.status_code == 200
    assert captured_config["bbox"] == [80.15, 13.02, 80.27, 13.08]
    assert captured_config["baseline_date"] == "2021-06-01"


def test_startup_sync_db_projects_with_registry():
    """
    Verifies that pre-existing database Project records with bbox=None
    are automatically updated/backfilled from storage/projects_registry.json.
    """
    from main import sync_db_projects_with_registry
    db = SessionLocal()
    try:
        proj = models.Project(
            id="CMRL-P2-C4",
            name="Chennai Metro Rail Phase II Corridor 4",
            client_authority="Chennai Metro Rail Limited (CMRL)",
            bbox=None,  # Pre-existing DB record created before registry update
        )
        db.merge(proj)
        db.commit()

        # Run startup sync
        sync_db_projects_with_registry(db)

        # Verify DB record is persisted with canonical bbox
        reloaded = db.query(models.Project).filter(models.Project.id == "CMRL-P2-C4").one()
        assert reloaded.bbox == [80.15, 13.02, 80.27, 13.08]
        assert reloaded.latitude == 13.05
        assert reloaded.longitude == 80.21
        assert reloaded.planned_start_date == datetime.date(2021, 6, 1)
    finally:
        db.close()


