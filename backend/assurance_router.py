"""Canonical Atlas execution-assurance workflow APIs."""

from __future__ import annotations

import datetime
import hashlib
import json
import math
import os
import re
import uuid
from io import BytesIO
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.encoders import jsonable_encoder
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

import models
from auth import get_current_user, require_role
from change_events import record_change_event
from database import get_db
from storage_service import get_storage_service
from satellite_evidence import active_satellite_observation
from forensics import analyze_image_forensics
from ppe_analysis import analyze_ppe_image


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


class CycleCloseRequest(BaseModel):
    reason: str = Field(min_length=3)


def _cycle_or_404(db: Session, cycle_id: str) -> models.AssuranceCycle:
    cycle = db.query(models.AssuranceCycle).filter(models.AssuranceCycle.id == cycle_id).first()
    if not cycle:
        raise HTTPException(status_code=404, detail="Assurance cycle not found")
    return cycle


def _registry_entry(project_id: str) -> dict:
    """
    Registry entry for a project, tolerating the `PRJ-` id prefix.

    The canonical SQL ids carry a `PRJ-` prefix ("PRJ-CMRL-P2-C4") while the
    satellite registry keys them without it ("CMRL-P2-C4"). An exact-match
    lookup therefore never fired, so a project whose bbox was NULL could not be
    rescued from the registry and failed with "requires a four-value project
    bbox" even though the geometry was configured.
    """
    try:
        from satellite import PROJECTS
        registry = dict(PROJECTS)
    except Exception:
        return {}
    if project_id in registry:
        return registry[project_id] or {}
    stripped = project_id[4:] if project_id.startswith("PRJ-") else f"PRJ-{project_id}"
    return registry.get(stripped) or {}


# Sentinel-2 carries no imagery before this; a baseline earlier than the
# archive is as unusable as one in the future, and fails the same way.
SENTINEL2_ARCHIVE_START = datetime.date(2015, 6, 23)


def _resolve_satellite_baseline_date(project: models.Project):
    """
    Pick the first baseline-date candidate that could have imagery behind it.

    Ordered most authoritative first. The curated registry outranks the
    approved baseline's start_date deliberately: that field is whatever the DPR
    extractor found in the document — unverified regex output — and DPRs
    routinely state future commencement dates. Preferring it fed the engine a
    2027 baseline, which the guard then rejected.

    Returns (date, source, rejected). Implausible candidates are skipped rather
    than accepted; the future-date guard itself is unchanged.
    """
    today = datetime.date.today()
    rejected: list[str] = []

    registry_raw = _registry_entry(project.id).get("baseline_date")
    registry_date = None
    if registry_raw:
        try:
            registry_date = datetime.date.fromisoformat(str(registry_raw)[:10])
        except ValueError:
            registry_date = None

    approved_start = next(
        (bl.start_date for bl in (getattr(project, "baselines", None) or [])
         if bl.is_approved and bl.start_date),
        None,
    )

    for source, value in (
        ("project.planned_start_date", project.planned_start_date),
        ("projects_registry.baseline_date", registry_date),
        ("approved_baseline.start_date (DPR-extracted)", approved_start),
    ):
        if value is None:
            continue
        if isinstance(value, datetime.datetime):
            value = value.date()
        if value > today:
            rejected.append(f"{source}={value.isoformat()} is in the future")
            continue
        if value < SENTINEL2_ARCHIVE_START:
            rejected.append(f"{source}={value.isoformat()} predates the Sentinel-2 archive")
            continue
        return value, source, rejected

    return None, None, rejected


