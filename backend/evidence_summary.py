"""Read-only aggregation of existing Atlas evidence for the project dashboard."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

from sqlalchemy.orm import Session

import models
from clearance_validator import CLEARANCE_DEFS


_BACKEND_DIR = Path(__file__).parent
_SATELLITE_CACHE_DIR = _BACKEND_DIR / "satellite_cache"
_DIGITAL_TWINS_DIR = _BACKEND_DIR / "storage" / "digital_twins"
_PROJECT_REGISTRY_PATH = _BACKEND_DIR / "storage" / "projects_registry.json"
_LEDGER_PATHS = (
    _SATELLITE_CACHE_DIR / "audit_ledgers.json",
    _BACKEND_DIR / "storage" / "audit_ledgers.json",
)


def _module(state: str, message: str, data: Any = None, *, source: Optional[str] = None) -> dict[str, Any]:
    return {
        "state": state,
        "message": message,
        "data": data,
        "provenance": {"source": source, "linkage": "EXACT_PROJECT_ID"} if source else None,
    }


def _read_json(path: Path) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError):
        return None


def _source_name(path: Path) -> str:
    try:
        return str(path.relative_to(_BACKEND_DIR))
    except ValueError:
        return str(path)


def _registry_project_ids() -> set[str]:
    payload = _read_json(_PROJECT_REGISTRY_PATH) or {}
    return set((payload.get("projects") or {}).keys())


def _latest_cycle(project_id: str) -> Optional[dict[str, Any]]:
    directory = _DIGITAL_TWINS_DIR / project_id
    if not directory.exists():
        return None
    for path in sorted(directory.glob("cycle-*.json"), reverse=True):
        payload = _read_json(path)
        if isinstance(payload, dict) and payload.get("project_id") == project_id:
            payload["_artifact_path"] = _source_name(path)
            return payload
    return None


def _ledger_project(project_id: str) -> tuple[Optional[dict[str, Any]], Optional[str]]:
    for path in _LEDGER_PATHS:
        payload = _read_json(path)
        if isinstance(payload, dict) and isinstance(payload.get(project_id), dict):
            return payload[project_id], _source_name(path)
    return None, None


def _serialize_finding(finding: models.ComplianceFinding) -> dict[str, Any]:
    clearance = next((item for item in CLEARANCE_DEFS if item["rule_id"] == finding.rule_id), None)
    return {
        "rule_id": finding.rule_id,
        "category": finding.category,
        "severity": finding.severity,
        "status": finding.status,
        "reason": finding.reason,
        "evidence_text": finding.evidence_text,
        "page_number": finding.page_number,
        "confidence": finding.confidence,
        "source_document": finding.source_document,
        "clause_ref": finding.clause_ref,
        "remedy_hint": None if finding.status in ("PASS", "PRESENT") else finding.remedy_hint,
        "finding_type": "statutory_clearance" if clearance else "compliance_rule",
        "display_name": clearance.get("label") if clearance else None,
        "clearance_code": clearance.get("code") if clearance else None,
    }


def build_evidence_summary(db: Session, project: models.Project, dpr_id: Optional[str] = None) -> dict[str, Any]:
    dpr_query = db.query(models.DPRDocument).filter(models.DPRDocument.project_id == project.id)
    if dpr_id:
        dpr = dpr_query.filter(models.DPRDocument.id == dpr_id).first()
        if not dpr:
            raise ValueError("DPR document does not belong to this project")
    else:
        dpr = dpr_query.order_by(models.DPRDocument.created_at.desc()).first()

    if dpr:
        validation = dpr.validation_details or {}
        document_data = {
            "id": dpr.id,
            "file_name": dpr.file_name,
            "sha256": dpr.sha256_hash,
            "validation_status": dpr.validation_status,
            "page_count": dpr.page_count,
            "created_at": dpr.created_at,
            "statistics": {
                key: validation.get(key)
                for key in ("total_pages", "text_pages", "ocr_pages", "table_pages", "pages_failed", "image_pages", "total_chars")
            },
            "extraction_warnings": validation.get("extraction_warnings", []),
            "review_required": validation.get("review_required", False),
            "classification": {
                "document_type": validation.get("document_type"),
                "confidence": validation.get("classification_confidence"),
                "reason": validation.get("classification_reason"),
            },
            "provisional_intelligence": validation.get("provisional_intelligence"),
        }
        document_module = _module("AVAILABLE", "Selected DPR document and extraction statistics are available.", document_data, source="SQL:dpr_documents")
    else:
        document_module = _module("NOT_RUN", "No DPR has been submitted for this project.")

    baseline = None
    if dpr:
        baseline = db.query(models.ProjectBaseline).filter(
            models.ProjectBaseline.dpr_document_id == dpr.id
        ).order_by(models.ProjectBaseline.version_number.desc()).first()

    if baseline:
        baseline_data = {
            "id": baseline.id,
            "version_number": baseline.version_number,
            "is_approved": baseline.is_approved,
            "approved_at": baseline.approved_at,
            "project_name": baseline.project_name,
            "authority": baseline.authority,
            "contractor_name": baseline.contractor_name,
            "sanctioned_budget_cr": baseline.sanctioned_budget_cr,
            "duration_months": baseline.duration_months,
            "start_date": baseline.start_date,
            "end_date": baseline.end_date,
            "technical_specifications": baseline.technical_specifications or {},
            "boq_completeness": baseline.boq_completeness,
            "boq_line_items": len(baseline.boq_items or []),
            "milestones_count": db.query(models.Milestone).filter(models.Milestone.baseline_id == baseline.id).count(),
            "deterministic_checks": baseline.deterministic_checks or {},
            "provenance": baseline.provenance or {},
        }
        baseline_module = _module("AVAILABLE", "Structured baseline evidence is available.", baseline_data, source="SQL:project_baselines")
        risk = (baseline.deterministic_checks or {}).get("risk_score")
        baseline_risk_module = _module("AVAILABLE", "Deterministic baseline risk was calculated from persisted evidence.", risk, source="SQL:project_baselines.deterministic_checks") if risk else _module("NOT_RUN", "No deterministic baseline risk result is available.")
    else:
        baseline_module = _module("NOT_RUN", "The selected DPR has no generated baseline.")
        baseline_risk_module = _module("NOT_RUN", "Baseline risk is unavailable until a baseline is generated.")

    findings = []
    if dpr:
        findings = db.query(models.ComplianceFinding).filter(
            models.ComplianceFinding.dpr_document_id == dpr.id
        ).order_by(models.ComplianceFinding.created_at.asc(), models.ComplianceFinding.id.asc()).all()
    if findings:
        serialized_findings = [_serialize_finding(finding) for finding in findings]
        statuses: dict[str, int] = {}
        for finding in findings:
            statuses[finding.status] = statuses.get(finding.status, 0) + 1
        compliance_module = _module(
            "AVAILABLE",
            "Persisted compliance and statutory-clearance findings are available.",
            {"total": len(findings), "status_counts": statuses, "findings": serialized_findings},
            source="SQL:compliance_findings",
        )
    else:
        compliance_module = _module("NOT_RUN", "No compliance findings are persisted for the selected DPR.")

    journey_count = db.query(models.ChangeEvent).filter(models.ChangeEvent.project_id == project.id).count()
    journey_module = _module(
        "AVAILABLE" if journey_count else "NOT_RUN",
        "Meaningful project-state changes are recorded." if journey_count else "No project journey events have been recorded yet.",
        {"event_count": journey_count},
        source="SQL:change_events" if journey_count else None,
    )

    registry_linked = project.id in _registry_project_ids()
    satellite_path = _SATELLITE_CACHE_DIR / f"{project.id}.json"
    satellite = _read_json(satellite_path)
    if isinstance(satellite, dict) and satellite.get("id") == project.id:
        satellite_module = _module("AVAILABLE", "A persisted satellite verification result is linked by exact project ID.", satellite, source=_source_name(satellite_path))
    elif registry_linked:
        satellite_module = _module("NOT_RUN", "Satellite verification is configured but no persisted scan result exists.")
    else:
        satellite_module = _module("NOT_LINKED", "Satellite verification is not configured for this SQL project ID.")

    claim_path = _SATELLITE_CACHE_DIR / "dpr" / f"{project.id}.json"
    claim = _read_json(claim_path)
    if isinstance(claim, dict) and claim.get("project_id") == project.id:
        claim_module = _module("AVAILABLE", "A persisted legacy progress claim is linked by exact project ID.", claim, source=_source_name(claim_path))
    elif registry_linked:
        claim_module = _module("NOT_RUN", "No progress claim has been extracted for this configured project.")
    else:
        claim_module = _module("NOT_LINKED", "Progress-claim extraction uses the legacy registry and is not linked to this SQL project.")

    ledger, ledger_source = _ledger_project(project.id)
    violations = (ledger or {}).get("active_violations", [])
    safety = [item for item in violations if item.get("type") == "SAFETY_VIOLATION"]
    tampering = [item for item in violations if item.get("type") in ("IMAGE_TAMPERING", "Image Manipulation / Evidence Tampering")]
    if ledger is not None:
        from ncri_engine import calculate_ncri_score, get_eligibility_status
        score = calculate_ncri_score(violations)
        ncri_module = _module("AVAILABLE", "NCRI was derived by the existing engine from the persisted violation ledger.", {"ncri_score": score, "eligibility": get_eligibility_status(score), "active_violations": violations, "timeline": ledger.get("timeline", []), "audit_ledger": ledger.get("audit_ledger", [])}, source=ledger_source)
        ppe_module = _module("AVAILABLE" if safety else "NOT_RUN", "Persisted PPE/site-safety violations are available." if safety else "No persisted PPE/site-safety analysis result exists.", {"violations": safety} if safety else None, source=ledger_source if safety else None)
        forensics_module = _module("AVAILABLE" if tampering else "NOT_RUN", "Persisted image-tampering violations are available." if tampering else "No persisted image-forensics result exists.", {"violations": tampering} if tampering else None, source=ledger_source if tampering else None)
    else:
        state = "NOT_RUN" if registry_linked else "NOT_LINKED"
        ncri_module = _module(state, "No persisted NCRI ledger is available for this project.")
        ppe_module = _module(state, "No persisted PPE/site-safety evidence is available for this project.")
        forensics_module = _module(state, "No persisted image-forensics evidence is available for this project.")

    cycle = _latest_cycle(project.id)
    if cycle:
        cycle_source = cycle.pop("_artifact_path")
        analysis = (cycle.get("dpr") or {}).get("analysis") or cycle.get("dpr_analysis") or {}
        investigations = analysis.get("investigations") or []
        cross_evidence = cycle.get("cross_evidence") or []
        cycle_module = _module("AVAILABLE", "A persisted legacy assurance-cycle snapshot is linked by exact project ID.", {"cycle_id": cycle.get("cycle_id"), "created_at": cycle.get("created_at") or cycle.get("timestamp"), "assurance_status": cycle.get("assurance_status"), "governance": cycle.get("governance")}, source=cycle_source)
        investigations_module = _module("AVAILABLE" if investigations else "NOT_RUN", "Persisted investigation results are available." if investigations else "The latest persisted cycle contains no investigation results.", investigations if investigations else None, source=cycle_source)
        cross_evidence_module = _module("AVAILABLE" if cross_evidence else "NOT_RUN", "Persisted cross-evidence findings are available." if cross_evidence else "The latest persisted cycle contains no cross-evidence findings.", cross_evidence if cross_evidence else None, source=cycle_source)
        assurance_risk = cycle.get("unified_risk")
        assurance_risk_module = _module("AVAILABLE" if assurance_risk else "NOT_RUN", "Persisted multi-module assurance risk is available." if assurance_risk else "No multi-module assurance risk is stored in the latest cycle.", assurance_risk, source=cycle_source if assurance_risk else None)
        cycle_id = cycle.get("cycle_id")
        report_module = _module("AVAILABLE", "The existing report generator can render the persisted assurance cycle.", {"cycle_id": cycle_id, "json_path": f"/projects/{project.id}/cycles/{cycle_id}/report?format=json", "html_path": f"/projects/{project.id}/cycles/{cycle_id}/report?format=html"}, source=cycle_source)
    else:
        state = "NOT_RUN" if registry_linked else "NOT_LINKED"
        cycle_module = _module(state, "No persisted legacy assurance cycle is linked to this project.")
        investigations_module = _module(state, "No persisted investigation output is linked to this project.")
        cross_evidence_module = _module(state, "No persisted cross-evidence output is linked to this project.")
        assurance_risk_module = _module(state, "No persisted multi-module assurance risk is linked to this project.")
        report_module = _module(state, "No generated assurance report is available without a persisted cycle.")

    return {
        "project": {"id": project.id, "name": project.name, "project_type": project.project_type},
        "selected_dpr_id": dpr.id if dpr else None,
        "modules": {
            "document": document_module,
            "baseline": baseline_module,
            "baseline_risk": baseline_risk_module,
            "compliance": compliance_module,
            "journey": journey_module,
            "progress_claim": claim_module,
            "satellite": satellite_module,
            "ppe_safety": ppe_module,
            "forensics": forensics_module,
            "ncri": ncri_module,
            "assurance_cycle": cycle_module,
            "investigations": investigations_module,
            "cross_evidence": cross_evidence_module,
            "assurance_risk": assurance_risk_module,
            "report": report_module,
        },
    }
