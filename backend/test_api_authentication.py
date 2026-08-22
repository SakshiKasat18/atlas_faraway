"""
Every canonical endpoint that returns project data must require a session.

Five did not. `GET /api/v1/projects`, `/projects/{id}`, `/projects/{id}/dprs`,
`/dprs/{id}/baseline` and `/dprs/{id}/compliance-findings` were declared with
only a database dependency, so an unauthenticated caller could read the project
register, the extracted baseline — budget, milestones, BOQ — and every
compliance finding. The frontend was calling them without a token, which is how
it went unnoticed.

This test walks the canonical router itself, so an endpoint added later without
an authentication dependency fails here rather than in production.
"""

from __future__ import annotations

import datetime

import pytest
from fastapi.testclient import TestClient

import api_router
import models
from api_router import seed_demo_users
from database import Base, SessionLocal, engine
from main import app

client = TestClient(app)

PROJECT_ID = "AUTHZ-TEST"

# Endpoints that are legitimately reachable without a session: authentication
# itself, and service metadata. Everything else must be protected.
PUBLIC_PATHS = {
    "/auth/login",
    "/auth/register",
    "/auth/demo-login",
    "/auth/bootstrap-authority",
}


@pytest.fixture(autouse=True)
def clean_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_demo_users(db)
        db.add(models.Project(
            id=PROJECT_ID, name="Authorization Test", client_authority="Test",
            project_type="road", planned_start_date=datetime.date(2021, 1, 1),
        ))
        db.commit()
    finally:
        db.close()
    yield


def _token(role: str) -> str:
    return client.post("/api/v1/auth/demo-login", json={"role": role}).json()["access_token"]


@pytest.mark.parametrize("path", [
    "/api/v1/projects",
    f"/api/v1/projects/{PROJECT_ID}",
    f"/api/v1/projects/{PROJECT_ID}/dprs",
    f"/api/v1/projects/{PROJECT_ID}/journey",
    f"/api/v1/projects/{PROJECT_ID}/evidence-summary",
    f"/api/v1/projects/{PROJECT_ID}/assurance-cycles",
    "/api/v1/audit-logs",
])
def test_project_data_is_not_readable_without_a_session(path):
    response = client.get(path)
    assert response.status_code == 401, (
        f"{path} returned {response.status_code} to an anonymous caller"
    )


@pytest.mark.parametrize("path", [
    "/api/v1/projects",
    f"/api/v1/projects/{PROJECT_ID}",
    f"/api/v1/projects/{PROJECT_ID}/dprs",
])
def test_the_same_endpoints_still_work_for_a_signed_in_user(path):
    response = client.get(path, headers={"Authorization": f"Bearer {_token('AUTHORITY')}"})
    assert response.status_code == 200, response.text


def test_the_unprefixed_root_mount_is_equally_protected():
    """
    The canonical router is mounted twice — at /api/v1 and at the root. A fix
    applied only to the prefixed path would leave the same data readable at /.
    """
    assert client.get("/projects").status_code == 401
    assert client.get("/projects", headers={"Authorization": f"Bearer {_token('AUTHORITY')}"}).status_code == 200


def test_every_canonical_get_declares_an_authentication_dependency():
    """
    Structural check: walk the router and assert each read endpoint depends on
    the current user. Catches a new endpoint that forgets the dependency even
    if nobody writes a request test for it.
    """
    offenders: list[str] = []
    for route in api_router.router.routes:
        path = getattr(route, "path", "")
        methods = getattr(route, "methods", set()) or set()
        if path in PUBLIC_PATHS or "GET" not in methods:
            continue
        dependency_names = {
            getattr(dependency.call, "__name__", "")
            for dependency in getattr(route, "dependant", None).dependencies
        } if getattr(route, "dependant", None) else set()
        # require_role(...) returns a closure, so accept either gate.
        if not ({"get_current_user"} & dependency_names or
                any(name.startswith("_role") or "role" in name for name in dependency_names)):
            offenders.append(f"{sorted(methods)} {path}")
    assert not offenders, "canonical GET endpoints without an auth dependency:\n  " + "\n  ".join(offenders)
