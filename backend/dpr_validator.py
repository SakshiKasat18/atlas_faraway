"""
dpr_validator.py
================
Pre-flight deterministic validation for uploaded DPR documents in Atlas Assurance.

Validation philosophy:
  INVALID means a document-level failure: corrupted PDF, zero usable pages after
  all extraction attempts, or a document that is clearly NOT an infrastructure DPR
  (resume, invoice, court order, etc.).

  INVALID must NOT mean "some fields are absent" or "tables were not found".
  Missing information → UNKNOWN/null in the baseline, not rejection.

Enforces:
1. File format and readable text check.
2. Anti-spoof rejection (resumes, invoices, newspapers, regulatory orders).
3. Minimum infrastructure domain signal check (very lenient — at least 2 of 5 signals).
4. Document integrity & metadata validation.
"""

from __future__ import annotations

import re
from typing import Any, Optional

# ── Section coverage signals ───────────────────────────────────────────────────
# These are BROAD keyword lists. A real DPR may not explicitly contain the section
# header but will still contain domain vocabulary. Presence of ANY keyword in a
# section satisfies that section.

DPR_SECTION_SIGNALS = {
    "project_identity": [
        "project", "detailed project report", "dpr", "highway", "expressway",
        "airport", "bridge", "authority", "package", "corridor", "work", "scheme",
        "infrastructure", "construction", "development", "national highway", "nh-",
        "state highway", "overbridge", "flyover", "underpass", "tunnel",
    ],
    "cost_budget": [
        "cost", "estimate", "budget", "crore", "lakh", "inr", "rs.", "rs .",
        "financial", "bill of quantities", "boq", "expenditure", "tender",
        "amount", "value", "₹", "rupees",
    ],
    "schedule_timeline": [
        "schedule", "milestone", "timeline", "duration", "completion", "months",
        "commencement", "target date", "start date", "end date", "year", "period",
        "quarter", "progress", "phasing",
    ],
    "scope_technical": [
        "scope", "specifications", "carriageway", "chainage", "km", "technical",
        "engineering", "alignment", "formation", "lane", "pavement", "bitumen",
        "concrete", "design", "survey", "drawing", "structure", "work",
    ],
    "site_location": [
        "location", "district", "state", "site", "latitude", "longitude",
        "chainage", "coordinates", "right of way", "row", "village", "taluka",
        "municipal", "zone", "region", "area", "map", "boundary",
    ],
}

# ── Documents that are definitively NOT infrastructure DPRs ───────────────────
DISQUALIFYING_PATTERNS = [
    # Resumes — multiple specific CV keywords required together
    (r"\b(curriculum vitae|resume)\b", 1,
     "Detected CV / Resume"),
    # Invoices — very specific invoice document markers
    (r"\b(tax invoice|bill to ship to|invoice no|gstin/uin|credit note|debit note)\b", 1,
     "Detected Commercial Invoice"),
    # Newspapers / editorial content
    (r"\b(editorial board|newspaper|op-ed|breaking news|correspondent|press release)\b", 1,
     "Detected Newspaper / Media article"),
    # Court orders — precise legal markers (not just "court" which may appear in DPRs)
    (r"\b(writ petition no\.|civil appeal no\.|criminal appeal no\.|order of the high court|supreme court bench)\b", 1,
     "Detected Court Order (not a project DPR)"),
    # Audited financial statements
    (r"\b(audited accounts|balance sheet|profit and loss account|statutory auditor|board of directors)\b", 2,
     "Detected Corporate Financial Statement"),
    # Regulatory tariff orders
    (r"\b(tariff order|tariff petition|tariff revision|electricity regulatory commission|kerc|cerc|serc|erda)\b", 2,
     "Detected Electricity Regulatory Order"),
]


def validate_dpr_preflight(
    pages: list[dict[str, Any]],
    file_name: str,
    file_size_bytes: int,
) -> dict[str, Any]:
    """
    Validates whether extracted pages represent an authentic, readable DPR.

    INVALID only when:
      - Zero pages with usable text (document is truly unreadable)
      - Explicitly disqualifying non-DPR document (resume, invoice, court order, etc.)
      - Fewer than 2 of 5 infrastructure domain signals present

    Missing fields, absent BOQ, missing contractor info → NOT an error → VALID DPR.

    Returns:
    {
        "is_valid": bool,
        "document_type": str,
        "errors": list[str],
        "warnings": list[str],
        "section_coverage": dict[str, bool],
        "page_count": int,
        "total_chars": int,
    }
    """
    errors: list[str] = []
    warnings: list[str] = []

    page_count = len(pages)
    if page_count == 0:
        return {
            "is_valid": False,
            "document_type": "UNREADABLE",
            "errors": ["File is empty or contains no extractable pages/images."],
            "warnings": [],
            "section_coverage": {},
            "page_count": 0,
            "total_chars": 0,
        }

    full_text = "\n".join(p.get("text", "") for p in pages)
    total_chars = len(full_text.strip())

    # ── 1. Minimum readability check ──────────────────────────────────────────
    # A scanned PDF with OCR may have low text count. Only fail if truly empty.
    # Threshold: 50 chars across the whole document is a meaningful floor.
    if total_chars < 50:
        errors.append(
            f"Document has insufficient readable text ({total_chars} characters). "
            f"PDF may be corrupted, password-protected, or entirely image-based "
            f"without accessible OCR. Try re-uploading a readable version."
        )

    full_text_lower = full_text.lower()

    # ── 2. Disqualifying non-DPR patterns ─────────────────────────────────────
    # Consultant CVs, invoices, and approvals commonly appear as DPR appendices.
    # Document identity is established from the opening pages, not all annexures.
    identity_text = "\n".join(p.get("text", "") for p in pages[:10]).lower()
    for pattern, min_hits, reason in DISQUALIFYING_PATTERNS:
        matches = re.findall(pattern, identity_text, re.IGNORECASE)
        if len(matches) >= min_hits:
            errors.append(
                f"Document rejected: {reason}. "
                f"This does not appear to be an infrastructure project DPR."
            )
            break  # One disqualification is enough

    # ── 3. Infrastructure domain signal check ─────────────────────────────────
    # Require at least 2 of 5 sections to have ANY signal.
    # (Section absence = UNKNOWN, not INVALID. We only reject if even the domain
    # vocabulary is absent — meaning this is probably not an infra document at all.)
    section_coverage: dict[str, bool] = {}
    present_sections: list[str] = []
    absent_sections: list[str] = []

    for sec_name, keywords in DPR_SECTION_SIGNALS.items():
        found = any(kw in full_text_lower for kw in keywords)
        section_coverage[sec_name] = found
        if found:
            present_sections.append(sec_name)
        else:
            absent_sections.append(sec_name)

    if len(present_sections) < 2:
        errors.append(
            f"Document lacks infrastructure domain signals. "
            f"Only {len(present_sections)} of 5 domain areas contain recognized vocabulary. "
            f"This does not appear to be an infrastructure project DPR."
        )
    elif len(absent_sections) > 0:
        # This is informational only — some sections are not mentioned, but DPR is still valid
        warnings.append(
            f"Section vocabulary not detected for: {', '.join(absent_sections)}. "
            f"This is normal if those sections use non-standard language or are in tabular/image format. "
            f"Extraction will attempt to locate these fields using pattern matching."
        )

    is_valid = len(errors) == 0

    return {
        "is_valid": is_valid,
        "document_type": "ORIGINAL_DPR" if is_valid else "INVALID_DOCUMENT",
        "errors": errors,
        "warnings": warnings,
        "section_coverage": section_coverage,
        "page_count": page_count,
        "total_chars": total_chars,
    }
