"""
Resolution of the satellite baseline date and AOI.

Two defects are pinned here.

1. Baseline date. When a project had no planned_start_date, the resolver took
   the approved baseline's start_date — whatever the DPR *extractor* found in
   the document, unverified, and frequently a future commencement date — in
   preference to the curated registry value, then committed it to the project
   row *before* the future-date guard ran. The row was poisoned: every later
   attempt read the bad value back and failed with "Satellite baseline date
   cannot be in the future", and the startup backfill could not heal it because
   that only fills empty fields.

2. Registry lookup. Canonical SQL ids carry a `PRJ-` prefix
   ("PRJ-CMRL-P2-C4") while the satellite registry keys them without it
   ("CMRL-P2-C4"), so the exact-match fallback never fired and a project with a
   NULL bbox failed with "requires a four-value project bbox" even though the
   geometry was configured.

The future-date guard itself is unchanged and must stay strict.
"""

from __future__ import annotations

import datetime

import pytest

import models
from api_router import seed_demo_users
from assurance_router import (
    SENTINEL2_ARCHIVE_START,
    _canonical_satellite_config,
    _registry_entry,
    _resolve_satellite_baseline_date,
)
from database import Base, SessionLocal, engine

BBOX = [80.08, 13.03, 80.13, 13.07]
FUTURE = datetime.date.today() + datetime.timedelta(days=200)
REGISTRY_PROJECT = "CMRL-P2-C4"           # key as it appears in projects_registry.json
PREFIXED_PROJECT = "PRJ-CMRL-P2-C4"       # id as it appears in canonical SQL
REGISTRY_BASELINE = datetime.date(2021, 6, 1)
REGISTRY_BBOX = [80.15, 13.02, 80.27, 13.08]


@pytest.fixture(autouse=True)
def clean_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    session = SessionLocal()
    try:
        seed_demo_users(session)
    finally:
        session.close()
    yield


@pytest.fixture
def db():
    """One open session per test: the resolver lazy-loads project.baselines."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def _project(db, project_id, planned_start, baseline_start, bbox=BBOX):
    db.add(models.Project(
        id=project_id, name=project_id, client_authority="Test", project_type="road",
        bbox=bbox, planned_start_date=planned_start,
    ))
    dpr = models.DPRDocument(
        project_id=project_id, file_name="d.pdf", file_path="/tmp/d.pdf",
        file_size_bytes=10, sha256_hash="a" * 64,
    )
    db.add(dpr); db.flush()
    db.add(models.ProjectBaseline(
        project_id=project_id, dpr_document_id=dpr.id, version_number=1,
        is_approved=True, start_date=baseline_start,
    ))
    db.commit()
    return db.query(models.Project).get(project_id)


# ── Baseline date ────────────────────────────────────────────────────────────

def test_01_a_future_dpr_extracted_date_is_not_used(db):
    """The reported failure: a 2027 commencement date reaching the engine."""
    project = _project(db, REGISTRY_PROJECT, None, FUTURE)
    resolved, source, _ = _resolve_satellite_baseline_date(project)
    assert resolved == REGISTRY_BASELINE
    assert source == "projects_registry.baseline_date"
    assert resolved <= datetime.date.today()


def test_02_curated_registry_outranks_the_extracted_baseline(db):
    project = _project(db, REGISTRY_PROJECT, None, datetime.date(2019, 4, 1))
    resolved, source, _ = _resolve_satellite_baseline_date(project)
    assert resolved == REGISTRY_BASELINE
    assert source == "projects_registry.baseline_date"


def test_03_an_already_poisoned_row_no_longer_dead_ends(db):
    project = _project(db, REGISTRY_PROJECT, FUTURE, None)
    resolved, source, rejected = _resolve_satellite_baseline_date(project)
    assert resolved == REGISTRY_BASELINE
    assert any("is in the future" in item for item in rejected)


def test_04_a_valid_configured_date_is_used_unchanged(db):
    project = _project(db, REGISTRY_PROJECT, datetime.date(2022, 3, 15), FUTURE)
    resolved, source, _ = _resolve_satellite_baseline_date(project)
    assert resolved == datetime.date(2022, 3, 15)
    assert source == "project.planned_start_date"


def test_05_dates_before_the_sentinel2_archive_are_rejected(db):
    project = _project(db, "PRE-ARCHIVE", datetime.date(2010, 1, 1), None)
    resolved, _, rejected = _resolve_satellite_baseline_date(project)
    assert resolved is None
    assert any("predates the Sentinel-2 archive" in item for item in rejected)


def test_06_import_still_refuses_when_no_candidate_is_usable(db):
    """The guard is not weakened: nothing valid available means no observation."""
    project = _project(db, "NO-REGISTRY-ENTRY", None, FUTURE)
    with pytest.raises(Exception) as excinfo:
        _canonical_satellite_config(project, None)
    detail = getattr(excinfo.value, "detail", str(excinfo.value))
    assert "No usable satellite baseline date" in detail
    assert "is in the future" in detail, "the error must name what it rejected"


def test_07_an_invalid_candidate_is_never_persisted(db):
    project = _project(db, "NO-REGISTRY-ENTRY", None, FUTURE)
    with pytest.raises(Exception):
        _canonical_satellite_config(db.query(models.Project).get("NO-REGISTRY-ENTRY"), db)
    assert db.query(models.Project).get("NO-REGISTRY-ENTRY").planned_start_date is None


def test_08_the_resolved_source_is_reported_for_provenance(db):
    project = _project(db, REGISTRY_PROJECT, FUTURE, None)
    config = _canonical_satellite_config(project, None)
    assert config["baseline_date_source"] == "projects_registry.baseline_date"
    assert config["baseline_date_rejected"]


def test_09_archive_boundary_is_inclusive(db):
    project = _project(db, "BOUNDARY", SENTINEL2_ARCHIVE_START, None)
    resolved, source, _ = _resolve_satellite_baseline_date(project)
    assert resolved == SENTINEL2_ARCHIVE_START


# ── Registry lookup across the id prefix ─────────────────────────────────────

def test_10_registry_lookup_tolerates_the_prj_prefix():
    """Canonical ids are prefixed; registry keys are not."""
    assert _registry_entry(PREFIXED_PROJECT).get("bbox") == REGISTRY_BBOX
    assert _registry_entry(REGISTRY_PROJECT).get("bbox") == REGISTRY_BBOX
    assert _registry_entry("COMPLETELY-UNKNOWN") == {}


def test_11_a_null_bbox_is_rescued_from_the_registry_and_persisted(db):
    """
    The reported failure: "Satellite verification requires a four-value project
    bbox" for a project whose geometry was configured all along, under an id the
    exact-match lookup could not see.
    """
    project = _project(db, PREFIXED_PROJECT, datetime.date(2022, 1, 1), None, bbox=None)
    config = _canonical_satellite_config(project, db)
    assert config["bbox"] == REGISTRY_BBOX
    assert db.query(models.Project).get(PREFIXED_PROJECT).bbox == REGISTRY_BBOX


def test_12_a_missing_bbox_with_no_registry_entry_still_refuses(db):
    project = _project(db, "NO-REGISTRY-ENTRY", datetime.date(2022, 1, 1), None, bbox=None)
    with pytest.raises(Exception) as excinfo:
        _canonical_satellite_config(project, db)
    detail = getattr(excinfo.value, "detail", str(excinfo.value))
    assert "four-value project bbox" in detail
    assert "NO-REGISTRY-ENTRY" in detail, "the error should name the project it could not resolve"
