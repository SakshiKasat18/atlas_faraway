"""Canonical Atlas execution-assurance workflow APIs."""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import uuid
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

import models
from auth import get_current_user, require_role
from change_events import record_change_event
from database import get_db
from storage_service import get_storage_service


router = APIRouter()
storage = get_storage_service()
VARIANCE_THRESHOLD_PCT = float(os.environ.get("ASSURANCE_VARIANCE_THRESHOLD_PCT", "10"))
CORROBORATION_TOLERANCE_PCT = float(os.environ.get("ASSURANCE_CORROBORATION_TOLERANCE_PCT", "5"))
MAX_EVIDENCE_BYTES = int(os.environ.get("MAX_EVIDENCE_BYTES", str(25 * 1024 * 1024)))


class CycleCreateRequest(BaseModel):
    baseline_id: Optional[str] = None
    period_start: datetime.date
    period_end: datetime.date
    baseline_progress_pct: float = Field(ge=0, le=100)


class ClaimCreateRequest(BaseModel):
    claimed_progress_pct: float = Field(ge=0, le=100)
    milestone_id: Optional[str] = None
    completed_milestone_ids: list[str] = Field(default_factory=list)
    issues: Optional[str] = None
    delays: Optional[str] = None
    supporting_information: Optional[str] = None


class DecisionCreateRequest(BaseModel):
    decision: str
    reason: str = Field(min_length=3)


def _cycle_or_404(db: Session, cycle_id: str) -> models.AssuranceCycle:
    cycle = db.query(models.AssuranceCycle).filter(models.AssuranceCycle.id == cycle_id).first()
    if not cycle:
        raise HTTPException(status_code=404, detail="Assurance cycle not found")
    return cycle


def _evidence_url(item: models.EvidenceArtifact) -> Optional[str]:
    return storage.generate_access_url(item.storage_key) if item.storage_key else None


def _serialize_claim(claim: models.ProgressClaim) -> dict:
    return {
        "id": claim.id,
        "cycle_id": claim.cycle_id,
        "milestone_id": claim.milestone_id,
        "claimed_progress_pct": claim.claimed_progress_pct,
        "completed_milestone_ids": claim.completed_milestone_ids or [],
        "issues": claim.issues,
        "delays": claim.delays,
        "supporting_information": claim.supporting_information,
        "status": claim.status,
        "submitted_by": claim.submitter.full_name if claim.submitter else None,
        "submitted_at": claim.submitted_at,
    }


def _serialize_evidence(item: models.EvidenceArtifact) -> dict:
    return {
        "id": item.id,
        "cycle_id": item.cycle_id,
        "claim_id": item.claim_id,
        "evidence_type": item.evidence_type,
        "description": item.description,
        "observed_progress_pct": item.observed_progress_pct,
        "file_name": item.file_name,
        "media_type": item.media_type,
        "sha256": item.sha256_hash,
        "file_url": _evidence_url(item),
        "actor_type": item.actor_type,
        "submitted_by": item.submitter.full_name if item.submitter else "Atlas",
        "captured_at": item.captured_at,
        "created_at": item.created_at,
        "metadata": item.metadata_json or {},
    }


def _serialize_verification(item: models.VerificationResult) -> dict:
    return {
        "id": item.id,
        "cycle_id": item.cycle_id,
        "claim_id": item.claim_id,
        "status": item.status,
        "claimed_progress_pct": item.claimed_progress_pct,
        "observed_progress_pct": item.observed_progress_pct,
        "variance_pct": item.variance_pct,
        "threshold_pct": item.threshold_pct,
        "confidence": item.confidence,
        "method": item.method,
        "method_version": item.method_version,
        "summary": item.summary,
        "evidence_ids": item.evidence_ids or [],
        "completed_at": item.completed_at,
    }


