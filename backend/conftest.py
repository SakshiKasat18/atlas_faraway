"""
Pytest bootstrap for the Atlas backend.

Isolates the test database from the development one.

Several suites call `Base.metadata.drop_all()` in an autouse fixture. Without
this file they resolve `DATABASE_URL` to its default — `atlas_assurance.db`,
the database the dev server and the demo run against — so running the tests
wipes local state and, worse, leaves test-created rows behind that then render
in the UI as if they were real evidence. A mocked satellite observation
("Test STAC", 24%, no scene id, no acquisition date) reached the dashboard
exactly this way.

Set DATABASE_URL explicitly to override (a suite that needs its own file may
still do so before importing `database`).
"""

import os
from pathlib import Path

_BACKEND_DIR = Path(__file__).parent
_TEST_DB = _BACKEND_DIR / "atlas_test.db"

os.environ.setdefault("DATABASE_URL", f"sqlite:///{_TEST_DB}")
os.environ.setdefault("AUTHORITY_BOOTSTRAP_KEY", "atlas-authority-bootstrap-secret-2026")
os.environ.setdefault("JWT_SECRET", "atlas-test-secret-do-not-use-in-production")
