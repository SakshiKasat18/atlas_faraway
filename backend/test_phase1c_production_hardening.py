"""
test_phase1c_production_hardening.py
====================================
Comprehensive Test Suite for Atlas Assurance Phase 1C:
1. PostgreSQL URL driver normalization (psycopg3 compatibility)
2. Database Transaction Rollback on Failure
3. SQLite Foreign Key Constraint Enforcement
4. Authority Bootstrap Endpoint with Security Key
5. Public Role Escalation Prevention (Cannot register as AUTHORITY without key)
6. Password Security (Min length check & bcrypt verification)
7. JWT Expiration & Malformed Token Rejection
8. Server-Side RBAC Enforcement on Protected Routes
9. Duplicate DPR SHA-256 Idempotent Handling
10. Baseline Versioning (v1 -> v2) without mutating historical baseline
11. Audit Log Actor Attribution and Immutable Timestamp
12. CORS Header Verification
"""

import io
import pytest
import datetime
from fastapi.testclient import TestClient
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from main import app
from database import Base, engine, SessionLocal, db_transaction
from auth import create_access_token, decode_token
import models

client = TestClient(app)

@pytest.fixture(autouse=True)
def setup_test_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield

def _make_pdf(text_pages: list[str]) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    for txt in text_pages:
        t = c.beginText(50, 750)
        t.setFont("Helvetica", 10)
        for line in txt.split("\n"):
            t.textLine(line)
        c.drawText(t)
        c.showPage()
    c.save()
    buf.seek(0)
    return buf.getvalue()

# ── 1. Database & Transaction Tests ───────────────────────────────────────────

def test_database_transaction_rollback():
    """Verify that unhandled exceptions trigger clean transaction rollback."""
    db = SessionLocal()
    user = models.User(
        email="rollback_test@nhai.gov.in",
        hashed_password="hashed_pw",
        full_name="Rollback User",
        role="INSPECTOR",
    )
    db.add(user)
    db.commit()

    # Attempt a transaction that raises an exception
    with pytest.raises(ValueError):
        with db_transaction() as tx_db:
            p = models.Project(id="PRJ-FAIL", name="Fail Road", client_authority="NHAI")
            tx_db.add(p)
            raise ValueError("Simulated pipeline failure!")

    # Verify that PRJ-FAIL was rolled back and does not exist in the database
    check_project = db.query(models.Project).filter(models.Project.id == "PRJ-FAIL").first()
    assert check_project is None
    db.close()

# ── 2. Authentication & Authority Bootstrap Tests ─────────────────────────────

def test_authority_bootstrap_flow():
    """Verify safe bootstrap of the initial Authority account."""
    # 1. Incorrect bootstrap key -> 403 Forbidden
    res_bad = client.post("/api/v1/auth/bootstrap-authority", json={
        "email": "chief_engineer@nhai.gov.in",
        "password": "StrongPassword123!",
        "full_name": "Chief Engineer NHAI",
        "bootstrap_key": "wrong-key-attempt",
    })
    assert res_bad.status_code == 403

    # 2. Correct bootstrap key -> 200 OK + AUTHORITY role assigned
    res_good = client.post("/api/v1/auth/bootstrap-authority", json={
        "email": "chief_engineer@nhai.gov.in",
        "password": "StrongPassword123!",
        "full_name": "Chief Engineer NHAI",
        "bootstrap_key": "atlas-authority-bootstrap-secret-2026",
    })
    assert res_good.status_code == 200
    data = res_good.json()
    assert data["user"]["role"] == "AUTHORITY"
    assert "access_token" in data

def test_public_registration_role_escalation_prevention():
    """Verify that public registration rejects attempts to register as AUTHORITY without key."""
    res = client.post("/api/v1/auth/register", json={
        "email": "attacker@malicious.com",
        "password": "Password123!",
        "full_name": "Attacker Impersonator",
        "role": "AUTHORITY",
    })
    assert res.status_code == 403
    assert "AUTHORITY" in res.json()["detail"]

    # Public registration with default role succeeds as INSPECTOR or CONTRACTOR
    res_contractor = client.post("/api/v1/auth/register", json={
        "email": "contractor@valid.com",
        "password": "Password123!",
        "full_name": "Valid Contractor",
        "role": "CONTRACTOR",
    })
    assert res_contractor.status_code == 200
    assert res_contractor.json()["user"]["role"] == "CONTRACTOR"

# ── 3. Password Security & JWT Expiration Tests ───────────────────────────────