def _canonical_satellite_config(project: models.Project, db: Optional[Session] = None) -> dict:
    bbox = project.bbox
    if not isinstance(bbox, list) or len(bbox) != 4:
        try:
            reg = _registry_entry(project.id)
            if isinstance(reg.get("bbox"), list) and len(reg["bbox"]) == 4:
                bbox = reg["bbox"]
                project.bbox = bbox
                if project.latitude is None or project.longitude is None:
                    loc = reg.get("location") or []
                    if len(loc) == 2:
                        project.latitude, project.longitude = float(loc[0]), float(loc[1])
                if not project.planned_start_date and reg.get("baseline_date"):
                    project.planned_start_date = datetime.date.fromisoformat(reg["baseline_date"])
                if db:
                    db.add(project)
                    db.commit()
                    db.refresh(project)
        except Exception:
            pass

    # Logged at the validation boundary so the value actually being validated is
    # visible in the server log, rather than inferred from the DB or the registry.
    print(
        f"[satellite] bbox validation | project_id={project.id!r} "
        f"project.bbox={project.bbox!r} resolved_bbox={bbox!r} "
        f"registry_entry={'yes' if _registry_entry(project.id) else 'no'}",
        flush=True,
    )

    if not isinstance(bbox, list) or len(bbox) != 4:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Satellite verification requires a four-value project bbox. "
                f"project.bbox={project.bbox!r}; no usable geometry found in the project record "
                f"or the satellite registry for id {project.id!r}."
            ),
        )
    try:
        min_lon, min_lat, max_lon, max_lat = [float(value) for value in bbox]
    except (TypeError, ValueError):
        raise HTTPException(status_code=409, detail="Project bbox must contain numeric coordinates")
    if not all(math.isfinite(value) for value in (min_lon, min_lat, max_lon, max_lat)):
        raise HTTPException(status_code=409, detail="Project bbox coordinates must be finite")
    if not (-180 <= min_lon < max_lon <= 180 and -90 <= min_lat < max_lat <= 90):
        raise HTTPException(status_code=409, detail="Project bbox is outside valid longitude/latitude bounds or has invalid ordering")

    baseline_date, baseline_date_source, rejected = _resolve_satellite_baseline_date(project)

    if baseline_date is None:
        if rejected:
            raise HTTPException(
                status_code=409,
                detail=("No usable satellite baseline date. Rejected: " + "; ".join(rejected)
                        + f". A baseline date must fall between {SENTINEL2_ARCHIVE_START.isoformat()} and today."),
            )
        raise HTTPException(status_code=409, detail="Satellite verification requires planned_start_date")

    # Only a validated date is written back. Committing an unvalidated candidate
    # before the guard ran is what poisoned project rows: the future date was
    # persisted and then rejected, so every later attempt read it straight back.
    if not project.planned_start_date and db:
        project.planned_start_date = baseline_date
        db.add(project)
        db.commit()
        db.refresh(project)
    if project.planned_end_date and project.planned_end_date < baseline_date:
        raise HTTPException(status_code=409, detail="Project planned_end_date cannot precede planned_start_date")
    return {
        "id": project.id,
        "name": project.name,
        "contractor": project.contractor.company_name if project.contractor else "",
        "location": [project.latitude, project.longitude] if project.latitude is not None and project.longitude is not None else [],
        "bbox": [min_lon, min_lat, max_lon, max_lat],
        "baseline_date": baseline_date.isoformat(),
        "started": baseline_date.isoformat(),
        "baseline_date_source": baseline_date_source,
        "baseline_date_rejected": rejected,
    }


def _scene_acquisition_datetime(value: Optional[str]) -> Optional[datetime.datetime]:
    """Parse a provider scene date into captured_at, or None if unparseable."""
    if not value:
        return None
    try:
        return datetime.datetime.fromisoformat(str(value).replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        try:
            return datetime.datetime.combine(datetime.date.fromisoformat(str(value)), datetime.time.min)
        except ValueError:
            return None


def _validate_satellite_payload(payload: dict, project_id: str, bbox: list[float], stac_url: str, collection: str) -> None:
    required = (
        "data_source",
        "baseline_scene_id",
        "current_scene_id",
        "baseline_date",
        "current_date",
    )
    missing = [field for field in required if not payload.get(field)]
    if missing:
        raise HTTPException(status_code=502, detail=f"Satellite provider result is missing provenance: {', '.join(missing)}")
    source = str(payload["data_source"])
    if source != "Sentinel-2 L2A via element84 earth-search STAC" or payload.get("stac_url") != stac_url or payload.get("collection") != collection:
        raise HTTPException(status_code=502, detail="Satellite provider result is not from a production data source")
    if payload.get("id") != project_id:
        raise HTTPException(status_code=409, detail="Satellite output is not valid for this project")
    try:
        observed = float(payload["satellite_actual_pct"])
        payload_bbox = [float(value) for value in payload["bbox"]]
    except (KeyError, TypeError, ValueError):
        raise HTTPException(status_code=502, detail="Satellite provider result contains invalid observation data")
    if not math.isfinite(observed) or not 0 <= observed <= 100:
        raise HTTPException(status_code=502, detail="Satellite provider result contains an invalid observed percentage")
    if payload.get("confidence") is not None:
        try:
            confidence = float(payload["confidence"])
        except (TypeError, ValueError):
            raise HTTPException(status_code=502, detail="Satellite provider result contains invalid confidence")
        if not math.isfinite(confidence) or not 0 <= confidence <= 1:
            raise HTTPException(status_code=502, detail="Satellite provider result contains invalid confidence")
    if payload_bbox != bbox:
        raise HTTPException(status_code=409, detail="Satellite output AOI does not match the canonical project")
    if not _scene_acquisition_datetime(payload.get("baseline_acquired_at") or payload.get("baseline_date")):
        raise HTTPException(status_code=502, detail="Satellite provider result contains an invalid baseline acquisition date")
    if not _scene_acquisition_datetime(payload.get("current_acquired_at") or payload.get("current_date")):
        raise HTTPException(status_code=502, detail="Satellite provider result contains an invalid current acquisition date")
    baseline_acquired = _scene_acquisition_datetime(payload.get("baseline_acquired_at") or payload.get("baseline_date"))
    current_acquired = _scene_acquisition_datetime(payload.get("current_acquired_at") or payload.get("current_date"))
    if baseline_acquired and current_acquired and baseline_acquired > current_acquired:
        raise HTTPException(status_code=502, detail="Satellite baseline acquisition cannot follow the current acquisition")


def _snapshot_satellite_images(payload: dict, project_id: str, cycle_id: str, artifact_id: str, asset_namespace: str) -> None:
    images = payload.get("images")
    if not isinstance(images, dict):
        return
    allowed = {
        "rgb_baseline": "rgb_baseline",
        "rgb_current": "rgb_current",
        "ndvi_baseline": "ndvi_baseline",
        "ndvi_current": "ndvi_current",
        "landcover_baseline": "landcover_baseline",
        "landcover_current": "landcover_current",
        "transitions": "transitions",
    }
    cache_root = (Path(__file__).parent / "satellite_cache").resolve()
    saved_keys: list[str] = []
    staged_paths: list[Path] = []
    persisted: dict[str, str] = {}
    try:
        for label, url in images.items():
            if label not in allowed or not isinstance(url, str):
                raise ValueError(f"unexpected satellite image entry: {label}")
            expected_name = f"{asset_namespace}_{allowed[label]}.png"
            if url != f"/sat/{expected_name}":
                raise ValueError(f"satellite image URL does not match this observation: {label}")
            source = (cache_root / expected_name).resolve()
            if source.parent != cache_root or not source.is_file():
                raise FileNotFoundError(f"generated satellite image is missing: {label}")
            staged_paths.append(source)
            destination = f"evidence/{project_id}/{cycle_id}/{artifact_id}_satellite_{label}.png"
            storage.save_file(source.read_bytes(), destination)
            saved_keys.append(destination)
            persisted[label] = storage.generate_access_url(destination)
    except Exception as exc:
        for key in saved_keys:
            storage.delete_file(key)
        raise HTTPException(status_code=502, detail=f"Satellite imagery could not be persisted: {exc}") from exc
    finally:
        for path in staged_paths:
            path.unlink(missing_ok=True)
    payload["images"] = persisted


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
        "source": item.source,
        "location": item.location,
        "observation": item.observation or {},
        "confidence": item.confidence,
        "integrity_status": item.integrity_status,
        "provenance": item.provenance or {},
        "analysis_status": item.analysis_status,
        "analysis_error": item.analysis_error,
    }


