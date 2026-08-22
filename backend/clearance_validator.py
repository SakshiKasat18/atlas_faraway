"""
clearance_validator.py
======================
Deterministic Clearance & Regulatory NOC Validation Service for Atlas Assurance.
Analyzes extracted DPR text and structured metadata for mandatory clearances:
- Environmental Impact Assessment (EIA) / Environmental Clearance
- Forest Clearance (Stage I / Stage II)
- Land Acquisition & Right of Way (RoW) Section 4/6/3H
- Local Body NOC / Panchayat / Municipal approval
- Utility Shifting NOC (Power, Water, Gas, Telecom, Railway)

Outputs structured, provenance-backed findings.
"""

from __future__ import annotations

import re
import datetime
from typing import Optional, Any

CLEARANCE_DEFS = [
    {
        "code": "EIA",
        "rule_id": "CLR-ENV-EIA",
        "category": "Clearances & Environmental",
        "label": "Environmental Clearance / EIA",
        "source": "EIA Notification 2006 / MoEFCC",
        "keywords": ["eia", "environmental clearance", "moef", "moefcc", "environmental impact", "tor clearance"],
    },
    {
        "code": "FOREST",
        "rule_id": "CLR-FOR-STG12",
        "category": "Clearances & Forest",
        "label": "Forest Clearance (Stage I/II)",
        "source": "Forest Conservation Act 1980",
        "keywords": ["forest clearance", "stage i clearance", "stage ii clearance", "tree felling", "diversion of forest land", "fc act"],
    },
    {
        "code": "LAND_ACQUISITION",
        "rule_id": "CLR-LND-ROW",
        "category": "Land Acquisition & RoW",
        "label": "Land Acquisition & Right of Way",
        "source": "RFCTLARR Act 2013 / NH Act Section 3D/3H",
        "keywords": ["land acquisition", "right of way", "row handover", "section 3d", "section 3h", "section 4", "section 6", "possession delivered"],
    },
    {
        "code": "LOCAL_BODY",
        "rule_id": "CLR-LOC-NOC",
        "category": "Local Approvals",
        "label": "Local Body NOC / Municipal Approval",
        "source": "State Municipal / Panchayat Acts",
        "keywords": ["municipal corporation", "gram panchayat", "local body noc", "urban development authority", "town planning approval"],
    },
    {
        "code": "UTILITY_NOC",
        "rule_id": "CLR-UTL-SHIFT",
        "category": "Utility Clearances",
        "label": "Utility Relocation NOC",
        "source": "MoRTH / State Utility Guidelines",
        "keywords": ["utility shifting", "electricity board", "power transmission noc", "water pipeline relocation", "railway crossing", "gail noc"],
    },
]

EXPIRY_YEARS = 3

_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12
}

def _parse_snippet_date(snippet: str) -> Optional[datetime.date]:
    # dd/mm/yyyy or dd-mm-yyyy
    m = re.search(r"\b(\d{1,2})[/\-](\d{1,2})[/\-](\d{4})\b", snippet)
    if m:
        try:
            return datetime.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError:
            pass

    # yyyy-mm-dd
    m = re.search(r"\b(\d{4})[/\-](\d{1,2})[/\-](\d{1,2})\b", snippet)
    if m:
        try:
            return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass

    # Month Year e.g. "March 2021"
    m = re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[\s\-]+(\d{4})\b", snippet, re.I)
    if m:
        try:
            mo = _MONTHS[m.group(1).lower()[:3]]
            return datetime.date(int(m.group(2)), mo, 1)
        except Exception:
            pass
    return None

def validate_clearances_from_pages(pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Evaluates pages with page-level provenance.
    pages is a list of {'page': int, 'text': str}.
    """
    findings = []
    today = datetime.date.today()
    cutoff = today - datetime.timedelta(days=EXPIRY_YEARS * 365)

    for cdef in CLEARANCE_DEFS:
        matched_page = None
        matched_snippet = ""
        matched_date = None

        for p in pages:
            text = p.get("text", "")
            tl = text.lower()
            for kw in cdef["keywords"]:
                idx = tl.find(kw.lower())
                if idx != -1:
                    matched_page = p.get("page", 1)
                    start = max(0, idx - 80)
                    end = min(len(text), idx + 200)
                    matched_snippet = text[start:end].strip().replace("\n", " ")
                    matched_date = _parse_snippet_date(matched_snippet)
                    break
            if matched_page:
                break

        if matched_page:
            if matched_date and matched_date < cutoff:
                status = "WARNING"  # Expired clearance — not a PASS, not a hard FAIL
                reason = f"Clearance evidence found on page {matched_page} dated {matched_date} — may be older than {EXPIRY_YEARS} years. Verify validity."
            else:
                status = "PRESENT"
                date_str = f" dated {matched_date}" if matched_date else ""
                reason = f"Clearance evidence identified on page {matched_page}{date_str}."
            confidence = 0.85
        else:
            # Not mentioned in DPR — this is evidence absence, not evidence of violation.
            # Correct semantic: INSUFFICIENT_EVIDENCE
            status = "INSUFFICIENT_EVIDENCE"
            reason = (
                f"Clearance '{cdef['label']}' not mentioned or attached in the DPR. "
                f"Absence of mention does not establish violation; attach the clearance document."
            )
            confidence = 0.90

        findings.append({
            "rule_id": cdef["rule_id"],
            "category": cdef["category"],
            "severity": "mandatory",
            "status": status,
            "reason": reason,
            "evidence_text": matched_snippet or None,
            "page_number": matched_page,
            "confidence": confidence,
            "source_document": cdef["source"],
            "clause_ref": cdef["code"],
            "remedy_hint": (
                f"Obtain and attach certified copy of {cdef['label']}."
                if status not in ("PASS", "PRESENT") else ""
            ),
        })

    return findings
