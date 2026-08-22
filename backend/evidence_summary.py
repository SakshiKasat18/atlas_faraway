"""Read-only aggregation of canonical SQL Atlas evidence for the project dashboard."""

from __future__ import annotations

from typing import Any, Optional

from sqlalchemy.orm import Session

import models
from satellite_evidence import active_satellite_observation
from clearance_validator import CLEARANCE_DEFS


def _module(state: str, message: str, data: Any = None, *, source: Optional[str] = None) -> dict[str, Any]:
    return {
        "state": state,
        "message": message,
        "data": data,
        "provenance": {"source": source, "linkage": "CANONICAL_SQL"} if source else None,
    }


def _serialize_compliance_finding(finding: models.ComplianceFinding) -> dict[str, Any]:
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


def _serialize_claim(claim: models.ProgressClaim) -> dict[str, Any]:
    return {
        "id": claim.id,
        "project_id": claim.project_id,
        "assurance_cycle_id": claim.cycle_id,
        "reported_progress_pct": claim.claimed_progress_pct,
        "claimed_progress_pct": claim.claimed_progress_pct,
        "milestone_id": claim.milestone_id,
        "completed_milestone_ids": claim.completed_milestone_ids or [],
        "issues": claim.issues,
        "delays": claim.delays,
        "supporting_information": claim.supporting_information,
        "status": claim.status,
        "source": claim.submitter.full_name if claim.submitter else None,
        "submitted_by_user_id": claim.submitted_by_user_id,
        "submitted_at": claim.submitted_at,
    }


def _serialize_evidence(item: models.EvidenceArtifact) -> dict[str, Any]:
    return {
        "id": item.id,
        "project_id": item.project_id,
        "assurance_cycle_id": item.cycle_id,
        "claim_id": item.claim_id,
        "evidence_type": item.evidence_type,
        "source": item.source,
        "description": item.description,
        "observed_progress_pct": item.observed_progress_pct,
        "confidence": item.confidence,
        "integrity_status": item.integrity_status,
        "analysis_status": item.analysis_status,
        "analysis_error": item.analysis_error,
        "observation": item.observation or {},
        "provenance": item.provenance or {},
        "metadata": item.metadata_json or {},
        "created_at": item.created_at,
    }


def _serialize_corroboration(item: models.CorroborationResult) -> dict[str, Any]:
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
        document_module = _module(
            "AVAILABLE",
            "Selected DPR document and extraction statistics are available.",
            {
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
            },
            source="SQL:dpr_documents",
        )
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

    findings = db.query(models.ComplianceFinding).filter(
        models.ComplianceFinding.dpr_document_id == dpr.id
    ).order_by(models.ComplianceFinding.created_at.asc(), models.ComplianceFinding.id.asc()).all() if dpr else []
    if findings:
        statuses: dict[str, int] = {}
        for finding in findings:
            statuses[finding.status] = statuses.get(finding.status, 0) + 1
        compliance_module = _module(
            "AVAILABLE",
            "Persisted compliance and statutory-clearance findings are available.",
            {"total": len(findings), "status_counts": statuses, "findings": [_serialize_compliance_finding(item) for item in findings]},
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

    cycle = db.query(models.AssuranceCycle).filter(
        models.AssuranceCycle.project_id == project.id
    ).order_by(models.AssuranceCycle.sequence_number.desc()).first()
    if cycle:
        cycle_module = _module(
            "AVAILABLE",
            "Canonical assurance cycle is available.",
            {
                "cycle_id": cycle.id,
                "sequence_number": cycle.sequence_number,
                "created_at": cycle.started_at,
                "period_start": cycle.period_start,
                "period_end": cycle.period_end,
                "baseline_progress_pct": cycle.baseline_progress_pct,
                "assurance_status": cycle.status,
                "closed_at": cycle.closed_at,
            },
            source="SQL:assurance_cycles",
        )
    else:
        cycle_module = _module("NOT_RUN", "No canonical assurance cycle exists for this project.")

    claim = cycle.claims[0] if cycle and cycle.claims else None
    claim_module = _module("AVAILABLE", "Canonical progress claim is available.", _serialize_claim(claim), source="SQL:progress_claims") if claim else _module("NOT_RUN", "No progress claim exists for the current assurance cycle.")

    evidence = list(cycle.evidence) if cycle else []
    satellite = active_satellite_observation(evidence)
    satellite_module = _module("AVAILABLE", "Canonical satellite observation is available.", _serialize_evidence(satellite), source="SQL:evidence_artifacts") if satellite else _module("NOT_RUN", "No canonical satellite observation exists for the current assurance cycle.")

    ppe_items = [item for item in evidence if (item.observation or {}).get("ppe")]
    ppe_module = _module(
        "AVAILABLE",
        "Canonical PPE/site-safety analyses are available.",
        {"observations": [_serialize_evidence(item) for item in ppe_items]},
        source="SQL:evidence_artifacts",
    ) if ppe_items else _module("NOT_RUN", "No canonical PPE/site-safety analysis exists for the current assurance cycle.")

    forensic_items = [item for item in evidence if (item.observation or {}).get("forensics")]
    forensics_module = _module(
        "AVAILABLE",
        "Canonical image-integrity analyses are available.",
        {"observations": [_serialize_evidence(item) for item in forensic_items]},
        source="SQL:evidence_artifacts",
    ) if forensic_items else _module("NOT_RUN", "No canonical image-forensics analysis exists for the current assurance cycle.")

    if project.contractor:
        ncri_module = _module(
            "AVAILABLE",
            "Canonical contractor reliability state is available.",
            {
                "contractor_id": project.contractor.id,
                "contractor_name": project.contractor.company_name,
                "ncri_score": project.contractor.ncri_score,
                "contractor_status": project.contractor.status,
            },
            source="SQL:contractors",
        )
    else:
        ncri_module = _module("NOT_RUN", "No canonical contractor record is linked to this project.")

    corroboration = cycle.corroborations[-1] if cycle and cycle.corroborations else None
    cross_evidence_module = _module(
        "AVAILABLE",
        "Canonical corroboration result is available.",
        [_serialize_corroboration(corroboration)],
        source="SQL:corroboration_results",
    ) if corroboration else _module("NOT_RUN", "No canonical corroboration result exists for the current assurance cycle.")

    investigations_module = _module("NOT_RUN", "No canonical investigation record exists for the current assurance cycle.")
    assurance_risk_module = _module("NOT_RUN", "No canonical multi-module assurance-risk record exists.")

    report = cycle.reports[-1] if cycle and cycle.reports else None
    report_module = _module(
        "AVAILABLE",
        "Canonical final report is available.",
        {
            "report_id": report.id,
            "cycle_id": report.cycle_id,
            "generated_at": report.generated_at,
            "json_path": f"/api/v1/assurance-cycles/{cycle.id}/report?format=json",
            "html_path": f"/api/v1/assurance-cycles/{cycle.id}/report?format=html",
        },
        source="SQL:assurance_reports",
    ) if report else _module("NOT_RUN", "No canonical final report exists for the current assurance cycle.")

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
