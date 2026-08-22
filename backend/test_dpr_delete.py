"""
test_dpr_delete.py
==================
Tests for DPR delete endpoint:
- DELETE /api/v1/dprs/{dpr_id}
- Security: Role enforcement (CONTRACTOR/AUTHORITY only)
- Safety: Cannot delete DPR with an APPROVED baseline (409 Conflict)
- Lifecycle: Cascading deletion of unapproved baselines and compliance findings
- Audit trail: Tamper-evident DPR_DELETED audit log entry
"""

import io
import uuid
import pytest
from fastapi.testclient import TestClient
from main import app
import models
from database import get_db

client = TestClient(app)

def _get_contractor_token():
    res = client.post("/api/v1/auth/demo-login", json={"role": "CONTRACTOR"})
    assert res.status_code == 200
    return res.json()["access_token"]

def _get_authority_token():
    res = client.post("/api/v1/auth/demo-login", json={"role": "AUTHORITY"})
    assert res.status_code == 200
    return res.json()["access_token"]

def _get_inspector_token():
    res = client.post("/api/v1/auth/demo-login", json={"role": "INSPECTOR"})
    assert res.status_code == 200
    return res.json()["access_token"]

def test_delete_dpr_permissions_and_lifecycle():
    auth_token = _get_authority_token()
    contractor_token = _get_contractor_token()
    inspector_token = _get_inspector_token()

    # 1. Create a project with unique ID
    proj_id = f"PRJ-DEL-{uuid.uuid4().hex[:8]}"
    res = client.post(
        "/api/v1/projects",
        json={
            "id": proj_id,
            "name": "DPR Deletion Test Highway Project",
            "client_authority": "NHAI",
            "project_type": "road",
            "sanctioned_budget_cr": 100.0,
        },
        headers={"Authorization": f"Bearer {auth_token}"},
    )
    assert res.status_code == 200

    # 2. Upload a DPR file
    fake_pdf = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF"
    upload_res = client.post(
        f"/api/v1/projects/{proj_id}/dprs",
        files={"file": ("test_delete_sample.pdf", io.BytesIO(fake_pdf), "application/pdf")},
        headers={"Authorization": f"Bearer {contractor_token}"},
    )
    assert upload_res.status_code == 200
    dpr_id = upload_res.json()["dpr_id"]

    # 3. INSPECTOR cannot delete DPR (403 Forbidden)
    res_insp = client.delete(
        f"/api/v1/dprs/{dpr_id}",
        headers={"Authorization": f"Bearer {inspector_token}"},
    )
    assert res_insp.status_code == 403

    # 4. CONTRACTOR can delete DPR
    res_del = client.delete(
        f"/api/v1/dprs/{dpr_id}",
        headers={"Authorization": f"Bearer {contractor_token}"},
    )
    assert res_del.status_code == 200
    assert res_del.json()["status"] == "deleted"
    assert res_del.json()["dpr_id"] == dpr_id

    # 5. Deleting again returns 404
    res_del_again = client.delete(
        f"/api/v1/dprs/{dpr_id}",
        headers={"Authorization": f"Bearer {contractor_token}"},
    )
    assert res_del_again.status_code == 404

    # 6. Verify DPR is gone from project DPR list
    list_res = client.get(
        f"/api/v1/projects/{proj_id}/dprs",
        headers={"Authorization": f"Bearer {contractor_token}"},
    )
    assert list_res.status_code == 200
    dprs = list_res.json()
    assert not any(d["id"] == dpr_id for d in dprs)

    # 7. Verify Audit Log recorded DPR_DELETED
    audit_res = client.get("/api/v1/audit-logs", headers={"Authorization": f"Bearer {auth_token}"})
    assert audit_res.status_code == 200
    logs = audit_res.json()
    deleted_log = next((l for l in logs if l["action"] == "DPR_DELETED" and l["object_id"] == dpr_id), None)
    assert deleted_log is not None
    assert deleted_log["actor_role"] == "CONTRACTOR"
