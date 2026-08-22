"""
Resolution of the satellite baseline date.

The reported failure: with the bbox blocker fixed, satellite import began
failing with "Satellite baseline date cannot be in the future" even though the
project registry carried a perfectly good 2021-06-01.

Cause: when a project had no planned_start_date, the resolver took the approved
baseline's start_date — which is whatever the DPR *extractor* found in the
document, unverified, and frequently a future commencement or commissioning
date — in preference to the curated registry value. Worse, it committed that
date to the project row *before* the future-date guard ran, so the row was
poisoned: every later attempt read the bad value straight back out, and the
startup backfill could not heal it because that only fills empty fields.

The guard itself was correct and is unchanged. What changed is that candidates
are validated before being accepted, and curated configuration outranks
extracted text.
"""

from __future__ import annotations

import datetime

import pytest

import assurance_router
import models
from assurance_router import (
    SENTINEL2_ARCHIVE_START,
    _canonical_satellite_config,
    _resolve_satellite_baseline_date,
)
from api_router import seed_demo_users
from database import Base, SessionLocal, engine

BBOX = [80.08, 13.03, 80.13, 13.07]
FUTURE = datetime.date.today() + datetime.timedelta(days=200)
REGISTRY_PROJECT = "CMRL-P2-C4"          # present in storage/projects_registry.json
REGISTRY_BASELINE = datetime.date(2021, 6, 1)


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


@pytest.fixture
def db():
    """One open session per test: the resolver lazy-loads project.baselines."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def _project(db, project_id: str, planned_start, baseline_start, bbox=BBOX) -> models.Project:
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


def test_01_a_future_dpr_extracted_date_is_not_used(db):
    """The exact reported failure."""
    project = _project(db, REGISTRY_PROJECT, None, FUTURE)
    resolved, source, rejected = _resolve_satellite_baseline_date(project)
    assert resolved == REGISTRY_BASELINE, f"expected the curated registry date, got {resolved}"
    assert source == "projects_registry.baseline_date"
    assert resolved <= datetime.date.today()


def test_02_curated_registry_outranks_the_extracted_baseline(db):
    """
    A baseline start_date is regex output over a PDF. When both are available
    and plausible, the curated satellite configuration wins.
    """
    project = _project(db, REGISTRY_PROJECT, None, datetime.date(2019, 4, 1))
    resolved, source, _ = _resolve_satellite_baseline_date(project)
    assert resolved == REGISTRY_BASELINE
    assert source == "projects_registry.baseline_date"


def test_03_an_already_poisoned_row_no_longer_dead_ends(db):
    """
    Rows written by the old code hold a future planned_start_date. That value
    is skipped in favour of a valid candidate, and the rejection is reported
    rather than hidden.
    """
    project = _project(db, REGISTRY_PROJECT, FUTURE, None)
    resolved, source, rejected = _resolve_satellite_baseline_date(project)
    assert resolved == REGISTRY_BASELINE
    assert source == "projects_registry.baseline_date"
    assert any("is in the future" in item for item in rejected)


def test_04_a_valid_configured_date_is_used_unchanged(db):
    project = _project(db, REGISTRY_PROJECT, datetime.date(2022, 3, 15), FUTURE)
    resolved, source, _ = _resolve_satellite_baseline_date(project)
    assert resolved == datetime.date(2022, 3, 15)
    assert source == "project.planned_start_date"


def test_05_dates_before_the_sentinel2_archive_are_rejected(db):
    """No imagery exists before the archive; it fails the same way a future date does."""
    project = _project(db, "PRE-ARCHIVE", datetime.date(2010, 1, 1), None)
    resolved, _, rejected = _resolve_satellite_baseline_date(project)
    assert resolved is None
    assert any("predates the Sentinel-2 archive" in item for item in rejected)


def test_06_import_still_refuses_when_no_candidate_is_usable(db):
    """The guard is not weakened: with nothing valid available, the import fails."""
    project = _project(db, "NO-REGISTRY-ENTRY", None, FUTURE)
    with pytest.raises(Exception) as excinfo:
        _canonical_satellite_config(project, None)
    detail = getattr(excinfo.value, "detail", str(excinfo.value))
    assert "No usable satellite baseline date" in detail
    assert "is in the future" in detail, "the error must name what it rejected"


def test_07_an_invalid_candidate_is_never_persisted(db):
    """
    The original defect: the future date was committed to the project row
    before validation, poisoning it permanently.
    """
    project = _project(db, "NO-REGISTRY-ENTRY", None, FUTURE)
    with pytest.raises(Exception):
        _canonical_satellite_config(db.query(models.Project).get("NO-REGISTRY-ENTRY"), db)
    stored = db.query(models.Project).get("NO-REGISTRY-ENTRY")
    assert stored.planned_start_date is None, (
        f"a rejected candidate was written to the project row: {stored.planned_start_date}"
    )


def test_08_a_validated_date_is_backfilled_onto_an_empty_field(db):
    _project(db, REGISTRY_PROJECT, None, None)
    project = db.query(models.Project).get(REGISTRY_PROJECT)
    config = _canonical_satellite_config(project, db)
    assert config["baseline_date"] == REGISTRY_BASELINE.isoformat()
    assert db.query(models.Project).get(REGISTRY_PROJECT).planned_start_date == REGISTRY_BASELINE


def test_09_the_resolved_source_is_reported_for_provenance(db):
    """A reviewer must be able to see which date the observation was based on."""
    project = _project(db, REGISTRY_PROJECT, FUTURE, None)
    config = _canonical_satellite_config(project, None)
    assert config["baseline_date_source"] == "projects_registry.baseline_date"
    assert config["baseline_date_rejected"], "the rejected candidate must be recorded, not silently dropped"


def test_10_archive_boundary_is_inclusive(db):
    project = _project(db, "BOUNDARY", SENTINEL2_ARCHIVE_START, None)
    resolved, source, _ = _resolve_satellite_baseline_date(project)
    assert resolved == SENTINEL2_ARCHIVE_START
    assert source == "project.planned_start_date"