def _serialize_finding(item: models.AssuranceFinding) -> dict:
    return {
        "id": item.id,
        "cycle_id": item.cycle_id,
        "verification_id": item.verification_id,
        "finding_type": item.finding_type,
        "title": item.title,
        "summary": item.summary,
        "severity": item.severity,
        "confidence": item.confidence,
        "status": item.status,
        "evidence_ids": item.evidence_ids or [],
        "created_at": item.created_at,
        "updated_at": item.updated_at,
        "decisions": [
            {
                "id": decision.id,
                "decision": decision.decision,
                "reason": decision.reason,
                "previous_finding_status": decision.previous_finding_status,
                "new_finding_status": decision.new_finding_status,
                "actor": decision.actor.full_name if decision.actor else None,
                "created_at": decision.created_at,
            }
            for decision in item.decisions
        ],
    }


def _serialize_cycle(cycle: models.AssuranceCycle, include_children: bool = False) -> dict:
    payload = {
        "id": cycle.id,
        "project_id": cycle.project_id,
        "baseline_id": cycle.baseline_id,
        "sequence_number": cycle.sequence_number,
        "period_start": cycle.period_start,
        "period_end": cycle.period_end,
        "baseline_progress_pct": cycle.baseline_progress_pct,
        "status": cycle.status,
        "started_at": cycle.started_at,
        "closed_at": cycle.closed_at,
        "created_by": cycle.creator.full_name if cycle.creator else None,
    }
    if include_children:
        payload.update({
            "claim": _serialize_claim(cycle.claims[0]) if cycle.claims else None,
            "evidence": [_serialize_evidence(item) for item in cycle.evidence],
            "verification": _serialize_verification(cycle.verifications[-1]) if cycle.verifications else None,
            "findings": [_serialize_finding(item) for item in cycle.findings],
        })
    return payload


