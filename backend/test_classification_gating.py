"""Regression tests for classification-gated baseline persistence."""

import datetime
import io

import pytest
from fastapi.testclient import TestClient
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

import models
from database import Base, SessionLocal, engine
from main import app


client = TestClient(app)


@pytest.fixture(autouse=True)
def clean_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield


def _uncertain_document() -> bytes:
    pages = [
        """DETAILED PROJECT REPORT
Infrastructure development technical study for a public works facility.
Project identity: Regional administration facility.
Estimated budget: Rs. 25 Crore.
Construction period: 18 months.
Technical engineering design includes reinforced concrete and drainage.
Location: Test District, Test State.
Site area: 12000 sqm.
Building height: 18 m.
Number of floors: 4.
This report records scope, cost estimates, schedule and site information.""",
        """FINANCIAL AND TECHNICAL SUMMARY
Cost estimate for civil works: Rs. 25 Crore.
Schedule period is eighteen months.
The structure uses RCC framed construction.
Drain dimensions: 600 mm x 600 mm.
Local approvals and environmental requirements require review.
The facility is located within the municipal development area.""",
    ]
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=letter)
    for page in pages:
        text = pdf.beginText(50, 750)
        for line in page.splitlines():
            text.textLine(line)
        pdf.drawText(text)
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def test_uncertain_classification_persists_provisional_intelligence_without_baseline():
    authority = client.post("/api/v1/auth/bootstrap-authority", json={
        "email": "classification-authority@example.com",
        "password": "Password123!",
        "full_name": "Classification Authority",
        "bootstrap_key": "atlas-authority-bootstrap-secret-2026",
    }).json()
    headers = {"Authorization": f"Bearer {authority['access_token']}"}
    client.post("/api/v1/projects", json={
        "id": "CLASSIFICATION-TEST",
        "name": "Classification Test",
        "client_authority": "Test Authority",
        "project_type": "building",
    }, headers=headers)
    upload = client.post(
        "/api/v1/projects/CLASSIFICATION-TEST/dprs",
        files={"file": ("uncertain.pdf", _uncertain_document(), "application/pdf")},
        headers=headers,
    )
    dpr_id = upload.json()["dpr_id"]
    before = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    processed = client.post(f"/api/v1/dprs/{dpr_id}/process", headers=headers)
    after = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)

    assert processed.status_code == 200
    payload = processed.json()
    assert payload["status"] == "REVIEW_REQUIRED"
    assert payload["requires_review"] is True
    assert payload["classification"]["document_type"] == "UNCERTAIN"
    assert payload["baseline_id"] is None
    assert payload["provisional_intelligence"]["sanctioned_budget_cr"] == 25.0

    db = SessionLocal()
    try:
        dpr = db.query(models.DPRDocument).filter(models.DPRDocument.id == dpr_id).one()
        assert dpr.validation_status == models.DPRValidationStatus.REVIEW_REQUIRED
        assert dpr.validation_details["review_required"] is True
        assert dpr.validation_details["provisional_intelligence"]["sanctioned_budget_cr"] == 25.0
        assert db.query(models.ProjectBaseline).filter(models.ProjectBaseline.dpr_document_id == dpr_id).count() == 0
    finally:
        db.close()

    # Reading a baseline now requires a session, so the "no baseline was
    # generated" assertion has to be made as a signed-in user — otherwise the
    # 401 would mask whether a baseline exists at all.
    baseline = client.get(f"/api/v1/dprs/{dpr_id}/baseline", headers=headers)
    assert baseline.status_code == 404
    journey = client.get("/api/v1/projects/CLASSIFICATION-TEST/journey", headers=headers).json()
    event_types = [event["event_type"] for event in journey]
    assert "CLASSIFICATION_UNCERTAIN" in event_types
    assert "BASELINE_GENERATED" not in event_types
    classification_event = next(event for event in journey if event["event_type"] == "CLASSIFICATION_UNCERTAIN")
    persisted_timestamp = datetime.datetime.fromisoformat(classification_event["timestamp"])
    assert before <= persisted_timestamp <= after

    evidence = client.get(
        f"/api/v1/projects/CLASSIFICATION-TEST/evidence-summary?dpr_id={dpr_id}",
        headers=headers,
    ).json()
    document = evidence["modules"]["document"]["data"]
    assert document["review_required"] is True
    assert document["provisional_intelligence"]["sanctioned_budget_cr"] == 25.0
    assert evidence["modules"]["baseline"]["state"] == "NOT_RUN"
