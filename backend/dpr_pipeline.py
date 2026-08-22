"""
dpr_pipeline.py
===============
PHASE 1D1: This module now delegates to dpr_engine.py (the production-grade engine).

Backward compatibility is fully preserved:
- process_dpr_file() signature unchanged
- All existing api_router.py / test calls work unchanged
- All sub-functions re-exported for tests that import them directly

The canonical implementation lives in dpr_engine.py.
"""

from __future__ import annotations

# Re-export the entire production engine surface as this module's public API.
from dpr_engine import (
    process_dpr_file,
    process_dpr_file_v2,
    parse_document,
    classify_document,
    _extract_budget,
    _extract_timeline_and_dates,
    _extract_project_identifiers,
    _extract_milestones,
    _extract_boq_items,
    _extract_technical_facts,
    run_consistency_checks as run_deterministic_consistency_checks,
    evaluate_compliance_full,
)

# Legacy alias kept for any code that calls run_deterministic_consistency_checks
__all__ = [
    "process_dpr_file",
    "process_dpr_file_v2",
    "parse_document",
    "classify_document",
    "_extract_budget",
    "_extract_timeline_and_dates",
    "_extract_project_identifiers",
    "_extract_milestones",
    "_extract_boq_items",
    "_extract_technical_facts",
    "run_deterministic_consistency_checks",
    "evaluate_compliance_full",
    # Legacy name
    "extract_pages_from_pdf",
]


def extract_pages_from_pdf(pdf_path: str, max_pages: int = 150) -> list[dict]:
    """Legacy shim: returns page dicts compatible with old callers."""
    doc = parse_document(pdf_path, max_pages=max_pages)
    return doc.all_text_chunks