def _analyze_canonical_evidence(
    db: Session,
    cycle: models.AssuranceCycle,
    item: models.EvidenceArtifact,
    stored_path: str,
    triggered_by: models.User,
) -> None:
    observation = dict(item.observation or {})
    failures = []
    analyses_run = 0
    path = Path(stored_path)
    if not path.exists():
        item.analysis_status = "FAILED"
        item.analysis_error = "Stored evidence is not locally accessible for analysis"
        return

    if item.evidence_type == "SAFETY_PHOTO":
        analyses_run += 1
        try:
            ppe, annotated = analyze_ppe_image(str(path))
            annotated_key = f"evidence/{cycle.project_id}/{cycle.id}/{item.id}_ppe_annotated.jpg"
            storage.save_file(annotated, annotated_key)
            ppe["annotated_image_url"] = storage.generate_access_url(annotated_key)
            observation["ppe"] = ppe
            item.confidence = ppe.get("confidence")
            record_change_event(
                db,
                project_id=cycle.project_id,
                event_type="PPE_ANALYSIS_COMPLETED",
                actor=None,
                entity_type="EVIDENCE_ARTIFACT",
                entity_id=item.id,
                new_state={"analysis_status": "COMPLETED", "violation_detected": ppe["violation_detected"], "violations": ppe["violations"]},
                reason="PPE/site-safety analysis completed using the existing computer-vision engine.",
                reference_type="ASSURANCE_CYCLE",
                reference_id=cycle.id,
                details={"evidence_ids": [item.id], "triggered_by_user_id": triggered_by.id},
            )
        except Exception as exc:
            failures.append(f"PPE analysis failed: {exc}")
            record_change_event(
                db,
                project_id=cycle.project_id,
                event_type="PPE_ANALYSIS_FAILED",
                actor=None,
                entity_type="EVIDENCE_ARTIFACT",
                entity_id=item.id,
                new_state={"analysis_status": "FAILED"},
                reason=str(exc),
                reference_type="ASSURANCE_CYCLE",
                reference_id=cycle.id,
                details={"evidence_ids": [item.id], "triggered_by_user_id": triggered_by.id},
            )

    if (item.media_type or "").startswith("image/"):
        analyses_run += 1
        try:
            forensic = analyze_image_forensics(str(path))
            ela_buffer = BytesIO()
            forensic["ela_image"].save(ela_buffer, format="JPEG")
            ela_key = f"evidence/{cycle.project_id}/{cycle.id}/{item.id}_ela.jpg"
            storage.save_file(ela_buffer.getvalue(), ela_key)
            result = {
                "analysis_type": "IMAGE_INTEGRITY",
                "tampering_detected": forensic["tampering_detected"],
                "tampering_score": forensic["tampering_score"],
                "stats": forensic["stats"],
                "ela_image_url": storage.generate_access_url(ela_key),
                "method": "JPEG Error Level Analysis",
            }
            observation["forensics"] = result
            item.integrity_status = "TAMPERING_DETECTED" if forensic["tampering_detected"] else "VERIFIED"
            record_change_event(
                db,
                project_id=cycle.project_id,
                event_type="FORENSIC_ANALYSIS_COMPLETED",
                actor=None,
                entity_type="EVIDENCE_ARTIFACT",
                entity_id=item.id,
                new_state={"analysis_status": "COMPLETED", "integrity_status": item.integrity_status, "tampering_score": forensic["tampering_score"]},
                reason="Image-integrity analysis completed using the existing forensic engine.",
                reference_type="ASSURANCE_CYCLE",
                reference_id=cycle.id,
                details={"evidence_ids": [item.id], "triggered_by_user_id": triggered_by.id},
            )
        except Exception as exc:
            failures.append(f"Forensic analysis failed: {exc}")
            item.integrity_status = "ANALYSIS_FAILED"
            record_change_event(
                db,
                project_id=cycle.project_id,
                event_type="FORENSIC_ANALYSIS_FAILED",
                actor=None,
                entity_type="EVIDENCE_ARTIFACT",
                entity_id=item.id,
                new_state={"analysis_status": "FAILED", "integrity_status": item.integrity_status},
                reason=str(exc),
                reference_type="ASSURANCE_CYCLE",
                reference_id=cycle.id,
                details={"evidence_ids": [item.id], "triggered_by_user_id": triggered_by.id},
            )

    item.observation = observation
    item.analysis_status = "FAILED" if failures else ("COMPLETED" if analyses_run else "NOT_APPLICABLE")
    item.analysis_error = "; ".join(failures) or None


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