@router.get("/projects/{project_id}/assurance-cycles")
def list_assurance_cycles(
    project_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    if not db.query(models.Project).filter(models.Project.id == project_id).first():
        raise HTTPException(status_code=404, detail="Project not found")
    cycles = db.query(models.AssuranceCycle).filter(
        models.AssuranceCycle.project_id == project_id
    ).order_by(models.AssuranceCycle.sequence_number.desc()).all()
    return [_serialize_cycle(cycle) for cycle in cycles]


@router.post("/projects/{project_id}/assurance-cycles")
def create_assurance_cycle(
    project_id: str,
    request: CycleCreateRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(models.UserRole.AUTHORITY)),
):
    if request.period_end < request.period_start:
        raise HTTPException(status_code=400, detail="Cycle period_end must be on or after period_start")
    project = db.query(models.Project).filter(models.Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    baseline_query = db.query(models.ProjectBaseline).filter(
        models.ProjectBaseline.project_id == project_id,
        models.ProjectBaseline.is_approved == True,  # noqa: E712
    )
    baseline = baseline_query.filter(models.ProjectBaseline.id == request.baseline_id).first() if request.baseline_id else baseline_query.order_by(models.ProjectBaseline.version_number.desc()).first()
    if not baseline:
        raise HTTPException(status_code=409, detail="An approved project baseline is required before starting execution assurance")
    active = db.query(models.AssuranceCycle).filter(
        models.AssuranceCycle.project_id == project_id,
        models.AssuranceCycle.status != "CLOSED",
    ).first()
    if active:
        raise HTTPException(status_code=409, detail=f"Assurance cycle {active.sequence_number} is still active")
    next_sequence = (db.query(func.max(models.AssuranceCycle.sequence_number)).filter(models.AssuranceCycle.project_id == project_id).scalar() or 0) + 1
    cycle = models.AssuranceCycle(
        project_id=project_id,
        baseline_id=baseline.id,
        sequence_number=next_sequence,
        period_start=request.period_start,
        period_end=request.period_end,
        baseline_progress_pct=request.baseline_progress_pct,
        status="OPEN",
        created_by_user_id=current_user.id,
    )
    db.add(cycle)
    db.flush()
    record_change_event(
        db,
        project_id=project_id,
        event_type="ASSURANCE_CYCLE_STARTED",
        actor=current_user,
        entity_type="ASSURANCE_CYCLE",
        entity_id=cycle.id,
        new_state={"sequence_number": next_sequence, "status": "OPEN", "baseline_progress_pct": request.baseline_progress_pct},
        reason="Execution assurance cycle started against the approved baseline.",
        reference_type="PROJECT_BASELINE",
        reference_id=baseline.id,
        details={"period_start": request.period_start.isoformat(), "period_end": request.period_end.isoformat()},
    )
    db.commit()
    db.refresh(cycle)
    return _serialize_cycle(cycle, include_children=True)


@router.get("/assurance-cycles/{cycle_id}")
def get_assurance_cycle(
    cycle_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    return _serialize_cycle(_cycle_or_404(db, cycle_id), include_children=True)


@router.post("/assurance-cycles/{cycle_id}/claims")
def submit_progress_claim(
    cycle_id: str,
    request: ClaimCreateRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(models.UserRole.CONTRACTOR, models.UserRole.AUTHORITY)),
):
    cycle = _cycle_or_404(db, cycle_id)
    if cycle.status == "CLOSED":
        raise HTTPException(status_code=409, detail="Cannot submit a claim to a closed cycle")
    if cycle.claims:
        raise HTTPException(status_code=409, detail="This cycle already has an active progress claim")
    if request.milestone_id:
        milestone = db.query(models.Milestone).filter(models.Milestone.id == request.milestone_id, models.Milestone.baseline_id == cycle.baseline_id).first()
        if not milestone:
            raise HTTPException(status_code=404, detail="Milestone does not belong to the cycle baseline")
    claim = models.ProgressClaim(
        project_id=cycle.project_id,
        cycle_id=cycle.id,
        milestone_id=request.milestone_id,
        claimed_progress_pct=request.claimed_progress_pct,
        completed_milestone_ids=request.completed_milestone_ids,
        issues=request.issues,
        delays=request.delays,
        supporting_information=request.supporting_information,
        submitted_by_user_id=current_user.id,
    )
    previous_status = cycle.status
    cycle.status = "CLAIM_SUBMITTED"
    db.add(claim)
    db.flush()
    record_change_event(
        db,
        project_id=cycle.project_id,
        event_type="CLAIM_SUBMITTED",
        actor=current_user,
        entity_type="PROGRESS_CLAIM",
        entity_id=claim.id,
        previous_state={"cycle_status": previous_status},
        new_state={"cycle_status": cycle.status, "claimed_progress_pct": claim.claimed_progress_pct},
        reason="Contractor progress claim submitted for verification.",
        reference_type="ASSURANCE_CYCLE",
        reference_id=cycle.id,
        details={"completed_milestone_ids": request.completed_milestone_ids},
    )
    db.commit()
    db.refresh(claim)
    return _serialize_claim(claim)


@router.post("/assurance-cycles/{cycle_id}/evidence")
async def add_cycle_evidence(
    cycle_id: str,
    evidence_type: str = Form(...),
    description: Optional[str] = Form(None),
    observed_progress_pct: Optional[float] = Form(None),
    claim_id: Optional[str] = Form(None),
    captured_at: Optional[datetime.datetime] = Form(None),
    file: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    cycle = _cycle_or_404(db, cycle_id)
    if cycle.status == "CLOSED":
        raise HTTPException(status_code=409, detail="Cannot add evidence to a closed cycle")
    evidence_type = evidence_type.upper()
    allowed = {"FIELD_PROGRESS", "SAFETY_PHOTO", "SUPPORTING_DOCUMENT"}
    if evidence_type not in allowed:
        raise HTTPException(status_code=400, detail=f"Unsupported evidence_type. Expected one of {sorted(allowed)}")
    if evidence_type in {"FIELD_PROGRESS", "SAFETY_PHOTO"} and current_user.role not in {models.UserRole.INSPECTOR, models.UserRole.AUTHORITY}:
        raise HTTPException(status_code=403, detail="Field and safety evidence requires INSPECTOR or AUTHORITY role")
    if evidence_type == "SUPPORTING_DOCUMENT" and current_user.role not in {models.UserRole.CONTRACTOR, models.UserRole.AUTHORITY}:
        raise HTTPException(status_code=403, detail="Supporting evidence requires CONTRACTOR or AUTHORITY role")
    if evidence_type == "FIELD_PROGRESS" and observed_progress_pct is None:
        raise HTTPException(status_code=400, detail="FIELD_PROGRESS evidence requires observed_progress_pct")
    if observed_progress_pct is not None and not 0 <= observed_progress_pct <= 100:
        raise HTTPException(status_code=400, detail="observed_progress_pct must be between 0 and 100")
    if not file:
        raise HTTPException(status_code=400, detail="An evidence file is required")
    if claim_id and not db.query(models.ProgressClaim).filter(models.ProgressClaim.id == claim_id, models.ProgressClaim.cycle_id == cycle.id).first():
        raise HTTPException(status_code=404, detail="Claim does not belong to this cycle")
    contents = await file.read()
    if len(contents) > MAX_EVIDENCE_BYTES:
        raise HTTPException(status_code=413, detail="Evidence file exceeds the configured size limit")
    sha256 = hashlib.sha256(contents).hexdigest()
    key = f"evidence/{cycle.project_id}/{cycle.id}/{uuid.uuid4()}_{Path(file.filename or 'evidence').name}"
    storage.save_file(contents, key)
    item = models.EvidenceArtifact(
        project_id=cycle.project_id,
        cycle_id=cycle.id,
        claim_id=claim_id or (cycle.claims[0].id if cycle.claims else None),
        evidence_type=evidence_type,
        description=description,
        observed_progress_pct=observed_progress_pct,
        storage_key=key,
        file_name=file.filename,
        media_type=file.content_type,
        sha256_hash=sha256,
        actor_type="USER",
        submitted_by_user_id=current_user.id,
        captured_at=captured_at,
    )
    previous_status = cycle.status
    cycle.status = "EVIDENCE_ADDED"
    db.add(item)
    db.flush()
    record_change_event(
        db,
        project_id=cycle.project_id,
        event_type="EVIDENCE_ADDED",
        actor=current_user,
        entity_type="EVIDENCE_ARTIFACT",
        entity_id=item.id,
        previous_state={"cycle_status": previous_status},
        new_state={"cycle_status": cycle.status, "evidence_type": evidence_type, "observed_progress_pct": observed_progress_pct},
        reason=description or f"{evidence_type.replace('_', ' ').title()} added to the assurance cycle.",
        reference_type="ASSURANCE_CYCLE",
        reference_id=cycle.id,
        details={"evidence_ids": [item.id], "sha256": sha256},
    )
    db.commit()
    db.refresh(item)
    return _serialize_evidence(item)


@router.post("/assurance-cycles/{cycle_id}/evidence/satellite")
def import_satellite_evidence(
    cycle_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(models.UserRole.INSPECTOR, models.UserRole.AUTHORITY)),
):
    cycle = _cycle_or_404(db, cycle_id)
    existing = db.query(models.EvidenceArtifact).filter(models.EvidenceArtifact.cycle_id == cycle.id, models.EvidenceArtifact.evidence_type == "SATELLITE_OBSERVATION").first()
    if existing:
        return _serialize_evidence(existing)
    path = Path(__file__).parent / "satellite_cache" / f"{cycle.project_id}.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise HTTPException(status_code=409, detail="No persisted satellite observation exists for this project")
    if payload.get("id") != cycle.project_id or payload.get("satellite_actual_pct") is None:
        raise HTTPException(status_code=409, detail="Persisted satellite output is not valid for this project")
    item = models.EvidenceArtifact(
        project_id=cycle.project_id,
        cycle_id=cycle.id,
        claim_id=cycle.claims[0].id if cycle.claims else None,
        evidence_type="SATELLITE_OBSERVATION",
        description=payload.get("evidence"),
        observed_progress_pct=float(payload["satellite_actual_pct"]),
        actor_type="SYSTEM",
        metadata_json=payload,
    )
    previous_status = cycle.status
    cycle.status = "EVIDENCE_ADDED"
    db.add(item)
    db.flush()
    record_change_event(
        db,
        project_id=cycle.project_id,
        event_type="SATELLITE_EVIDENCE_ADDED",
        actor=None,
        entity_type="EVIDENCE_ARTIFACT",
        entity_id=item.id,
        previous_state={"cycle_status": previous_status},
        new_state={"cycle_status": cycle.status, "evidence_type": item.evidence_type, "observed_progress_pct": item.observed_progress_pct},
        reason="Existing satellite observation imported as independent execution evidence.",
        reference_type="ASSURANCE_CYCLE",
        reference_id=cycle.id,
        details={"evidence_ids": [item.id], "triggered_by_user_id": current_user.id},
    )
    db.commit()
    db.refresh(item)
    return _serialize_evidence(item)


@router.post("/assurance-cycles/{cycle_id}/verify")
def verify_cycle_claim(
    cycle_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(models.UserRole.INSPECTOR, models.UserRole.AUTHORITY)),
):
    cycle = _cycle_or_404(db, cycle_id)
    if not cycle.claims:
        raise HTTPException(status_code=409, detail="A contractor progress claim is required before verification")
    claim = cycle.claims[0]
    if claim.verifications:
        raise HTTPException(status_code=409, detail="This claim has already been verified")
    observations = [item for item in cycle.evidence if item.observed_progress_pct is not None and item.evidence_type in {"FIELD_PROGRESS", "SATELLITE_OBSERVATION"}]
    evidence_ids = [item.id for item in observations]
    previous_status = cycle.status
    if observations:
        observed = round(sum(item.observed_progress_pct for item in observations) / len(observations), 2)
        variance = round(claim.claimed_progress_pct - observed, 2)
        status = "REVIEW_REQUIRED" if abs(variance) > VARIANCE_THRESHOLD_PCT else "ALIGNED"
        evidence_types = {item.evidence_type for item in observations}
        confidence = 0.9 if {"FIELD_PROGRESS", "SATELLITE_OBSERVATION"}.issubset(evidence_types) else 0.75
        summary = f"Claimed progress {claim.claimed_progress_pct}% compared with observed progress {observed}% ({variance:+.2f} percentage-point variance)."
    else:
        observed = None
        variance = None
        status = "INCONCLUSIVE"
        confidence = 0.0
        summary = "Verification is inconclusive because no structured field or satellite progress observation is available."
    verification = models.VerificationResult(
        project_id=cycle.project_id,
        cycle_id=cycle.id,
        claim_id=claim.id,
        status=status,
        claimed_progress_pct=claim.claimed_progress_pct,
        observed_progress_pct=observed,
        variance_pct=variance,
        threshold_pct=VARIANCE_THRESHOLD_PCT,
        confidence=confidence,
        method="CLAIM_OBSERVATION_VARIANCE",
        method_version="1.0",
        summary=summary,
        evidence_ids=evidence_ids,
    )
    cycle.status = "VERIFIED"
    db.add(verification)
    db.flush()
    record_change_event(
        db,
        project_id=cycle.project_id,
        event_type="VERIFICATION_COMPLETED",
        actor=None,
        entity_type="VERIFICATION_RESULT",
        entity_id=verification.id,
        previous_state={"cycle_status": previous_status},
        new_state={"cycle_status": cycle.status, "verification_status": status, "variance_pct": variance},
        reason=summary,
        reference_type="PROGRESS_CLAIM",
        reference_id=claim.id,
        details={"evidence_ids": evidence_ids, "triggered_by_user_id": current_user.id},
    )
    finding = None
    if status == "REVIEW_REQUIRED":
        field_values = [item.observed_progress_pct for item in observations if item.evidence_type == "FIELD_PROGRESS"]
        satellite_values = [item.observed_progress_pct for item in observations if item.evidence_type == "SATELLITE_OBSERVATION"]
        corroborated = bool(field_values and satellite_values and abs(field_values[-1] - satellite_values[-1]) <= CORROBORATION_TOLERANCE_PCT)
        title = "CORROBORATED CONCERN" if corroborated else "PROGRESS VARIANCE REQUIRES REVIEW"
        finding = models.AssuranceFinding(
            project_id=cycle.project_id,
            cycle_id=cycle.id,
            verification_id=verification.id,
            finding_type="PROGRESS_VARIANCE",
            title=title,
            summary="Claimed progress materially exceeds independently observed progress." if variance and variance > 0 else "Observed progress materially differs from the contractor claim.",
            severity="HIGH" if abs(variance or 0) >= 20 else "MEDIUM",
            confidence=confidence,
            status="OPEN",
            evidence_ids=evidence_ids,
        )
        cycle.status = "FINDING_RAISED"
        db.add(finding)
        db.flush()
        record_change_event(
            db,
            project_id=cycle.project_id,
            event_type="FINDING_CREATED",
            actor=None,
            entity_type="ASSURANCE_FINDING",
            entity_id=finding.id,
            new_state={"status": finding.status, "title": finding.title, "severity": finding.severity},
            reason=finding.summary,
            reference_type="VERIFICATION_RESULT",
            reference_id=verification.id,
            details={"evidence_ids": evidence_ids},
        )
    db.commit()
    db.refresh(verification)
    return {"verification": _serialize_verification(verification), "finding": _serialize_finding(finding) if finding else None}