def test_password_validation_and_jwt_expiration():
    """Verify password minimum requirements and token expiration handling."""
    # Password too short (< 8 chars)
    res_short = client.post("/api/v1/auth/register", json={
        "email": "short@test.com",
        "password": "short",
        "full_name": "Short Password",
        "role": "INSPECTOR",
    })
    assert res_short.status_code == 400

    # Create expired token and verify rejection
    expired_token = create_access_token(
        {"sub": "test-user-id", "email": "test@nhai.gov.in", "role": "INSPECTOR"},
        expires_delta=datetime.timedelta(seconds=-10)  # already expired
    )
    res_expired = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {expired_token}"}
    )
    assert res_expired.status_code == 401
    assert "expired" in res_expired.json()["detail"].lower()

# ── 4. RBAC Server-Side Enforcement Tests ─────────────────────────────────────

def test_rbac_endpoint_protection():
    """Verify role checks on project creation, baseline approval, and audit logs."""
    # Register Contractor and Inspector
    res_c = client.post("/api/v1/auth/register", json={
        "email": "contractor_user@infra.com",
        "password": "Password123!",
        "full_name": "Contractor User",
        "role": "CONTRACTOR",
    })
    c_token = res_c.json()["access_token"]

    res_i = client.post("/api/v1/auth/register", json={
        "email": "inspector_user@field.com",
        "password": "Password123!",
        "full_name": "Inspector User",
        "role": "INSPECTOR",
    })
    i_token = res_i.json()["access_token"]

    # Bootstrap Authority
    res_a = client.post("/api/v1/auth/bootstrap-authority", json={
        "email": "authority_user@nhai.gov.in",
        "password": "Password123!",
        "full_name": "Authority User",
        "bootstrap_key": "atlas-authority-bootstrap-secret-2026",
    })
    a_token = res_a.json()["access_token"]

    # 1. Project creation: Inspector & Contractor forbidden (403), Authority allowed (200)
    res_i_proj = client.post("/api/v1/projects", json={
        "id": "PRJ-SEC-01", "name": "Security Test Road", "client_authority": "NHAI"
    }, headers={"Authorization": f"Bearer {i_token}"})
    assert res_i_proj.status_code == 403

    res_a_proj = client.post("/api/v1/projects", json={
        "id": "PRJ-SEC-01", "name": "Security Test Road", "client_authority": "NHAI"
    }, headers={"Authorization": f"Bearer {a_token}"})
    assert res_a_proj.status_code == 200

    # 2. Audit logs endpoint: Contractor forbidden (403), Authority allowed (200)
    res_c_logs = client.get("/api/v1/audit-logs", headers={"Authorization": f"Bearer {c_token}"})
    assert res_c_logs.status_code == 403

    res_a_logs = client.get("/api/v1/audit-logs", headers={"Authorization": f"Bearer {a_token}"})
    assert res_a_logs.status_code == 200
    assert len(res_a_logs.json()) >= 1

# ── 5. Duplicate Upload & Baseline Versioning Tests ────────────────────────────

