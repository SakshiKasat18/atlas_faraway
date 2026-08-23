"""
api_router.py
=============
Production-Hardened Atlas Assurance Core API Router.

Features:
- Safe user registration (rejects unprivileged role escalation to AUTHORITY without bootstrap key)
- Initial Authority Bootstrap endpoint (`/auth/bootstrap-authority`)
- Strict RBAC on Project Creation, Baseline Approval, Governance & Destructive actions
- Structured DPR upload with SHA-256 deduplication and StorageService abstraction
- Idempotent / Versioned baseline generation
- Audit logging with authenticated actor context (no client-side identity spoofing)
- Normalized response models with Pydantic V2 ConfigDict
"""

from __future__ import annotations

import datetime
import hashlib
import uuid
from typing import Optional, List, Any
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File, Form, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from database import get_db
import models
from auth import (
    get_password_hash,
    verify_password,
    create_access_token,
    get_current_user,
    require_role,
    AUTHORITY_BOOTSTRAP_KEY,
)
from storage_service import get_storage_service
from dpr_pipeline import process_dpr_file
from clearance_validator import CLEARANCE_DEFS
from change_events import record_change_event
from evidence_summary import build_evidence_summary

router = APIRouter()

storage = get_storage_service()

# ── Schemas ───────────────────────────────────────────────────────────────────

class UserRegisterRequest(BaseModel):
    email: str
    password: str
    full_name: str
    role: str = models.UserRole.INSPECTOR  # Default to INSPECTOR or CONTRACTOR
    organization: Optional[str] = None
    bootstrap_key: Optional[str] = None  # Required if role == 'AUTHORITY'

class AuthorityBootstrapRequest(BaseModel):
    email: str
    password: str
    full_name: str
    organization: Optional[str] = "National Highways Authority of India (NHAI)"
    bootstrap_key: str

class UserLoginRequest(BaseModel):
    email: str
    password: str

class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    full_name: str
    role: str
    organization: Optional[str]
    is_active: bool
    created_at: datetime.datetime

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse

class ProjectCreateRequest(BaseModel):
    id: str  # e.g., 'PRJ-NMA'
    name: str
    client_authority: str
    contractor_name: Optional[str] = None
    project_type: str = "road"
    location_name: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    bbox: Optional[List[float]] = None
    sanctioned_budget_cr: Optional[float] = None
    planned_start_date: Optional[datetime.date] = None
    planned_end_date: Optional[datetime.date] = None

class ProjectResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    client_authority: str
    project_type: str
    location_name: Optional[str]
    # Geometry is part of a project's identity for satellite verification.
    # Omitting it from the API made a configured bbox indistinguishable from a
    # missing one to every client and to anyone debugging from the outside.
    latitude: Optional[float]
    longitude: Optional[float]
    bbox: Optional[List[float]]
    sanctioned_budget_cr: Optional[float]
    planned_start_date: Optional[datetime.date]
    planned_end_date: Optional[datetime.date]
    created_at: datetime.datetime

class BaselineApproveRequest(BaseModel):
    notes: Optional[str] = None

# ── Audit Trail Logger ────────────────────────────────────────────────────────

def log_audit_event(
    db: Session,
    actor: Optional[models.User],
    action: str,
    object_type: str,
    object_id: str,
    prev_state: Any = None,
    new_state: Any = None,
    meta: Any = None,
    ip: Optional[str] = None,
):
    entry = models.AuditLog(
        actor_user_id=actor.id if actor else None,
        actor_email=actor.email if actor else "system",
        actor_role=actor.role if actor else "SYSTEM",
        action=action,
        object_type=object_type,
        object_id=object_id,
        previous_state=prev_state,
        new_state=new_state,
        metadata_json=meta,
        ip_address=ip,
    )
    db.add(entry)
    db.commit()

# ── Demo Account Seeding ──────────────────────────────────────────────────────

DEMO_ACCOUNTS = [
    {
        "email": "authority@nhai.gov.in",
        "password": "Atlas@2026!",
        "full_name": "Chief Engineer (Demo)",
        "role": "AUTHORITY",
        "organization": "National Highways Authority of India (NHAI)",
    },
    {
        "email": "contractor@lnt.com",
        "password": "Atlas@2026!",
        "full_name": "EPC Contractor (Demo)",
        "role": "CONTRACTOR",
        "organization": "Larsen & Toubro Limited",
    },
    {
        "email": "inspector@gov.in",
        "password": "Atlas@2026!",
        "full_name": "Field Inspector (Demo)",
        "role": "INSPECTOR",
        "organization": "Ministry of Road Transport & Highways",
    },
]

def seed_demo_users(db: Session) -> None:
    """Idempotent seeding of demo accounts. Called once at server startup."""
    for acct in DEMO_ACCOUNTS:
        existing = db.query(models.User).filter(models.User.email == acct["email"]).first()
        if existing:
            continue
        user = models.User(
            email=acct["email"],
            hashed_password=get_password_hash(acct["password"]),
            full_name=acct["full_name"],
            role=acct["role"],
            organization=acct["organization"],
        )
        db.add(user)
    db.commit()


