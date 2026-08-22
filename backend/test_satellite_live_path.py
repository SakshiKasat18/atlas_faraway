"""
Focused tests for the canonical satellite evidence path.

These pin the wiring between the canonical SQL project and the satellite
engine. They mock only the external provider boundary — `satellite.analyze_project`
— and assert on what the router hands it and what it does with the result.

The provider call itself cannot be asserted here without hitting the network;
that is covered by a real live run recorded separately, and by the opt-in
`test_13_live_provider_reachable` below (set ATLAS_LIVE_SATELLITE=1).

Context: a mocked observation from a workflow test (24%, "Test STAC", no scene
ids, no acquisition dates) once reached the running dashboard, because the test
suite wrote into the shared development database. See conftest.py.
"""

from __future__ import annotations

import datetime
import os
import uuid

import pytest
from fastapi.testclient import TestClient

import models
import assurance_router
import satellite
from api_router import seed_demo_users
from database import Base, SessionLocal, engine
from main import app
from storage_service import LocalStorageProvider

client = TestClient(app)

PROJECT_ID = "SAT-PATH-TEST"
# Jewar / Noida International Airport — a real construction site, used so the
# geometry under test is a real-world AOI rather than an invented rectangle.
BBOX = [77.55, 28.15, 77.65, 28.25]
BASELINE_START = datetime.date(2022, 1, 1)


@pytest.fixture(autouse=True)
def clean_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    # Demo personas are seeded once at import; re-seed after the wipe.
    db = SessionLocal()
    try:
        seed_demo_users(db)
    finally:
        db.close()
    yield