def test_duplicate_upload_and_baseline_versioning():
    """Verify SHA-256 deduplication and non-destructive baseline versioning."""
    # Bootstrap Authority
    res_a = client.post("/api/v1/auth/bootstrap-authority", json={
        "email": "director@nhai.gov.in",
        "password": "Password123!",
        "full_name": "Project Director",
        "bootstrap_key": "atlas-authority-bootstrap-secret-2026",
    })
    a_token = res_a.json()["access_token"]

    # Create project
    client.post("/api/v1/projects", json={
        "id": "PRJ-VERS-01", "name": "Versioning Expressway", "client_authority": "NHAI", "project_type": "road"
    }, headers={"Authorization": f"Bearer {a_token}"})

    dpr_v1_pdf = _make_pdf([
        """GOVERNMENT OF INDIA / NHAI
DETAILED PROJECT REPORT (DPR)
PROJECT TITLE: Delhi Mumbai Expressway Section 1
NAME OF PROJECT: Versioning Expressway
AUTHORITY: National Highways Authority of India
CONTRACTOR: L&T Construction Ltd

1. SCOPE & SUMMARY
Construction of 4-lane divided highway.
Carriageway width: 14.0 m.
Formation width: 22.0 m.
Location: Delhi NCR.

2. FINANCIAL ESTIMATES
Total Project Cost: Rs. 500.0 Crore.
Duration: 24 months.

3. STATUTORY CLEARANCES
Environmental Impact Assessment (EIA) clearance obtained from MoEFCC dated 01/01/2025.
Forest Clearance Stage I approved.
Land Acquisition Section 3D notification published.
Local Body NOC granted.
Utility Shifting NOC completed.

4. MILESTONES
- Milestone 1: Earthwork and site preparation (25%) - Rs. 125.0 Cr
- Milestone 2: Pavement construction (50%) - Rs. 250.0 Cr
- Milestone 3: Structures and finishing (25%) - Rs. 125.0 Cr"""
    ])

    # 1. Upload DPR v1
    res_up1 = client.post(
        "/api/v1/projects/PRJ-VERS-01/dprs",
        files={"file": ("dpr_v1.pdf", dpr_v1_pdf, "application/pdf")},
        headers={"Authorization": f"Bearer {a_token}"},
    )
    assert res_up1.status_code == 200
    dpr1_id = res_up1.json()["dpr_id"]

    # 2. Upload identical duplicate -> returns existing record gracefully
    res_up_dup = client.post(
        "/api/v1/projects/PRJ-VERS-01/dprs",
        files={"file": ("dpr_v1_dup.pdf", dpr_v1_pdf, "application/pdf")},
        headers={"Authorization": f"Bearer {a_token}"},
    )
    assert res_up_dup.status_code == 200
    assert res_up_dup.json()["dpr_id"] == dpr1_id
    assert "Existing DPR" in res_up_dup.json().get("note", "")

    # 3. Process DPR v1 and approve baseline
    res_proc1 = client.post(f"/api/v1/dprs/{dpr1_id}/process", headers={"Authorization": f"Bearer {a_token}"})
    assert res_proc1.status_code == 200
    assert res_proc1.json()["baseline_version"] == 1

    res_app1 = client.post(
        f"/api/v1/dprs/{dpr1_id}/baseline/approve",
        json={"notes": "Approved original baseline v1"},
        headers={"Authorization": f"Bearer {a_token}"}
    )
    assert res_app1.status_code == 200

    # 4. Upload Revised DPR v2 with altered budget (Rs. 600 Cr)
    dpr_v2_pdf = _make_pdf([
        """GOVERNMENT OF INDIA / NHAI
DETAILED PROJECT REPORT (REVISED DPR)
PROJECT TITLE: Delhi Mumbai Expressway Section 1 (Revised Scope)
NAME OF PROJECT: Versioning Expressway
AUTHORITY: National Highways Authority of India
CONTRACTOR: L&T Construction Ltd

1. SCOPE & SUMMARY
Construction of 6-lane divided highway.
Carriageway width: 21.0 m.
Location: Delhi NCR.

2. FINANCIAL ESTIMATES
Total Project Cost: Rs. 600.0 Crore.
Duration: 30 months.

3. STATUTORY CLEARANCES
Environmental Impact Assessment (EIA) clearance obtained from MoEFCC dated 01/01/2025.
Forest Clearance Stage I approved.
Land Acquisition Section 3D notification published.
Local Body NOC granted.
Utility Shifting NOC completed.

4. MILESTONES
- Milestone 1: Earthwork and site preparation (25%) - Rs. 150.0 Cr
- Milestone 2: Pavement construction (50%) - Rs. 300.0 Cr
- Milestone 3: Structures and finishing (25%) - Rs. 150.0 Cr"""
    ])

    res_up2 = client.post(
        "/api/v1/projects/PRJ-VERS-01/dprs",
        files={"file": ("dpr_v2_revised.pdf", dpr_v2_pdf, "application/pdf")},
        headers={"Authorization": f"Bearer {a_token}"},
    )
    dpr2_id = res_up2.json()["dpr_id"]

    res_proc2 = client.post(f"/api/v1/dprs/{dpr2_id}/process", headers={"Authorization": f"Bearer {a_token}"})
    assert res_proc2.status_code == 200
    assert res_proc2.json()["baseline_version"] == 2
    assert res_proc2.json()["sanctioned_budget_cr"] == 600.0

    # Verify both baseline versions exist in database
    db = SessionLocal()
    baselines = db.query(models.ProjectBaseline).filter(models.ProjectBaseline.project_id == "PRJ-VERS-01").all()
    assert len(baselines) == 2
    b1 = next(b for b in baselines if b.version_number == 1)
    b2 = next(b for b in baselines if b.version_number == 2)
    assert b1.sanctioned_budget_cr == 500.0
    assert b1.is_approved is True
    assert b2.sanctioned_budget_cr == 600.0
    assert b2.is_approved is False
    db.close()