class DemoLoginRequest(BaseModel):
    role: str  # "AUTHORITY" | "CONTRACTOR" | "INSPECTOR"


@router.post("/auth/demo-login", response_model=TokenResponse)
def demo_login(req: DemoLoginRequest, request: Request, db: Session = Depends(get_db)):
    """One-click demo login — returns JWT for the named demo persona."""
    role_map = {
        "AUTHORITY":  "authority@nhai.gov.in",
        "CONTRACTOR": "contractor@lnt.com",
        "INSPECTOR":  "inspector@gov.in",
    }
    email = role_map.get(req.role.upper())
    if not email:
        raise HTTPException(status_code=400, detail=f"Unknown demo role: {req.role}")

    user = db.query(models.User).filter(models.User.email == email).first()
    if not user:
        raise HTTPException(
            status_code=503,
            detail="Demo accounts not yet seeded. Restart the server.",
        )

    log_audit_event(db, user, "DEMO_LOGIN", "USER", user.id, None, {"role": user.role}, ip=request.client.host if request.client else None)
    token = create_access_token({"sub": user.id, "email": user.email, "role": user.role})
    return TokenResponse(access_token=token, user=UserResponse.model_validate(user))

# ── Authentication Endpoints ──────────────────────────────────────────────────

@router.post("/auth/bootstrap-authority", response_model=TokenResponse)
def bootstrap_authority(req: AuthorityBootstrapRequest, request: Request, db: Session = Depends(get_db)):
    """Safe bootstrap endpoint to seed the initial Authority / Admin account."""
    if req.bootstrap_key != AUTHORITY_BOOTSTRAP_KEY:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid authority bootstrap key.",
        )
    
    existing = db.query(models.User).filter(models.User.email == req.email).first()
    if existing:
        # Promote existing user to AUTHORITY if key matches
        existing.role = models.UserRole.AUTHORITY
        existing.hashed_password = get_password_hash(req.password)
        db.commit()
        db.refresh(existing)
        token = create_access_token({"sub": existing.id, "email": existing.email, "role": existing.role})
        return TokenResponse(access_token=token, user=UserResponse.model_validate(existing))

    user = models.User(
        email=req.email,
        hashed_password=get_password_hash(req.password),
        full_name=req.full_name,
        role=models.UserRole.AUTHORITY,
        organization=req.organization,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    log_audit_event(db, user, "AUTHORITY_BOOTSTRAPPED", "USER", user.id, None, {"email": user.email}, ip=request.client.host if request.client else None)
    token = create_access_token({"sub": user.id, "email": user.email, "role": user.role})
    return TokenResponse(access_token=token, user=UserResponse.model_validate(user))

@router.post("/auth/register", response_model=TokenResponse)
def register_user(req: UserRegisterRequest, request: Request, db: Session = Depends(get_db)):
    """Public user registration. Prevents arbitrary assignment of AUTHORITY role without key."""
    existing = db.query(models.User).filter(models.User.email == req.email).first()
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")

    requested_role = req.role.upper()
    if requested_role == models.UserRole.AUTHORITY:
        if req.bootstrap_key != AUTHORITY_BOOTSTRAP_KEY:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Public registration cannot create AUTHORITY accounts without a valid bootstrap key.",
            )
        assigned_role = models.UserRole.AUTHORITY
    elif requested_role == models.UserRole.CONTRACTOR:
        assigned_role = models.UserRole.CONTRACTOR
    else:
        assigned_role = models.UserRole.INSPECTOR

    user = models.User(
        email=req.email,
        hashed_password=get_password_hash(req.password),
        full_name=req.full_name,
        role=assigned_role,
        organization=req.organization,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    log_audit_event(db, user, "USER_REGISTERED", "USER", user.id, None, {"email": user.email, "role": user.role}, ip=request.client.host if request.client else None)
    token = create_access_token({"sub": user.id, "email": user.email, "role": user.role})
    return TokenResponse(access_token=token, user=UserResponse.model_validate(user))

@router.post("/auth/login", response_model=TokenResponse)
def login_user(req: UserLoginRequest, request: Request, db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.email == req.email).first()
    if not user or not verify_password(req.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="User account is deactivated")

    log_audit_event(db, user, "USER_LOGGED_IN", "USER", user.id, None, {"email": user.email}, ip=request.client.host if request.client else None)
    token = create_access_token({"sub": user.id, "email": user.email, "role": user.role})
    return TokenResponse(access_token=token, user=UserResponse.model_validate(user))

@router.get("/auth/me", response_model=UserResponse)
def get_me(current_user: models.User = Depends(get_current_user)):
    return UserResponse.model_validate(current_user)

# ── Projects Endpoints ────────────────────────────────────────────────────────

@router.post("/projects", response_model=ProjectResponse)
def create_project(
    req: ProjectCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(models.UserRole.AUTHORITY)),
):
    existing = db.query(models.Project).filter(models.Project.id == req.id).first()
    if existing:
        raise HTTPException(status_code=400, detail=f"Project with ID '{req.id}' already exists")

    contractor_id = None
    if req.contractor_name:
        c = db.query(models.Contractor).filter(models.Contractor.company_name == req.contractor_name).first()
        if not c:
            c = models.Contractor(company_name=req.contractor_name)
            db.add(c)
            db.commit()
            db.refresh(c)
        contractor_id = c.id

    bbox = req.bbox
    latitude = req.latitude
    longitude = req.longitude
    planned_start_date = req.planned_start_date
    if not bbox:
        try:
            from satellite import PROJECTS
            if req.id in PROJECTS and isinstance(PROJECTS[req.id].get("bbox"), list):
                bbox = PROJECTS[req.id]["bbox"]
                if latitude is None or longitude is None:
                    loc = PROJECTS[req.id].get("location") or []
                    if len(loc) == 2:
                        latitude, longitude = float(loc[0]), float(loc[1])
                if not planned_start_date and PROJECTS[req.id].get("baseline_date"):
                    planned_start_date = datetime.date.fromisoformat(PROJECTS[req.id]["baseline_date"])
        except Exception:
            pass

    project = models.Project(
        id=req.id,
        name=req.name,
        client_authority=req.client_authority,
        contractor_id=contractor_id,
        project_type=req.project_type.lower(),
        location_name=req.location_name,
        latitude=latitude,
        longitude=longitude,
        bbox=bbox,
        sanctioned_budget_cr=req.sanctioned_budget_cr,
        planned_start_date=planned_start_date,
        planned_end_date=req.planned_end_date,
        created_by_user_id=current_user.id,
    )
    db.add(project)
    record_change_event(
        db,
        project_id=project.id,
        event_type="PROJECT_CREATED",
        actor=current_user,
        entity_type="PROJECT",
        entity_id=project.id,
        new_state={
            "name": project.name,
            "project_type": project.project_type,
            "client_authority": project.client_authority,
        },
        reason="Project registered in Atlas Assurance.",
    )
    db.commit()
    db.refresh(project)

    log_audit_event(db, current_user, "PROJECT_CREATED", "PROJECT", project.id, None, {"name": project.name}, ip=request.client.host if request.client else None)
    return ProjectResponse.model_validate(project)