def _serialize_corroboration(item: models.CorroborationResult) -> dict:
    return {
        "id": item.id,
        "cycle_id": item.cycle_id,
        "verification_id": item.verification_id,
        "status": item.status,
        "source_evidence_ids": item.source_evidence_ids or [],
        "source_types": item.source_types or [],
        "confidence": item.confidence,
        "summary": item.summary,
        "created_at": item.created_at,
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
            "corroboration": _serialize_corroboration(cycle.corroborations[-1]) if cycle.corroborations else None,
            "findings": [_serialize_finding(item) for item in cycle.findings],
            "report": {
                "id": cycle.reports[-1].id,
                "generated_at": cycle.reports[-1].generated_at,
                "json_url": f"/api/v1/assurance-cycles/{cycle.id}/report?format=json",
                "html_url": f"/api/v1/assurance-cycles/{cycle.id}/report?format=html",
            } if cycle.reports else None,
        })
    return payload


def _canonical_report(cycle: models.AssuranceCycle) -> dict:
    from report_generator import generate_assurance_report

    baseline = cycle.baseline
    satellite = active_satellite_observation(cycle.evidence)
    safety = [item.observation.get("ppe") for item in cycle.evidence if item.observation and item.observation.get("ppe")]
    verification = cycle.verifications[-1] if cycle.verifications else None
    corroboration = cycle.corroborations[-1] if cycle.corroborations else None
    target_cycle = {
        "cycle_id": cycle.id,
        "project_id": cycle.project_id,
        "timestamp": cycle.started_at.isoformat() + "Z",
        "created_at": cycle.started_at.isoformat() + "Z",
        "satellite": satellite.metadata_json if satellite else {},
        "dpr": {
            "snapshot": {
                "file_name": baseline.dpr_document.file_name,
                "sha256": baseline.dpr_document.sha256_hash,
                "uploaded_at": baseline.dpr_document.created_at.isoformat() + "Z",
                "source_files": [baseline.dpr_document.file_name],
                "truncated": False,
                "original_character_count": (baseline.dpr_document.validation_details or {}).get("total_chars", 0),
            },
            "analysis": {
                "risk_score": (baseline.deterministic_checks or {}).get("risk_score", {}).get("total_risk_score", 0),
                "verdict": (baseline.deterministic_checks or {}).get("risk_score", {}).get("risk_level", "NOT_CHECKED"),
                "budget_cr": baseline.sanctioned_budget_cr or 0.0,
                "time_gap_months": baseline.duration_months or 0.0,
                "investigations": [],
                "findings": [finding.summary for finding in cycle.findings],
            },
        },
        "ncri": {"ppe_observations": safety},
        "context": {},
        "cross_evidence": [{
            "rule_id": "CANONICAL_CORROBORATION",
            "title": corroboration.status,
            "summary": corroboration.summary,
            "severity": cycle.findings[-1].severity if cycle.findings else "INFORMATIONAL",
            "confidence": "HIGH" if corroboration.confidence >= 0.8 else "MEDIUM" if corroboration.confidence >= 0.5 else "LOW",
            "triggered_by": [{"module": source, "signal": corroboration.status} for source in corroboration.source_types],
            "recommendations": [],
        }] if corroboration else [],
        "unified_risk": {},
        "governance": {
            "status": cycle.status,
            "actions": [{
                "action_type": decision.decision,
                "performed_by": decision.actor.full_name if decision.actor else "Unknown",
                "performed_at": decision.created_at.isoformat() + "Z",
                "reason": decision.reason,
                "notes": "",
            } for decision in cycle.decisions],
        },
        "assurance_status": cycle.status,
    }
    report = generate_assurance_report(
        cycle.project_id,
        cycle.id,
        project_record={
            "id": cycle.project.id,
            "name": cycle.project.name,
            "contractor": cycle.project.contractor.company_name if cycle.project.contractor else "",
            "location": [cycle.project.latitude, cycle.project.longitude] if cycle.project.latitude is not None and cycle.project.longitude is not None else [0.0, 0.0],
        },
        target_cycle=target_cycle,
    )
    report["canonical_workflow"] = {
        "cycle": _serialize_cycle(cycle),
        "claim": _serialize_claim(cycle.claims[0]) if cycle.claims else None,
        "evidence": [_serialize_evidence(item) for item in cycle.evidence],
        "verification": _serialize_verification(verification) if verification else None,
        "corroboration": _serialize_corroboration(corroboration) if corroboration else None,
        "findings": [_serialize_finding(item) for item in cycle.findings],
    }
    return report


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


