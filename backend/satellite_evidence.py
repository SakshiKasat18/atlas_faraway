"""Canonical selection rules for persisted satellite evidence."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Optional, TypeVar


EvidenceT = TypeVar("EvidenceT")


def active_satellite_observation(evidence: Iterable[EvidenceT]) -> Optional[EvidenceT]:
    """Return the latest satellite artifact, with ID as a stable tie-break."""
    candidates = [
        item for item in evidence
        if getattr(item, "evidence_type", None) == "SATELLITE_OBSERVATION"
    ]
    return max(
        candidates,
        key=lambda item: (getattr(item, "created_at"), str(getattr(item, "id"))),
        default=None,
    )