@router.post("/findings/{finding_id}/decisions")
def decide_finding(
    finding_id: str,
    request: DecisionCreateRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(models.UserRole.AUTHORITY)),
):
    finding = db.query(models.AssuranceFinding).filter(models.AssuranceFinding.id == finding_id).first()
    if not finding:
        raise HTTPException(status_code=404, detail="Assurance finding not found")
    decision = request.decision.upper()
    transitions = {
        "CONFIRM_CONCERN": "CONFIRMED",
        "REQUEST_EVIDENCE": "EVIDENCE_REQUESTED",
        "MARK_INCONCLUSIVE": "INCONCLUSIVE",
        "OVERRIDE": "OVERRIDDEN",
        "CLOSE": "CLOSED",
    }
    if decision not in transitions:
        raise HTTPException(status_code=400, detail=f"Unsupported decision. Expected one of {sorted(transitions)}")
    previous_status = finding.status
    new_status = transitions[decision]
    finding.status = new_status
    finding.updated_at = datetime.datetime.utcnow()
    cycle = finding.cycle
    if decision == "REQUEST_EVIDENCE":
        cycle.status = "EVIDENCE_REQUIRED"
    elif decision in {"MARK_INCONCLUSIVE", "OVERRIDE", "CLOSE"}:
        cycle.status = "CLOSED"
        cycle.closed_at = datetime.datetime.utcnow()
    else:
        cycle.status = "AWAITING_CLOSURE"
    record = models.GovernanceDecision(
        project_id=finding.project_id,
        cycle_id=finding.cycle_id,
        finding_id=finding.id,
        decision=decision,
        reason=request.reason,
        previous_finding_status=previous_status,
        new_finding_status=new_status,
        actor_user_id=current_user.id,
    )
    db.add(record)
    db.flush()
    record_change_event(
        db,
        project_id=finding.project_id,
        event_type="AUTHORITY_DECISION",
        actor=current_user,
        entity_type="GOVERNANCE_DECISION",
        entity_id=record.id,
        previous_state={"finding_status": previous_status},
        new_state={"finding_status": new_status, "cycle_status": cycle.status, "decision": decision},
        reason=request.reason,
        reference_type="ASSURANCE_FINDING",
        reference_id=finding.id,
        details={"evidence_ids": finding.evidence_ids or []},
    )
    record_change_event(
        db,
        project_id=finding.project_id,
        event_type="FINDING_STATUS_CHANGED",
        actor=current_user,
        entity_type="ASSURANCE_FINDING",
        entity_id=finding.id,
        previous_state={"status": previous_status},
        new_state={"status": new_status},
        reason=request.reason,
        reference_type="GOVERNANCE_DECISION",
        reference_id=record.id,
        details={"evidence_ids": finding.evidence_ids or []},
    )
    if cycle.status == "CLOSED":
        record_change_event(
            db,
            project_id=finding.project_id,
            event_type="ASSURANCE_CYCLE_CLOSED",
            actor=current_user,
            entity_type="ASSURANCE_CYCLE",
            entity_id=cycle.id,
            new_state={"status": "CLOSED"},
            reason=request.reason,
            reference_type="GOVERNANCE_DECISION",
            reference_id=record.id,
        )
    db.commit()
    db.refresh(record)
    return {"decision": record.decision, "finding": _serialize_finding(finding), "cycle": _serialize_cycle(cycle)}