def _resolve_milestone_for_baseline(
    db: Session, baseline_id: str, identifier: Optional[str]
) -> Optional[models.Milestone]:
    """
    Resolve a milestone belonging to the given baseline by:
      1. Canonical primary key ID (models.Milestone.id)
      2. Sequence order (numeric or string digits, e.g. 5, "5", "05")
      3. Exact or case-insensitive name (e.g. "Milestone 05", "Milestone 5")
    Returns the canonical models.Milestone if it belongs to baseline_id, else None.
    """
    if not identifier or not str(identifier).strip():
        return None
    raw = str(identifier).strip()

    # 1. Primary key match on this baseline
    m = db.query(models.Milestone).filter(
        models.Milestone.baseline_id == baseline_id,
        models.Milestone.id == raw,
    ).first()
    if m:
        return m

    # 2. Sequence order match (e.g. "5", "05")
    if raw.isdigit():
        seq_num = int(raw)
        m = db.query(models.Milestone).filter(
            models.Milestone.baseline_id == baseline_id,
            models.Milestone.sequence_order == seq_num,
        ).first()
        if m:
            return m

    # 3. Exact or case-insensitive name match
    m = db.query(models.Milestone).filter(
        models.Milestone.baseline_id == baseline_id,
        func.lower(models.Milestone.name) == raw.lower(),
    ).first()
    if m:
        return m

    # 4. Pattern match e.g. "Milestone 05" vs sequence 5
    seq_match = re.search(r'(?:milestone|stage)\s*(\d+)', raw, re.IGNORECASE)
    if seq_match:
        seq_num = int(seq_match.group(1))
        m = db.query(models.Milestone).filter(
            models.Milestone.baseline_id == baseline_id,
            models.Milestone.sequence_order == seq_num,
        ).first()
        if m:
            return m

    return None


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

    resolved_milestone_id: Optional[str] = None
    if request.milestone_id:
        milestone = _resolve_milestone_for_baseline(db, cycle.baseline_id, request.milestone_id)
        if not milestone:
            raise HTTPException(status_code=404, detail="Milestone does not belong to the cycle baseline")
        resolved_milestone_id = milestone.id

    resolved_completed_ids: list[str] = []
    if request.completed_milestone_ids:
        for mid in request.completed_milestone_ids:
            m = _resolve_milestone_for_baseline(db, cycle.baseline_id, mid)
            if not m:
                raise HTTPException(status_code=404, detail="Milestone does not belong to the cycle baseline")
            if m.id not in resolved_completed_ids:
                resolved_completed_ids.append(m.id)
    elif resolved_milestone_id:
        resolved_completed_ids = [resolved_milestone_id]

    claim = models.ProgressClaim(
        project_id=cycle.project_id,
        cycle_id=cycle.id,
        milestone_id=resolved_milestone_id,
        claimed_progress_pct=request.claimed_progress_pct,
        completed_milestone_ids=resolved_completed_ids,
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
    stored_path = storage.save_file(contents, key)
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
        source=current_user.role,
        location={"latitude": cycle.project.latitude, "longitude": cycle.project.longitude} if cycle.project.latitude is not None and cycle.project.longitude is not None else None,
        observation={"observed_progress_pct": observed_progress_pct} if observed_progress_pct is not None else {},
        integrity_status="NOT_ASSESSED",
        provenance={"sha256": sha256, "submitted_by_user_id": current_user.id, "assurance_cycle_id": cycle.id},
        analysis_status="PENDING",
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
    _analyze_canonical_evidence(db, cycle, item, stored_path, current_user)
    db.commit()
    db.refresh(item)
    return _serialize_evidence(item)


@router.post("/assurance-cycles/{cycle_id}/evidence/satellite")
def import_satellite_evidence(
    cycle_id: str,
    refresh: bool = False,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(models.UserRole.INSPECTOR, models.UserRole.AUTHORITY)),
):
    cycle = _cycle_or_404(db, cycle_id)
    if cycle.status == "CLOSED":
        raise HTTPException(status_code=409, detail="Cannot add satellite evidence to a closed cycle")
    existing = active_satellite_observation(cycle.evidence)
    if existing and not refresh:
        return _serialize_evidence(existing)
    project = cycle.project
    config = _canonical_satellite_config(project, db=db)
    artifact_id = str(uuid.uuid4())
    config["asset_namespace"] = artifact_id
    from satellite import COLLECTION, STAC_URL, analyze_project, compare_reported_progress
    try:
        payload = analyze_project(project.id, run_ml=False, project_config=config, persist_cache=False)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Satellite verification failed: {exc}") from exc
    if payload.get("error"):
        raise HTTPException(status_code=502, detail=payload["error"])
    _validate_satellite_payload(payload, cycle.project_id, config["bbox"], STAC_URL, COLLECTION)
    claim = max(cycle.claims, key=lambda item: item.submitted_at) if cycle.claims else None
    if claim:
        payload.update(compare_reported_progress(
            claim.claimed_progress_pct,
            payload.get("satellite_actual_pct"),
            high_confidence=bool(payload.get("high_confidence_observation")),
        ))
        payload["claim_id"] = claim.id
    observation_mode = "LIVE_REFRESH" if existing else "LIVE"
    _snapshot_satellite_images(payload, project.id, cycle.id, artifact_id, config["asset_namespace"])
    item = models.EvidenceArtifact(
        id=artifact_id,
        project_id=cycle.project_id,
        cycle_id=cycle.id,
        claim_id=claim.id if claim else None,
        evidence_type="SATELLITE_OBSERVATION",
        description=payload.get("evidence"),
        observed_progress_pct=float(payload["satellite_actual_pct"]),
        # When the imagery was actually acquired — distinct from created_at,
        # which is when Atlas ran the analysis. Left null if the provider did
        # not report a scene date; never substituted with "now".
        captured_at=_scene_acquisition_datetime(payload.get("current_acquired_at") or payload.get("current_date")),
        actor_type="SYSTEM",
        metadata_json={**payload, "observation_mode": observation_mode},
        source="SATELLITE",
        location={"bbox": payload.get("bbox")},
        observation={
            "observed_progress_pct": float(payload["satellite_actual_pct"]),
            "status": payload.get("status"),
            "discrepancy_pct": payload.get("discrepancy_pct"),
        },
        confidence=payload.get("confidence"),
        integrity_status="VERIFIED",
        provenance={
            "project_id": project.id,
            "assurance_cycle_id": cycle.id,
            "bbox": config["bbox"],
            "configured_baseline_date": config["baseline_date"],
            "baseline_date_source": config.get("baseline_date_source"),
            "baseline_date_rejected": config.get("baseline_date_rejected") or [],
            "baseline_observation_date": payload.get("baseline_date"),
            "current_observation_date": payload.get("current_date"),
            "baseline_acquired_at": payload.get("baseline_acquired_at"),
            "current_acquired_at": payload.get("current_acquired_at"),
            "baseline_scene_id": payload.get("baseline_scene_id"),
            "current_scene_id": payload.get("current_scene_id"),
            "data_source": payload.get("data_source"),
            "stac_url": payload.get("stac_url"),
            "collection": payload.get("collection"),
            "provider_collection_status": "COLLECTED",
            "method": payload.get("method"),
            "scanned_at": payload.get("scanned_at"),
            "observation_mode": observation_mode,
        },
        analysis_status="COMPLETED",
    )
    previous_status = cycle.status
    cycle.status = "EVIDENCE_ADDED"
    db.add(item)
    db.flush()
    record_change_event(
        db,
        project_id=cycle.project_id,
        event_type="SATELLITE_OBSERVATION_ADDED",
        actor=None,
        entity_type="EVIDENCE_ARTIFACT",
        entity_id=item.id,
        previous_state={"cycle_status": previous_status},
        new_state={"cycle_status": cycle.status, "evidence_type": item.evidence_type, "observed_progress_pct": item.observed_progress_pct},
        reason=f"{observation_mode.title()} satellite observation added as independent execution evidence.",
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
    if cycle.status == "CLOSED":
        raise HTTPException(status_code=409, detail="Cannot verify a closed cycle")
    if not cycle.claims:
        raise HTTPException(status_code=409, detail="A contractor progress claim is required before verification")
    claim = cycle.claims[0]
    verification = claim.verifications[-1] if claim.verifications else None
    existing_finding = verification.finding if verification else None
    reverification_allowed = bool(existing_finding and existing_finding.status == "EVIDENCE_REQUESTED" and cycle.status == "EVIDENCE_ADDED")
    if verification and not reverification_allowed:
        raise HTTPException(status_code=409, detail="Re-verification is allowed only after an authority evidence request and new evidence")
    field_observations = sorted(
        (item for item in cycle.evidence if item.observed_progress_pct is not None and item.evidence_type == "FIELD_PROGRESS"),
        key=lambda item: (item.created_at, item.id),
    )
    active_satellite = active_satellite_observation(cycle.evidence)
    observations = list(field_observations)
    if active_satellite and active_satellite.observed_progress_pct is not None:
        observations.append(active_satellite)
    observation_ids = [item.id for item in observations]
    evidence_ids = observation_ids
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
        status = "INSUFFICIENT_EVIDENCE"
        confidence = 0.0
        summary = "Verification has insufficient evidence because no structured field or satellite progress observation is available."
    previous_verification_state = None
    if verification:
        previous_verification_state = jsonable_encoder(_serialize_verification(verification))
        verification.status = status
        verification.claimed_progress_pct = claim.claimed_progress_pct
        verification.observed_progress_pct = observed
        verification.variance_pct = variance
        verification.threshold_pct = VARIANCE_THRESHOLD_PCT
        verification.confidence = confidence
        verification.summary = summary
        verification.evidence_ids = evidence_ids
        verification.completed_at = datetime.datetime.utcnow()
    else:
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
        previous_state={"cycle_status": previous_status, "verification": previous_verification_state},
        new_state={"cycle_status": cycle.status, "verification_status": status, "variance_pct": variance},
        reason=summary,
        reference_type="PROGRESS_CLAIM",
        reference_id=claim.id,
        details={"evidence_ids": evidence_ids, "triggered_by_user_id": current_user.id},
    )
    source_types = sorted({item.evidence_type for item in observations})
    field_values = [item.observed_progress_pct for item in observations if item.evidence_type == "FIELD_PROGRESS"]
    satellite_value = active_satellite.observed_progress_pct if active_satellite and active_satellite.observed_progress_pct is not None else None
    if len(source_types) < 2:
        corroboration_status = "INSUFFICIENT_EVIDENCE"
        corroboration_confidence = 0.0 if not source_types else 0.4
        corroboration_summary = "Fewer than two independent observation sources are available for corroboration."
    elif field_values and satellite_value is not None and abs(field_values[-1] - satellite_value) > CORROBORATION_TOLERANCE_PCT:
        corroboration_status = "INCONCLUSIVE"
        corroboration_confidence = 0.5
        corroboration_summary = "Independent field and satellite observations materially disagree."
    elif status == "REVIEW_REQUIRED":
        corroboration_status = "CORROBORATED_CONCERN"
        corroboration_confidence = confidence
        corroboration_summary = "Independent field and satellite observations agree that claimed progress is materially ahead of observed progress."
    elif status == "ALIGNED":
        corroboration_status = "CLEAR"
        corroboration_confidence = confidence
        corroboration_summary = "Independent observations agree with the contractor claim within the configured tolerance."
    else:
        corroboration_status = "INCONCLUSIVE"
        corroboration_confidence = confidence
        corroboration_summary = "Available observations do not support a conclusive corroboration result."
    corroboration = verification.corroboration
    previous_corroboration_state = jsonable_encoder(_serialize_corroboration(corroboration)) if corroboration else None
    if corroboration:
        corroboration.status = corroboration_status
        corroboration.source_evidence_ids = observation_ids
        corroboration.source_types = source_types
        corroboration.confidence = corroboration_confidence
        corroboration.summary = corroboration_summary
        corroboration.created_at = datetime.datetime.utcnow()
    else:
        corroboration = models.CorroborationResult(
            project_id=cycle.project_id,
            cycle_id=cycle.id,
            verification_id=verification.id,
            status=corroboration_status,
            source_evidence_ids=observation_ids,
            source_types=source_types,
            confidence=corroboration_confidence,
            summary=corroboration_summary,
        )
        db.add(corroboration)
    db.flush()
    record_change_event(
        db,
        project_id=cycle.project_id,
        event_type="CORROBORATION_COMPLETED",
        actor=None,
        entity_type="CORROBORATION_RESULT",
        entity_id=corroboration.id,
        previous_state=previous_corroboration_state,
        new_state={"status": corroboration.status, "confidence": corroboration.confidence, "source_types": source_types},
        reason=corroboration.summary,
        reference_type="VERIFICATION_RESULT",
        reference_id=verification.id,
        details={"evidence_ids": observation_ids},
    )
    finding = existing_finding
    if status == "REVIEW_REQUIRED":
        title = "CORROBORATED CONCERN" if corroboration_status == "CORROBORATED_CONCERN" else "PROGRESS VARIANCE REQUIRES REVIEW"
        finding_summary = "Claimed progress materially exceeds independently observed progress." if variance and variance > 0 else "Observed progress materially differs from the contractor claim."
        if finding:
            previous_finding_status = finding.status
            finding.title = title
            finding.summary = finding_summary
            finding.severity = "HIGH" if abs(variance or 0) >= 20 else "MEDIUM"
            finding.confidence = confidence
            finding.status = "OPEN"
            finding.evidence_ids = evidence_ids
            finding.updated_at = datetime.datetime.utcnow()
            record_change_event(
                db,
                project_id=cycle.project_id,
                event_type="FINDING_STATUS_CHANGED",
                actor=None,
                entity_type="ASSURANCE_FINDING",
                entity_id=finding.id,
                previous_state={"status": previous_finding_status},
                new_state={"status": finding.status, "title": finding.title},
                reason="Finding updated after additional evidence and re-verification.",
                reference_type="VERIFICATION_RESULT",
                reference_id=verification.id,
                details={"evidence_ids": evidence_ids},
            )
        else:
            finding = models.AssuranceFinding(
                project_id=cycle.project_id,
                cycle_id=cycle.id,
                verification_id=verification.id,
                finding_type="PROGRESS_VARIANCE",
                title=title,
                summary=finding_summary,
                severity="HIGH" if abs(variance or 0) >= 20 else "MEDIUM",
                confidence=confidence,
                status="OPEN",
                evidence_ids=evidence_ids,
            )
            db.add(finding)
        cycle.status = "FINDING_RAISED"
        db.flush()
        if not existing_finding:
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
    elif finding and reverification_allowed and status == "ALIGNED":
        previous_finding_status = finding.status
        finding.status = "RESOLVED"
        finding.updated_at = datetime.datetime.utcnow()
        record_change_event(
            db,
            project_id=cycle.project_id,
            event_type="FINDING_STATUS_CHANGED",
            actor=None,
            entity_type="ASSURANCE_FINDING",
            entity_id=finding.id,
            previous_state={"status": previous_finding_status},
            new_state={"status": finding.status},
            reason="Additional evidence resolved the prior progress variance.",
            reference_type="VERIFICATION_RESULT",
            reference_id=verification.id,
            details={"evidence_ids": evidence_ids},
        )
    db.commit()
    db.refresh(verification)
    return {"verification": _serialize_verification(verification), "corroboration": _serialize_corroboration(corroboration), "finding": _serialize_finding(finding) if finding else None}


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
    cycle = finding.cycle
    if cycle.status == "CLOSED":
        raise HTTPException(status_code=409, detail="Cannot change a finding after its assurance cycle is closed")
    if finding.status in {"CLOSED", "INCONCLUSIVE", "OVERRIDDEN", "RESOLVED"}:
        raise HTTPException(status_code=409, detail=f"Finding is already in terminal state {finding.status}")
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
        event_type="AUTHORITY_DECISION_RECORDED",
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