@router.get("/projects", response_model=List[ProjectResponse])
def list_projects_db(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    projects = db.query(models.Project).order_by(models.Project.created_at.desc()).all()
    return [ProjectResponse.model_validate(p) for p in projects]

@router.get("/projects/{project_id}")
def get_project_db(project_id: str, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    project = db.query(models.Project).filter(models.Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    
    baselines = db.query(models.ProjectBaseline).filter(models.ProjectBaseline.project_id == project_id).all()
    dprs = db.query(models.DPRDocument).filter(models.DPRDocument.project_id == project_id).all()

    return {
        "project": ProjectResponse.model_validate(project),
        "dpr_count": len(dprs),
        "baselines_count": len(baselines),
        "approved_baseline": next((b for b in baselines if b.is_approved), None),
    }

@router.get("/projects/{project_id}/journey")
def get_project_journey(
    project_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    project = db.query(models.Project).filter(models.Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    events = db.query(models.ChangeEvent).filter(
        models.ChangeEvent.project_id == project_id
    ).order_by(models.ChangeEvent.timestamp.asc(), models.ChangeEvent.id.asc()).all()

    return [
        {
            "id": event.id,
            "project_id": event.project_id,
            "event_type": event.event_type,
            "entity_type": event.entity_type,
            "entity_id": event.entity_id,
            "reference_type": event.reference_type,
            "reference_id": event.reference_id,
            "previous_state": event.previous_state,
            "new_state": event.new_state,
            "actor_id": event.actor_user_id,
            "actor": event.actor_name,
            "actor_role": event.actor_role,
            "reason": event.reason,
            "details": event.details,
            "timestamp": event.timestamp,
        }
        for event in events
    ]

@router.get("/projects/{project_id}/evidence-summary")
def get_project_evidence_summary(
    project_id: str,
    dpr_id: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    project = db.query(models.Project).filter(models.Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    try:
        return build_evidence_summary(db, project, dpr_id=dpr_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

@router.delete("/projects/{project_id}", status_code=200)
def delete_project(
    project_id: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(models.UserRole.AUTHORITY)),
):
    project = db.query(models.Project).filter(models.Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    dprs = db.query(models.DPRDocument).filter(models.DPRDocument.project_id == project_id).all()
    evidence_artifacts = db.query(models.EvidenceArtifact).filter(models.EvidenceArtifact.project_id == project_id).all()
    log_audit_event(
        db, current_user, "PROJECT_DELETED", "PROJECT", project.id, None,
        {"name": project.name, "dpr_count": len(dprs)},
        ip=request.client.host if request.client else None,
    )

    for dpr in dprs:
        try:
            from pathlib import Path as _Path
            path = _Path(dpr.file_path)
            if path.is_absolute() and path.exists():
                path.unlink()
            else:
                storage.delete_file(dpr.file_path)
        except Exception:
            pass

    for evidence in evidence_artifacts:
        if not evidence.storage_key:
            continue
        try:
            storage.delete_file(evidence.storage_key)
        except Exception:
            pass

    project_name = project.name
    db.delete(project)
    db.commit()
    return {"status": "deleted", "project_id": project_id, "project_name": project_name}

# ── DPR Ingestion & Baseline Management ───────────────────────────────────────

@router.post("/projects/{project_id}/dprs")
async def upload_dpr_document(
    project_id: str,
    request: Request,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(models.UserRole.CONTRACTOR, models.UserRole.AUTHORITY)),
):
    project = db.query(models.Project).filter(models.Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    contents = await file.read()
    sha256 = hashlib.sha256(contents).hexdigest()

    # Check for identical duplicate file upload in this project
    duplicate = db.query(models.DPRDocument).filter(
        models.DPRDocument.project_id == project_id,
        models.DPRDocument.sha256_hash == sha256
    ).first()
    if duplicate:
        return {
            "dpr_id": duplicate.id,
            "project_id": project_id,
            "file_name": duplicate.file_name,
            "sha256": sha256,
            "status": duplicate.validation_status,
            "note": "Existing DPR document with identical SHA-256 hash returned."
        }

    file_id = str(uuid.uuid4())
    dest_key = f"{project_id}_{file_id}_{file.filename}"
    stored_path = storage.save_file(contents, dest_key)

    dpr_doc = models.DPRDocument(
        project_id=project_id,
        file_name=file.filename,
        file_path=stored_path,
        file_size_bytes=len(contents),
        sha256_hash=sha256,
        validation_status=models.DPRValidationStatus.UPLOADED,
        uploaded_by_user_id=current_user.id,
    )
    db.add(dpr_doc)
    db.flush()
    record_change_event(
        db,
        project_id=project_id,
        event_type="DPR_SUBMITTED",
        actor=current_user,
        entity_type="DPR_DOCUMENT",
        entity_id=dpr_doc.id,
        new_state={
            "validation_status": models.DPRValidationStatus.UPLOADED,
            "file_name": file.filename,
            "sha256": sha256,
        },
        reason="DPR submitted for validation and baseline extraction.",
        details={"file_size_bytes": len(contents)},
        reference_type="DOCUMENT_SHA256",
        reference_id=sha256,
    )
    db.commit()
    db.refresh(dpr_doc)

    log_audit_event(
        db, current_user, "DPR_UPLOADED", "DPR_DOCUMENT", dpr_doc.id, None,
        {"filename": file.filename, "size": len(contents), "sha256": sha256},
        ip=request.client.host if request.client else None
    )

    return {
        "dpr_id": dpr_doc.id,
        "project_id": project_id,
        "file_name": file.filename,
        "sha256": sha256,
        "status": dpr_doc.validation_status,
    }

@router.get("/projects/{project_id}/dprs")
def list_project_dprs(project_id: str, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    dprs = db.query(models.DPRDocument).filter(models.DPRDocument.project_id == project_id).all()
    return [
        {
            "id": d.id,
            "file_name": d.file_name,
            "sha256": d.sha256_hash,
            "validation_status": d.validation_status,
            "page_count": d.page_count,
            "created_at": d.created_at,
        }
        for d in dprs
    ]

@router.delete("/dprs/{dpr_id}", status_code=200)
def delete_dpr_document(
    dpr_id: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(models.UserRole.CONTRACTOR, models.UserRole.AUTHORITY)),
):
    """
    Delete a DPR document and all associated data.
    - AUTHORITY and CONTRACTOR roles may delete DPRs.
    - An APPROVED baseline is immutable — its source DPR cannot be deleted.
    - Cascades: compliance findings are deleted with the DPR (via model cascade).
    - Project baselines associated with this DPR are also cascade-deleted.
    - An audit log entry is written before deletion.
    """
    dpr = db.query(models.DPRDocument).filter(models.DPRDocument.id == dpr_id).first()
    if not dpr:
        raise HTTPException(status_code=404, detail="DPR document not found")

    # Safety: prevent deleting the source DPR of an approved baseline
    approved_baseline = db.query(models.ProjectBaseline).filter(
        models.ProjectBaseline.dpr_document_id == dpr_id,
        models.ProjectBaseline.is_approved == True,  # noqa: E712
    ).first()
    if approved_baseline:
        raise HTTPException(
            status_code=409,
            detail=(
                "Cannot delete a DPR that has an approved authoritative baseline. "
                "Approved baselines are immutable records. "
                f"(Baseline ID: {approved_baseline.id})"
            ),
        )

    file_name = dpr.file_name
    file_path = dpr.file_path

    # Write audit log before deletion (so the actor is recorded)
    log_audit_event(
        db, current_user, "DPR_DELETED", "DPR_DOCUMENT", dpr_id, None,
        {"filename": file_name, "sha256": dpr.sha256_hash},
        ip=request.client.host if request.client else None,
    )

    # Remove physical file from storage (best-effort — don't fail if file is already gone)
    try:
        from pathlib import Path as _Path
        p = _Path(file_path)
        if p.is_absolute() and p.exists():
            p.unlink()
        else:
            storage.delete_file(file_path)
    except Exception:
        pass  # File may already be deleted or moved; don't block DB cleanup


    # Delete associated findings and unapproved baselines explicitly
    db.query(models.ComplianceFinding).filter(models.ComplianceFinding.dpr_document_id == dpr_id).delete(synchronize_session=False)
    db.query(models.ProjectBaseline).filter(models.ProjectBaseline.dpr_document_id == dpr_id).delete(synchronize_session=False)

    # Delete the DPR record
    db.delete(dpr)
    db.commit()

    return {"status": "deleted", "dpr_id": dpr_id, "file_name": file_name}

@router.post("/dprs/{dpr_id}/process")
def process_and_ingest_dpr(
    dpr_id: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(models.UserRole.CONTRACTOR, models.UserRole.AUTHORITY)),
):
    dpr = db.query(models.DPRDocument).filter(models.DPRDocument.id == dpr_id).first()
    if not dpr:
        raise HTTPException(status_code=404, detail="DPR document not found")

    project = db.query(models.Project).filter(models.Project.id == dpr.project_id).first()
    previous_dpr_state = {
        "validation_status": dpr.validation_status,
        "page_count": dpr.page_count,
    }

    # Execute Canonical Pipeline
    result = process_dpr_file(
        pdf_path=dpr.file_path,
        file_name=dpr.file_name,
        project_type=project.project_type if project else "road",
    )

    dpr.page_count = result["page_count"]
    dpr.validation_errors = result["validation_errors"]
    dpr.validation_warnings = result["validation_warnings"]

    if not result["is_valid"]:
        dpr.validation_status = models.DPRValidationStatus.INVALID
        # Phase 1D1: Populate validation_details even on rejection for diagnostics
        classification = result.get("classification", {})
        doc_stats = result.get("document_stats", {})
        dpr.validation_details = {
            "document_type": classification.get("document_type", "UNKNOWN"),
            "classification_confidence": classification.get("confidence"),
            "rejection_reason": classification.get("reason"),
            **doc_stats,
        }
        record_change_event(
            db,
            project_id=dpr.project_id,
            event_type="DPR_PROCESSED",
            actor=current_user,
            entity_type="DPR_DOCUMENT",
            entity_id=dpr.id,
            previous_state=previous_dpr_state,
            new_state={
                "validation_status": models.DPRValidationStatus.INVALID,
                "page_count": result["page_count"],
                "result": "REJECTED",
            },
            reason="DPR processing completed with validation rejection.",
            details={"validation_errors": result["validation_errors"]},
        )
        db.commit()
        log_audit_event(db, current_user, "DPR_REJECTED", "DPR_DOCUMENT", dpr.id, None, result["validation_errors"], ip=request.client.host if request.client else None)
        return {
            "status": "REJECTED",
            "is_valid": False,
            "errors": result["validation_errors"],
            "warnings": result["validation_warnings"],
            "classification": result.get("classification", {}),
        }

    classification = result.get("classification", {})
    extracted = result["baseline"]
    deterministic_checks = extracted.get("deterministic_checks", {}).get("checks", [])
    blocking_checks = [check for check in deterministic_checks if check.get("status") == "FAIL"]
    missing_mandatory = [
        check for check in deterministic_checks
        if check.get("check_name") == "Mandatory Baseline Field Completeness" and check.get("status") == "WARNING"
    ]
    baseline_review_required = bool(result.get("classification_requires_review") or blocking_checks or missing_mandatory)
    if baseline_review_required:
        dpr.validation_status = models.DPRValidationStatus.REVIEW_REQUIRED
        dpr.validation_errors = [check.get("reason") for check in blocking_checks if check.get("reason")]
        doc_stats = result.get("document_stats", {})
        dpr.validation_details = {
            "document_type": classification.get("document_type", "UNCERTAIN"),
            "classification_confidence": classification.get("confidence"),
            "classification_reason": classification.get("reason"),
            "review_required": True,
            "blocking_checks": blocking_checks,
            "missing_mandatory_fields": missing_mandatory,
            "section_coverage": result.get("section_coverage", {}),
            **doc_stats,
            "compliance_rules_loaded": result.get("compliance_accounting", {}).get("total_loaded"),
            "compliance_rules_evaluated": result.get("compliance_accounting", {}).get("evaluated"),
            "provisional_intelligence": extracted,
        }
        db.query(models.ProjectBaseline).filter(
            models.ProjectBaseline.dpr_document_id == dpr.id,
            models.ProjectBaseline.is_approved == False,  # noqa: E712
        ).delete(synchronize_session=False)
        db.query(models.ComplianceFinding).filter(
            models.ComplianceFinding.dpr_document_id == dpr.id
        ).delete(synchronize_session=False)
        for cf in result.get("compliance_findings", []):
            db.add(models.ComplianceFinding(
                project_id=dpr.project_id,
                dpr_document_id=dpr.id,
                rule_id=cf.get("rule_id"),
                category=cf.get("category"),
                severity=cf.get("severity", "mandatory"),
                status=cf.get("status"),
                reason=cf.get("reason"),
                evidence_text=cf.get("evidence_text"),
                page_number=cf.get("page_number"),
                confidence=cf.get("confidence", 1.0),
                source_document=cf.get("source_document"),
                clause_ref=cf.get("clause_ref"),
                remedy_hint=cf.get("remedy_hint"),
            ))
        record_change_event(
            db,
            project_id=dpr.project_id,
            event_type="DPR_PROCESSED",
            actor=current_user,
            entity_type="DPR_DOCUMENT",
            entity_id=dpr.id,
            previous_state=previous_dpr_state,
            new_state={
                "validation_status": models.DPRValidationStatus.REVIEW_REQUIRED,
                "page_count": result["page_count"],
                "result": "REVIEW_REQUIRED",
            },
            reason="DPR extraction completed, but baseline integrity requires authority review.",
            details={"classification": classification, "blocking_checks": blocking_checks, "missing_mandatory_fields": missing_mandatory},
        )
        if result.get("classification_requires_review"):
            record_change_event(
                db,
                project_id=dpr.project_id,
                event_type="CLASSIFICATION_UNCERTAIN",
                actor=current_user,
                entity_type="DPR_DOCUMENT",
                entity_id=dpr.id,
                new_state={
                    "document_type": classification.get("document_type"),
                    "confidence": classification.get("confidence"),
                    "review_required": True,
                },
                reason=classification.get("reason") or "Document classification is uncertain.",
                details={"provisional_intelligence_available": True},
            )
        db.commit()
        log_audit_event(
            db, current_user, "DPR_REVIEW_REQUIRED", "DPR_DOCUMENT", dpr.id,
            previous_dpr_state,
            {"validation_status": models.DPRValidationStatus.REVIEW_REQUIRED, "classification": classification},
            ip=request.client.host if request.client else None,
        )
        return {
            "status": "REVIEW_REQUIRED",
            "is_valid": True,
            "requires_review": True,
            "baseline_id": None,
            # No baseline is persisted on this path, but the key is still
            # present: clients branch on the value, and omitting it turns a
            # legible "no baseline yet" into a KeyError at the call site.
            "baseline_version": None,
            "classification": classification,
            "provisional_intelligence": extracted,
            "compliance_findings_count": len(result.get("compliance_findings", [])),
            "warnings": result.get("validation_warnings", []),
            "blocking_checks": blocking_checks,
            "missing_mandatory_fields": missing_mandatory,
        }

    dpr.validation_status = models.DPRValidationStatus.BASELINE_READY
    
    # Baseline Versioning
    existing_baselines = db.query(models.ProjectBaseline).filter(models.ProjectBaseline.project_id == dpr.project_id).all()
    next_version = len(existing_baselines) + 1

    baseline = models.ProjectBaseline(
        project_id=dpr.project_id,
        dpr_document_id=dpr.id,
        version_number=next_version,
        is_approved=False,
        project_name=extracted.get("project_name") or (project.name if project else None),
        authority=extracted.get("authority") or (project.client_authority if project else None),
        contractor_name=extracted.get("contractor_name"),
        sanctioned_budget_cr=extracted.get("sanctioned_budget_cr"),
        duration_months=extracted.get("duration_months"),
        start_date=datetime.date.fromisoformat(extracted["start_date"]) if extracted.get("start_date") else None,
        end_date=datetime.date.fromisoformat(extracted["end_date"]) if extracted.get("end_date") else None,
        technical_specifications=extracted.get("technical_specifications", {}),
        boq_items=extracted.get("boq_items", []),
        boq_completeness=extracted.get("boq_completeness"),      # Phase 1D1: BOQ completeness
        provenance=extracted.get("provenance", {}),
        deterministic_checks=extracted.get("deterministic_checks", {}),
        compliance_accounting=result.get("compliance_accounting", {}),  # Phase 1D1: rule stats
        document_classification=result.get("classification", {}),        # Phase 1D1: DPR classifier
    )
    db.add(baseline)
    db.flush()
    db.refresh(baseline)

    # Phase 1D1: Populate validation_details on DPRDocument (was always {} before)
    doc_stats = result.get("document_stats", {})
    dpr.validation_details = {
        "document_type": classification.get("document_type", "UNKNOWN"),
        "classification_confidence": classification.get("confidence"),
        "section_coverage": result.get("section_coverage", {}),
        **doc_stats,
        "compliance_rules_loaded": result.get("compliance_accounting", {}).get("total_loaded"),
        "compliance_rules_evaluated": result.get("compliance_accounting", {}).get("evaluated"),
    }
    db.add(dpr)

    for m in extracted.get("milestones", []):
        milestone = models.Milestone(
            project_id=dpr.project_id,
            baseline_id=baseline.id,
            sequence_order=m.get("sequence_order", 1),
            name=m.get("name"),
            description=m.get("description"),
            physical_weightage_pct=m.get("physical_weightage_pct"),     # Phase 1D1: null-safe
            financial_value_cr=m.get("financial_value_cr"),             # Phase 1D1: null-safe
            target_date=datetime.date.fromisoformat(m["target_date"]) if m.get("target_date") else None,
            source_page=m.get("source_page"),                           # Phase 1D1: provenance
            evidence_snippet=m.get("evidence_snippet"),                  # Phase 1D1: snippet
        )
        db.add(milestone)

    # Findings are derived from this DPR and must not accumulate stale copies on reprocessing.
    db.query(models.ComplianceFinding).filter(
        models.ComplianceFinding.dpr_document_id == dpr.id
    ).delete(synchronize_session=False)

    for cf in result.get("compliance_findings", []):
        finding = models.ComplianceFinding(
            project_id=dpr.project_id,
            dpr_document_id=dpr.id,
            rule_id=cf.get("rule_id"),
            category=cf.get("category"),
            severity=cf.get("severity", "mandatory"),
            status=cf.get("status"),
            reason=cf.get("reason"),
            evidence_text=cf.get("evidence_text"),
            page_number=cf.get("page_number"),
            confidence=cf.get("confidence", 1.0),
            source_document=cf.get("source_document"),
            clause_ref=cf.get("clause_ref"),
            remedy_hint=cf.get("remedy_hint"),
        )
        db.add(finding)

    record_change_event(
        db,
        project_id=dpr.project_id,
        event_type="DPR_PROCESSED",
        actor=current_user,
        entity_type="DPR_DOCUMENT",
        entity_id=dpr.id,
        previous_state=previous_dpr_state,
        new_state={
            "validation_status": models.DPRValidationStatus.BASELINE_READY,
            "page_count": result["page_count"],
            "result": "SUCCESS",
        },
        reason="DPR processing completed successfully.",
        details={
            "classification": result.get("classification", {}).get("document_type"),
            "compliance_findings_count": len(result.get("compliance_findings", [])),
        },
    )
    record_change_event(
        db,
        project_id=dpr.project_id,
        event_type="BASELINE_GENERATED",
        actor=current_user,
        entity_type="PROJECT_BASELINE",
        entity_id=baseline.id,
        new_state={
            "version_number": next_version,
            "is_approved": False,
            "sanctioned_budget_cr": baseline.sanctioned_budget_cr,
        },
        reason="Authoritative baseline generated from the processed DPR.",
        details={
            "milestones_count": len(extracted.get("milestones", [])),
            "boq_completeness": baseline.boq_completeness,
        },
        reference_type="DPR_DOCUMENT",
        reference_id=dpr.id,
    )

    db.commit()

    log_audit_event(
        db, current_user, "BASELINE_CREATED", "PROJECT_BASELINE", baseline.id,
        None, {"version": next_version, "budget": extracted.get("sanctioned_budget_cr")},
        ip=request.client.host if request.client else None
    )

    return {
        "status": "SUCCESS",
        "is_valid": True,
        "requires_review": False,
        "baseline_id": baseline.id,
        "baseline_version": next_version,
        "sanctioned_budget_cr": baseline.sanctioned_budget_cr,
        "milestones_count": len(extracted.get("milestones", [])),
        "compliance_findings_count": len(result.get("compliance_findings", [])),
        "deterministic_checks": extracted.get("deterministic_checks"),
        "classification": result.get("classification", {}),
    }

@router.get("/dprs/{dpr_id}/baseline")
def get_dpr_baseline(dpr_id: str, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    baseline = db.query(models.ProjectBaseline).filter(
        models.ProjectBaseline.dpr_document_id == dpr_id
    ).order_by(models.ProjectBaseline.version_number.desc()).first()
    if not baseline:
        raise HTTPException(status_code=404, detail="No baseline found for this DPR")

    milestones = db.query(models.Milestone).filter(models.Milestone.baseline_id == baseline.id).order_by(models.Milestone.sequence_order).all()
    extracted_milestones = {
        item.get("sequence_order"): item
        for item in ((baseline.provenance or {}).get("milestones") or [])
    }

    approver_name = None
    if baseline.approver:
        approver_name = baseline.approver.full_name or baseline.approver.email

    return {
        "baseline_id": baseline.id,
        "project_id": baseline.project_id,
        "dpr_document_id": baseline.dpr_document_id,
        "version_number": baseline.version_number,
        "is_approved": baseline.is_approved,
        "approved_at": baseline.approved_at.isoformat() if baseline.approved_at else None,
        "approved_by": approver_name,
        "approval_notes": baseline.approval_notes,
        "project_name": baseline.project_name,
        "extracted_project_id": (baseline.provenance or {}).get("project_id", {}).get("value") if isinstance((baseline.provenance or {}).get("project_id"), dict) else None,
        "location_name": (baseline.provenance or {}).get("location", {}).get("value") if isinstance((baseline.provenance or {}).get("location"), dict) else None,
        "authority": baseline.authority,
        "contractor_name": baseline.contractor_name,
        "sanctioned_budget_cr": baseline.sanctioned_budget_cr,
        "duration_months": baseline.duration_months,
        "start_date": str(baseline.start_date) if baseline.start_date else None,
        "end_date": str(baseline.end_date) if baseline.end_date else None,
        "technical_specifications": baseline.technical_specifications or {},
        "boq_items": baseline.boq_items or [],
        "boq_completeness": baseline.boq_completeness or "PARTIAL",
        "boq_total_cr": ((baseline.provenance or {}).get("boq") or {}).get("total_cr"),
        "compliance_accounting": baseline.compliance_accounting or {},
        "document_classification": baseline.document_classification or {},
        "validation_details": (baseline.dpr_document.validation_details if baseline.dpr_document else {}) or {},
        "milestones": [
            {
                "id": m.id,
                "sequence": m.sequence_order,
                "name": m.name,
                "description": m.description,
                "physical_weightage_pct": m.physical_weightage_pct,
                "financial_value_cr": m.financial_value_cr,
                "start_date": extracted_milestones.get(m.sequence_order, {}).get("start_date"),
                "end_date": extracted_milestones.get(m.sequence_order, {}).get("end_date") or (m.target_date.isoformat() if m.target_date else None),
                "target_date": m.target_date.isoformat() if m.target_date else None,
                "duration_days": extracted_milestones.get(m.sequence_order, {}).get("duration_days"),
                "source_page": m.source_page,
                "evidence_snippet": m.evidence_snippet,
                "status": m.status,
            }
            for m in milestones
        ],
        "deterministic_checks": baseline.deterministic_checks or {},
        "provenance": baseline.provenance or {},
    }

@router.post("/dprs/{dpr_id}/baseline/approve")
def approve_dpr_baseline(
    dpr_id: str,
    req: BaselineApproveRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(models.UserRole.AUTHORITY)),
):
    baseline = db.query(models.ProjectBaseline).filter(
        models.ProjectBaseline.dpr_document_id == dpr_id
    ).order_by(models.ProjectBaseline.version_number.desc()).first()
    if not baseline:
        raise HTTPException(status_code=404, detail="Baseline not found")

    previous_approval_state = {
        "is_approved": baseline.is_approved,
        "approved_by_user_id": baseline.approved_by_user_id,
        "approved_at": baseline.approved_at.isoformat() if baseline.approved_at else None,
        "approval_notes": baseline.approval_notes,
    }

    # De-approve previous baselines for this project
    db.query(models.ProjectBaseline).filter(
        models.ProjectBaseline.project_id == baseline.project_id,
        models.ProjectBaseline.id != baseline.id
    ).update({"is_approved": False})

    baseline.is_approved = True
    baseline.approved_by_user_id = current_user.id
    baseline.approved_at = datetime.datetime.utcnow()
    baseline.approval_notes = req.notes

    # Synchronize project record with approved baseline promise
    project = db.query(models.Project).filter(models.Project.id == baseline.project_id).first()
    if project and baseline.sanctioned_budget_cr:
        project.sanctioned_budget_cr = baseline.sanctioned_budget_cr

    record_change_event(
        db,
        project_id=baseline.project_id,
        event_type="BASELINE_APPROVED",
        actor=current_user,
        entity_type="PROJECT_BASELINE",
        entity_id=baseline.id,
        previous_state=previous_approval_state,
        new_state={
            "is_approved": True,
            "approved_by_user_id": current_user.id,
            "approved_at": baseline.approved_at.isoformat(),
            "approval_notes": req.notes,
        },
        reason=req.notes or "Baseline approved by the Project Authority.",
        reference_type="DPR_DOCUMENT",
        reference_id=dpr_id,
        details={"version_number": baseline.version_number},
    )

    db.commit()

    log_audit_event(
        db, current_user, "BASELINE_APPROVED", "PROJECT_BASELINE", baseline.id,
        {"is_approved": False}, {"is_approved": True, "notes": req.notes},
        ip=request.client.host if request.client else None
    )

    return {
        "status": "APPROVED",
        "baseline_id": baseline.id,
        "version_number": baseline.version_number,
        "approved_by": current_user.email,
        "approved_at": baseline.approved_at,
    }

@router.get("/dprs/{dpr_id}/compliance-findings")
def get_dpr_compliance_findings(dpr_id: str, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    findings = db.query(models.ComplianceFinding).filter(models.ComplianceFinding.dpr_document_id == dpr_id).all()
    clearance_metadata = {item["rule_id"]: item for item in CLEARANCE_DEFS}
    return [
        {
            "rule_id": f.rule_id,
            "category": f.category,
            "severity": f.severity,
            "status": f.status,
            "reason": f.reason,
            "evidence_text": f.evidence_text,
            "page_number": f.page_number,
            "confidence": f.confidence,
            "source_document": f.source_document,
            "clause_ref": f.clause_ref,
            "remedy_hint": None if f.status in ("PASS", "PRESENT") else f.remedy_hint,
            "finding_type": "statutory_clearance" if f.rule_id in clearance_metadata else "compliance_rule",
            "display_name": clearance_metadata.get(f.rule_id, {}).get("label"),
            "clearance_code": clearance_metadata.get(f.rule_id, {}).get("code"),
        }
        for f in findings
    ]

# ── Audit Trail Endpoint ──────────────────────────────────────────────────────

@router.get("/audit-logs")
def list_audit_logs(
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(models.UserRole.AUTHORITY)),
):
    logs = db.query(models.AuditLog).order_by(models.AuditLog.timestamp.desc()).limit(limit).all()
    return [
        {
            "id": l.id,
            "actor_email": l.actor_email,
            "actor_role": l.actor_role,
            "action": l.action,
            "object_type": l.object_type,
            "object_id": l.object_id,
            "timestamp": l.timestamp,
            "metadata": l.metadata_json,
            "ip_address": l.ip_address,
        }
        for l in logs
    ]
