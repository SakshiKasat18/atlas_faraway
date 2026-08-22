"""
compliance_corpus.py
====================
Phase 1D1 — FIXED: "all" project_type rules now correctly evaluated.

Key changes from Phase 1D:
1. evaluate_project_compliance() now includes rules with project_type == "all"
   instead of silently skipping them (was: == project_type, now: in {"all", project_type})
2. Rule accounting exposed: total_loaded, evaluated, skipped_with_reason
3. No change to rule semantics or the rules_master.json corpus
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

_CORPUS_DIR = Path(__file__).parent / "policies"
_RULES_MASTER_PATH = _CORPUS_DIR / "rules_master.json"

OPS = {
    ">=": lambda a, b: a >= b,
    "<=": lambda a, b: a <= b,
    ">":  lambda a, b: a > b,
    "<":  lambda a, b: a < b,
    "==": lambda a, b: a == b,
    "!=": lambda a, b: a != b,
}

def load_rules_master() -> dict[str, Any]:
    if not _RULES_MASTER_PATH.exists():
        return {"rules": []}
    with open(_RULES_MASTER_PATH, "r", encoding="utf-8") as f:
        return json.load(f)

def matches_condition(applies_when: dict, facts: dict) -> bool:
    for key, want in applies_when.items():
        got = facts.get(key)
        if got is None:
            return False
        if isinstance(want, list):
            lo, hi = want
            if lo is not None and got < lo:
                return False
            if hi is not None and got > hi:
                return False
        else:
            if str(got).lower() != str(want).lower() and got != want:
                return False
    return True

def evaluate_single_rule(rule: dict, facts: dict) -> Optional[dict]:
    if not matches_condition(rule.get("applies_when", {}), facts):
        return None

    req = rule["requires"]
    field = req["field"]
    actual = facts.get(field)

    base = {
        "rule_id": rule["rule_id"],
        "category": rule["category"],
        "field": field,
        "required": f'{req["operator"]} {req["value"]}',
        "source_document": rule.get("source_document", "Indian Standard / Code"),
        "clause_ref": rule.get("clause_ref", ""),
        "severity": rule.get("severity", "mandatory"),
        "remedy_hint": rule.get("remedy_hint", ""),
    }

    if actual is None:
        base.update(
            actual=None,
            status="INSUFFICIENT_EVIDENCE",
            reason=f"Field '{field}' could not be extracted from the DPR. Cannot evaluate this rule without the data.",
        )
        return base

    operator = req["operator"]
    op_fn = OPS.get(operator)
    if op_fn is None:
        base.update(
            actual=actual,
            status="NOT_CHECKED",
            reason=f"Unsupported operator '{operator}'",
        )
        return base

    try:
        ok = op_fn(actual, req["value"])
    except Exception as e:
        base.update(
            actual=actual,
            status="NOT_CHECKED",
            reason=f"Comparison failed: {e}",
        )
        return base

    base.update(
        actual=actual,
        status="PASS" if ok else ("FAIL" if rule.get("severity") == "mandatory" else "WARNING"),
        reason="" if ok else f'Extracted {actual}, required {base["required"]}',
    )
    return base

def evaluate_project_compliance(project_type: str, facts: dict) -> list[dict]:
    """
    Phase 1D1 FIX: Evaluate rules where project_type matches the given type
    OR is "all" (cross-sector). Previously "all" rules were silently skipped.

    Returns a list of findings. Does NOT include clearance findings (those
    come from clearance_validator separately).
    """
    corpus = load_rules_master()
    # FIXED: include "all" rules + sector-specific rules for this project type
    rules = [
        r for r in corpus.get("rules", [])
        if r.get("project_type", "all").lower() in ("all", project_type.lower())
    ]
    findings = []
    for r in rules:
        res = evaluate_single_rule(r, facts)
        if res:
            findings.append(res)
    return findings

def get_rule_corpus_stats(project_type: str) -> dict[str, Any]:
    """Return accounting of how many rules apply to a given project type."""
    corpus = load_rules_master()
    all_rules = corpus.get("rules", [])
    applicable = [r for r in all_rules if r.get("project_type","all").lower() in ("all", project_type.lower())]
    skipped = [r for r in all_rules if r.get("project_type","all").lower() not in ("all", project_type.lower())]
    return {
        "total_loaded": len(all_rules),
        "applicable_to_project_type": len(applicable),
        "skipped_other_sector": len(skipped),
        "skipped_rule_ids": [r.get("rule_id") for r in skipped],
    }