@router.post("/assurance-cycles/{cycle_id}/close")
def close_assurance_cycle(
    cycle_id: str,
    request: CycleCloseRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(models.UserRole.AUTHORITY)),
):
    cycle = _cycle_or_404(db, cycle_id)
    if cycle.status == "CLOSED":
        raise HTTPException(status_code=409, detail="Assurance cycle is already closed")
    if not cycle.verifications:
        raise HTTPException(status_code=409, detail="A verification result is required before closing the cycle")
    nonterminal_findings = [finding for finding in cycle.findings if finding.status not in {"CLOSED", "INCONCLUSIVE", "OVERRIDDEN", "RESOLVED"}]
    if nonterminal_findings:
        raise HTTPException(status_code=409, detail="Open findings must be resolved through an authority decision before closing the cycle")
    previous_status = cycle.status
    cycle.status = "CLOSED"
    cycle.closed_at = datetime.datetime.utcnow()
    record_change_event(
        db,
        project_id=cycle.project_id,
        event_type="AUTHORITY_DECISION_RECORDED",
        actor=current_user,
        entity_type="ASSURANCE_CYCLE",
        entity_id=cycle.id,
        previous_state={"status": previous_status},
        new_state={"status": "CLOSED", "decision": "CLOSE_CYCLE"},
        reason=request.reason,
        reference_type="VERIFICATION_RESULT",
        reference_id=cycle.verifications[-1].id,
        details={"evidence_ids": cycle.verifications[-1].evidence_ids or []},
    )
    record_change_event(
        db,
        project_id=cycle.project_id,
        event_type="ASSURANCE_CYCLE_CLOSED",
        actor=current_user,
        entity_type="ASSURANCE_CYCLE",
        entity_id=cycle.id,
        previous_state={"status": previous_status},
        new_state={"status": "CLOSED"},
        reason=request.reason,
        reference_type="VERIFICATION_RESULT",
        reference_id=cycle.verifications[-1].id,
    )
    db.commit()
    db.refresh(cycle)
    return _serialize_cycle(cycle, include_children=True)


