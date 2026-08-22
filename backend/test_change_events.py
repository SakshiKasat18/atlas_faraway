"""Focused persistence and integration tests for Atlas Project Journey events."""

import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

import models
from change_events import record_change_event
from database import Base, SessionLocal, engine
from main import app


client = TestClient(app)


@pytest.fixture(autouse=True)
def clean_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    uploads = Path(__file__).parent / "static" / "dpr_uploads"
    for path in uploads.glob("CHG-TEST-*"):
        path.unlink(missing_ok=True)


def _pdf_bytes() -> bytes:
    pages = [
        """DETAILED PROJECT REPORT
PROJECT NAME: Change History Test Road
PACKAGE NO: PKG-CHANGE-01
CLIENT AUTHORITY: Test Infrastructure Authority
EPC CONTRACTOR: Test EPC Limited
SANCTIONED COST: Rs. 120 Crore
DURATION: 18 months
SCOPE: Construction of a four lane road, pavement, drainage and bridge works.
PROJECT LOCATION: Test District
DESIGN SPEED: 80 km/h
NUMBER OF LANES: 4
CARRIAGEWAY WIDTH: 7.0 m""",
        """MILESTONE SCHEDULE
Milestone 1: Earthwork completion
Physical weightage: 50%
Financial value: Rs. 60 Crore
Milestone 2: Pavement and drainage completion
Physical weightage: 50%
Financial value: Rs. 60 Crore
BILL OF QUANTITIES
1 | Earthwork | 1000 | Cum | 100 | 100000""",
    ]
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)
    for page in pages:
        text = pdf.beginText(50, 750)
        text.setFont("Helvetica", 10)
        for line in page.splitlines():
            text.textLine(line)
        pdf.drawText(text)
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def _bootstrap_users() -> tuple[str, str]:
    authority = client.post("/api/v1/auth/bootstrap-authority", json={
        "email": "journey-authority@example.com",
        "password": "Password123!",
        "full_name": "Journey Authority",
        "bootstrap_key": "atlas-authority-bootstrap-secret-2026",
    })
    contractor = client.post("/api/v1/auth/register", json={
        "email": "journey-contractor@example.com",
        "password": "Password123!",
        "full_name": "Journey Contractor",
        "role": "CONTRACTOR",
    })
    return authority.json()["access_token"], contractor.json()["access_token"]


def test_change_event_service_persists_and_orders_events():
    db = SessionLocal()
    try:
        user = models.User(
            email="event-service@example.com",
            hashed_password="not-used",
            full_name="Event Service User",
            role=models.UserRole.AUTHORITY,
        )
        project = models.Project(id="CHG-TEST-SERVICE", name="Service Test", client_authority="Authority")
        db.add_all([user, project])
        db.flush()

        earlier = record_change_event(
            db,
            project_id=project.id,
            event_type="FIRST_EVENT",
            actor=user,
            new_state={"status": "FIRST"},
        )
        later = record_change_event(
            db,
            project_id=project.id,
            event_type="SECOND_EVENT",
            actor=user,
            new_state={"status": "SECOND"},
        )
        db.commit()

        persisted = db.query(models.ChangeEvent).order_by(models.ChangeEvent.timestamp.asc()).all()
        assert [event.id for event in persisted] == [earlier.id, later.id]
        assert persisted[0].actor_name == "Event Service User"
        assert persisted[0].actor_role == models.UserRole.AUTHORITY
        assert persisted[0].new_state == {"status": "FIRST"}
    finally:
        db.close()


def test_change_event_rollback_follows_domain_transaction():
    db = SessionLocal()
    try:
        project = models.Project(id="CHG-TEST-ROLLBACK", name="Rollback Test", client_authority="Authority")
        db.add(project)
        db.flush()
        record_change_event(db, project_id=project.id, event_type="PROJECT_CREATED", entity_id=project.id)
        db.rollback()
    finally:
        db.close()

    verify = SessionLocal()
    try:
        assert verify.query(models.Project).filter_by(id="CHG-TEST-ROLLBACK").first() is None
        assert verify.query(models.ChangeEvent).filter_by(project_id="CHG-TEST-ROLLBACK").count() == 0
    finally:
        verify.close()


def test_project_dpr_baseline_and_approval_generate_journey_events():
    authority_token, contractor_token = _bootstrap_users()
    authority_headers = {"Authorization": f"Bearer {authority_token}"}
    contractor_headers = {"Authorization": f"Bearer {contractor_token}"}

    project = client.post("/api/v1/projects", json={
        "id": "CHG-TEST-INTEGRATED",
        "name": "Integrated Journey Project",
        "client_authority": "Test Infrastructure Authority",
        "project_type": "road",
    }, headers=authority_headers)
    assert project.status_code == 200

    upload = client.post(
        "/api/v1/projects/CHG-TEST-INTEGRATED/dprs",
        files={"file": ("journey_dpr.pdf", _pdf_bytes(), "application/pdf")},
        headers=contractor_headers,
    )
    assert upload.status_code == 200
    dpr_id = upload.json()["dpr_id"]

    process = client.post(f"/api/v1/dprs/{dpr_id}/process", headers=contractor_headers)
    assert process.status_code == 200
    assert process.json()["is_valid"] is True

    approve = client.post(
        f"/api/v1/dprs/{dpr_id}/baseline/approve",
        json={"notes": "Approved after technical review."},
        headers=authority_headers,
    )
    assert approve.status_code == 200

    journey = client.get("/api/v1/projects/CHG-TEST-INTEGRATED/journey", headers=contractor_headers)
    assert journey.status_code == 200
    events = journey.json()
    assert [event["event_type"] for event in events] == [
        "PROJECT_CREATED",
        "DPR_SUBMITTED",
        "DPR_PROCESSED",
        "BASELINE_GENERATED",
        "BASELINE_APPROVED",
    ]
    assert [event["timestamp"] for event in events] == sorted(event["timestamp"] for event in events)

    submitted = events[1]
    assert submitted["entity_id"] == dpr_id
    assert submitted["actor_role"] == "CONTRACTOR"
    assert submitted["new_state"]["validation_status"] == "UPLOADED"

    processed = events[2]
    assert processed["previous_state"]["validation_status"] == "UPLOADED"
    assert processed["new_state"]["validation_status"] == "BASELINE_READY"

    generated = events[3]
    assert generated["reference_type"] == "DPR_DOCUMENT"
    assert generated["reference_id"] == dpr_id
    assert generated["new_state"]["is_approved"] is False

    approved = events[4]
    assert approved["actor_role"] == "AUTHORITY"
    assert approved["previous_state"]["is_approved"] is False
    assert approved["new_state"]["is_approved"] is True
    assert approved["reason"] == "Approved after technical review."


def test_journey_requires_authentication_and_unknown_project_is_404():
    authority_token, _ = _bootstrap_users()
    headers = {"Authorization": f"Bearer {authority_token}"}
    unauthenticated = client.get("/api/v1/projects/missing/journey")
    assert unauthenticated.status_code in (401, 403)
    missing = client.get("/api/v1/projects/missing/journey", headers=headers)
    assert missing.status_code == 404