def _headers(role: str) -> dict:
    token = client.post("/api/v1/auth/demo-login", json={"role": role}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _seed_cycle(bbox=BBOX, planned_start=BASELINE_START, status="OPEN") -> tuple[str, str]:
    """Create project → approved baseline → cycle directly, and return (project_id, cycle_id)."""
    db = SessionLocal()
    try:
        project = models.Project(
            id=PROJECT_ID,
            name="Noida International Airport (Jewar)",
            client_authority="Noida International Airport Limited",
            project_type="building",
            latitude=28.20,
            longitude=77.60,
            bbox=bbox,
            planned_start_date=planned_start,
            planned_end_date=datetime.date(2026, 12, 31),
        )
        db.add(project)
        dpr = models.DPRDocument(
            project_id=PROJECT_ID, file_name="dpr.pdf", file_path="/tmp/dpr.pdf",
            file_size_bytes=1024, sha256_hash="0" * 64, page_count=10,
        )
        db.add(dpr)
        db.flush()
        baseline = models.ProjectBaseline(
            project_id=PROJECT_ID, dpr_document_id=dpr.id, version_number=1, is_approved=True,
        )
        db.add(baseline)
        db.flush()
        cycle = models.AssuranceCycle(
            project_id=PROJECT_ID, baseline_id=baseline.id, sequence_number=1,
            period_start=datetime.date(2026, 8, 16), period_end=datetime.date(2026, 8, 22),
            baseline_progress_pct=65.0, status=status,
        )
        db.add(cycle)
        db.commit()
        return PROJECT_ID, cycle.id
    finally:
        db.close()


def _fake_payload(project_id: str, pct: float = 41.5, scene: str = "S2C_43RGM_20260712_0_L2A") -> dict:
    return {
        "id": project_id,
        "satellite_actual_pct": pct,
        "evidence": "Sentinel-2 multi-index classification.",
        "confidence": 0.64,
        "data_source": "Sentinel-2 L2A via element84 earth-search STAC",
        "method": "Multi-index land-cover classification",
        "baseline_date": "2021-12-25",
        "current_date": "2026-07-12",
        "baseline_acquired_at": "2021-12-25T05:18:39+00:00",
        "current_acquired_at": "2026-07-12T05:21:17+00:00",
        "baseline_scene_id": "S2A_43RGM_20211225_1_L2A",
        "current_scene_id": scene,
        "bbox": BBOX,
        "scanned_at": "2026-08-22T16:38:49+00:00",
        "stac_url": satellite.STAC_URL,
        "collection": satellite.COLLECTION,
        "status": "AWAITING_DPR",
    }


def _capture_analyze(monkeypatch, payload_factory=None):
    """Replace the provider boundary and record how the router called it."""
    calls: list[dict] = []

    def _spy(project_id, current_date=None, run_ml=False, project_config=None, persist_cache=True):
        calls.append({
            "project_id": project_id,
            "project_config": project_config,
            "persist_cache": persist_cache,
            "run_ml": run_ml,
        })
        factory = payload_factory or _fake_payload
        return factory(project_id)

    monkeypatch.setattr(satellite, "analyze_project", _spy)
    return calls


def _post_satellite(cycle_id: str, refresh: bool = False):
    suffix = "?refresh=true" if refresh else ""
    return client.post(
        f"/api/v1/assurance-cycles/{cycle_id}/evidence/satellite{suffix}",
        json={}, headers=_headers("INSPECTOR"),
    )


# ── 1. SQL project geometry/date reaches the satellite engine ────────────────

def test_01_sql_project_geometry_and_dates_reach_the_engine(monkeypatch):
    _, cycle_id = _seed_cycle()
    calls = _capture_analyze(monkeypatch)

    response = _post_satellite(cycle_id, refresh=True)
    assert response.status_code == 200, response.text
    assert len(calls) == 1, "the engine must be called exactly once"

    config = calls[0]["project_config"]
    assert config is not None, "the router must pass the canonical SQL configuration explicitly"
    assert config["bbox"] == BBOX, "project bbox did not reach the engine"
    assert config["baseline_date"] == BASELINE_START.isoformat(), "planned_start_date did not reach the engine"
    assert config["id"] == PROJECT_ID
    assert calls[0]["project_id"] == PROJECT_ID


def test_02_missing_geometry_is_refused_not_defaulted(monkeypatch):
    """No AOI means no observation — never a substituted or invented one."""
    _, cycle_id = _seed_cycle(bbox=None)
    calls = _capture_analyze(monkeypatch)

    response = _post_satellite(cycle_id, refresh=True)
    assert response.status_code == 409
    assert "bbox" in response.json()["detail"].lower()
    assert calls == [], "the engine must not be called without geometry"


def test_03_missing_planned_start_date_is_refused(monkeypatch):
    _, cycle_id = _seed_cycle(planned_start=None)
    calls = _capture_analyze(monkeypatch)

    response = _post_satellite(cycle_id, refresh=True)
    assert response.status_code == 409
    assert "planned_start_date" in response.json()["detail"]
    assert calls == []


# ── 2 & 3. Refresh semantics ─────────────────────────────────────────────────

def test_04_refresh_false_reuses_the_existing_observation(monkeypatch):
    _, cycle_id = _seed_cycle()
    calls = _capture_analyze(monkeypatch)

    first = _post_satellite(cycle_id, refresh=True)
    assert first.status_code == 200
    assert len(calls) == 1

    second = _post_satellite(cycle_id, refresh=False)
    assert second.status_code == 200
    assert len(calls) == 1, "refresh=false must not call the provider again"
    assert second.json()["id"] == first.json()["id"], "reuse must return the same artifact, not a copy"

    db = SessionLocal()
    try:
        count = db.query(models.EvidenceArtifact).filter(
            models.EvidenceArtifact.evidence_type == "SATELLITE_OBSERVATION").count()
        assert count == 1, "reading an observation must not persist a second row"
    finally:
        db.close()


def test_05_refresh_true_bypasses_reuse_and_recomputes(monkeypatch):
    _, cycle_id = _seed_cycle()
    scenes = iter(["S2A_FIRST_SCENE", "S2B_SECOND_SCENE"])
    calls = _capture_analyze(
        monkeypatch,
        payload_factory=lambda pid: _fake_payload(pid, pct=41.5, scene=next(scenes)),
    )

    first = _post_satellite(cycle_id, refresh=True)
    second = _post_satellite(cycle_id, refresh=True)
    assert first.status_code == second.status_code == 200
    assert len(calls) == 2, "refresh=true must reach the provider every time"
    assert second.json()["id"] != first.json()["id"], "a refresh must produce a new observation"
    assert first.json()["provenance"]["current_scene_id"] == "S2A_FIRST_SCENE"
    assert second.json()["provenance"]["current_scene_id"] == "S2B_SECOND_SCENE", \
        "the refreshed observation must carry the newly retrieved scene, not the old one"
    assert second.json()["provenance"]["observation_mode"] == "LIVE_REFRESH"


# ── 4. Closed-cycle protection ───────────────────────────────────────────────

def test_06_closed_cycle_rejects_satellite_evidence(monkeypatch):
    _, cycle_id = _seed_cycle(status="CLOSED")
    calls = _capture_analyze(monkeypatch)

    response = _post_satellite(cycle_id, refresh=True)
    assert response.status_code == 409
    assert "closed cycle" in response.json()["detail"].lower()
    assert calls == [], "a closed cycle must not trigger a provider call"


# ── 5 & 6. Persistence and journey ───────────────────────────────────────────

def test_07_result_becomes_evidence_artifact_with_real_provenance(monkeypatch):
    _, cycle_id = _seed_cycle()
    _capture_analyze(monkeypatch)

    response = _post_satellite(cycle_id, refresh=True)
    assert response.status_code == 200
    body = response.json()

    assert body["evidence_type"] == "SATELLITE_OBSERVATION"
    assert body["source"] == "SATELLITE"
    assert body["observed_progress_pct"] == 41.5
    assert body["analysis_status"] == "COMPLETED"

    provenance = body["provenance"]
    for field in ("baseline_scene_id", "current_scene_id", "baseline_observation_date",
                  "current_observation_date", "data_source", "bbox", "scanned_at"):
        assert provenance.get(field), f"provenance is missing {field}"
    assert provenance["bbox"] == BBOX
    assert provenance["current_scene_id"] == "S2C_43RGM_20260712_0_L2A"
    assert provenance["current_acquired_at"] == "2026-07-12T05:21:17+00:00"
    assert provenance["stac_url"] == satellite.STAC_URL
    assert provenance["collection"] == satellite.COLLECTION
    assert provenance["provider_collection_status"] == "COLLECTED"

    # captured_at is when the imagery was acquired, not when Atlas ran.
    assert body["captured_at"] is not None, "scene acquisition date was not recorded"
    assert body["captured_at"].startswith("2026-07-12T05:21:17")

    db = SessionLocal()
    try:
        stored = db.query(models.EvidenceArtifact).filter(
            models.EvidenceArtifact.evidence_type == "SATELLITE_OBSERVATION").one()
        assert stored.cycle_id == cycle_id
        assert stored.project_id == PROJECT_ID
        assert stored.provenance["current_scene_id"] == "S2C_43RGM_20260712_0_L2A"
    finally:
        db.close()


def test_08_new_observation_creates_exactly_one_change_event(monkeypatch):
    _, cycle_id = _seed_cycle()
    _capture_analyze(monkeypatch)

    created = _post_satellite(cycle_id, refresh=True)
    assert created.status_code == 200
    _post_satellite(cycle_id, refresh=False)  # a read must not add an event

    db = SessionLocal()
    try:
        events = db.query(models.ChangeEvent).filter(
            models.ChangeEvent.project_id == PROJECT_ID,
            models.ChangeEvent.event_type == "SATELLITE_OBSERVATION_ADDED",
        ).all()
        assert len(events) == 1, f"expected one journey event, got {len(events)}"
        event = events[0]
        assert event.entity_type == "EVIDENCE_ARTIFACT"
        assert event.entity_id == created.json()["id"]
        assert event.reference_id == cycle_id
        assert event.new_state["observed_progress_pct"] == 41.5
    finally:
        db.close()


# ── 7. No legacy registry dependency ─────────────────────────────────────────

def test_09_no_legacy_project_registry_entry_is_required(monkeypatch):
    """
    The canonical SQL project is the only identity. The JSON projects registry
    that the standalone satellite CLI uses must not be consulted.
    """
    _, cycle_id = _seed_cycle()
    assert PROJECT_ID not in dict(satellite.PROJECTS), "precondition: project is absent from the legacy registry"
    calls = _capture_analyze(monkeypatch)

    response = _post_satellite(cycle_id, refresh=True)
    assert response.status_code == 200
    assert calls[0]["project_config"] is not None
    assert calls[0]["persist_cache"] is False, "the canonical path must not write the legacy JSON cache"
    assert PROJECT_ID not in dict(satellite.PROJECTS), "the canonical path must not create a registry entry"


def test_10_provider_failure_is_reported_not_fabricated(monkeypatch):
    """A provider error must surface as an error, never as a substituted value."""
    _, cycle_id = _seed_cycle()

    def _failing(project_id, current_date=None, run_ml=False, project_config=None, persist_cache=True):
        return {"id": project_id, "error": "No cloud-free current scene found"}

    monkeypatch.setattr(satellite, "analyze_project", _failing)
    response = _post_satellite(cycle_id, refresh=True)
    assert response.status_code == 502
    assert "cloud-free" in response.json()["detail"]

    db = SessionLocal()
    try:
        assert db.query(models.EvidenceArtifact).count() == 0, "a failed observation must not be persisted"
    finally:
        db.close()


def test_11_generated_image_is_snapshotted_under_the_artifact(monkeypatch, tmp_path):
    _, cycle_id = _seed_cycle()
    monkeypatch.setattr(assurance_router, "storage", LocalStorageProvider(tmp_path))
    staged = []

    def fake_analyze(project_id, current_date=None, run_ml=False, project_config=None, persist_cache=True):
        namespace = project_config["asset_namespace"]
        source = satellite.CACHE_DIR / f"{namespace}_rgb_baseline.png"
        source.write_bytes(b"provider-derived-image")
        staged.append(source)
        result = _fake_payload(project_id)
        result["asset_namespace"] = namespace
        result["images"] = {"rgb_baseline": f"/sat/{source.name}"}
        return result

    try:
        monkeypatch.setattr(satellite, "analyze_project", fake_analyze)
        response = _post_satellite(cycle_id, refresh=True)
        assert response.status_code == 200, response.text
        body = response.json()
        image_url = body["metadata"]["images"]["rgb_baseline"]
        assert body["id"] in image_url
        storage_key = image_url.removeprefix("/static/dpr_uploads/")
        assert (tmp_path / storage_key).read_bytes() == b"provider-derived-image"
    finally:
        for source in staged:
            source.unlink(missing_ok=True)


def test_12_non_production_provider_result_is_rejected(monkeypatch):
    _, cycle_id = _seed_cycle()

    def payload(project_id):
        result = _fake_payload(project_id)
        result["data_source"] = "Test STAC"
        return result

    _capture_analyze(monkeypatch, payload_factory=payload)
    response = _post_satellite(cycle_id, refresh=True)
    assert response.status_code == 502
    assert "production data source" in response.json()["detail"]
    db = SessionLocal()
    try:
        assert db.query(models.EvidenceArtifact).count() == 0
    finally:
        db.close()


# ── Opt-in: real provider reachability (no raster reads) ─────────────────────

@pytest.mark.skipif(
    not os.environ.get("ATLAS_LIVE_SATELLITE"),
    reason="set ATLAS_LIVE_SATELLITE=1 to hit the real STAC provider",
)
def test_13_live_provider_reachable():
    """Hits the configured STAC endpoint for real. Search only — no band reads."""
    from pystac_client import Client

    stac = Client.open(satellite.STAC_URL)
    today = datetime.date.today()
    search = stac.search(
        collections=[satellite.COLLECTION],
        bbox=BBOX,
        datetime=f"{today - datetime.timedelta(days=180)}/{today}",
        query={"eo:cloud_cover": {"lt": 15}},
        max_items=5,
    )
    items = list(search.items())
    assert items, f"no scenes returned from {satellite.STAC_URL} for {BBOX}"
    assert all(item.id for item in items)
    assert all(item.datetime for item in items)