@router.post("/assurance-cycles/{cycle_id}/report")
def generate_canonical_report(
    cycle_id: str,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(models.UserRole.AUTHORITY)),
):
    cycle = _cycle_or_404(db, cycle_id)
    if cycle.status != "CLOSED":
        raise HTTPException(status_code=409, detail="The assurance cycle must be closed before generating the final report")
    if cycle.reports:
        report = cycle.reports[-1]
        return {"id": report.id, "generated_at": report.generated_at, "json_url": f"/api/v1/assurance-cycles/{cycle.id}/report?format=json", "html_url": f"/api/v1/assurance-cycles/{cycle.id}/report?format=html"}
    report_data = jsonable_encoder(_canonical_report(cycle))
    report = models.AssuranceReport(
        project_id=cycle.project_id,
        cycle_id=cycle.id,
        report_data=report_data,
        generated_by_user_id=current_user.id,
    )
    db.add(report)
    db.flush()
    record_change_event(
        db,
        project_id=cycle.project_id,
        event_type="REPORT_GENERATED",
        actor=current_user,
        entity_type="ASSURANCE_REPORT",
        entity_id=report.id,
        new_state={"report_id": report.id, "cycle_id": cycle.id},
        reason="Final assurance report generated from persisted canonical workflow records.",
        reference_type="ASSURANCE_CYCLE",
        reference_id=cycle.id,
        details={"evidence_ids": [item.id for item in cycle.evidence]},
    )
    db.commit()
    db.refresh(report)
    return {"id": report.id, "generated_at": report.generated_at, "json_url": f"/api/v1/assurance-cycles/{cycle.id}/report?format=json", "html_url": f"/api/v1/assurance-cycles/{cycle.id}/report?format=html"}


@router.get("/assurance-cycles/{cycle_id}/report")
def get_canonical_report(
    cycle_id: str,
    format: str = "json",
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    cycle = _cycle_or_404(db, cycle_id)
    if not cycle.reports:
        raise HTTPException(status_code=404, detail="Final report has not been generated")
    report = cycle.reports[-1]
    if format == "json":
        return report.report_data
    if format == "html":
        from report_generator import render_html_report
        return HTMLResponse(render_html_report(report.report_data))
    raise HTTPException(status_code=400, detail="format must be json or html")
