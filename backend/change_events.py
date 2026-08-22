"""Shared transaction-aware recording for meaningful Atlas project changes."""

from __future__ import annotations

import datetime
from typing import Any, Optional

from sqlalchemy.orm import Session

import models


def record_change_event(
    db: Session,
    *,
    project_id: str,
    event_type: str,
    actor: Optional[models.User] = None,
    entity_type: Optional[str] = None,
    entity_id: Optional[str] = None,
    previous_state: Any = None,
    new_state: Any = None,
    reason: Optional[str] = None,
    details: Any = None,
    reference_type: Optional[str] = None,
    reference_id: Optional[str] = None,
) -> models.ChangeEvent:
    """Add a project change event to the current transaction without committing it."""
    entry = models.ChangeEvent(
        project_id=project_id,
        event_type=event_type,
        entity_type=entity_type,
        entity_id=entity_id,
        reference_type=reference_type,
        reference_id=reference_id,
        previous_state=previous_state,
        new_state=new_state,
        actor_user_id=actor.id if actor else None,
        actor_name=(actor.full_name or actor.email) if actor else "Atlas",
        actor_role=actor.role if actor else "SYSTEM",
        reason=reason,
        details=details,
        timestamp=datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None),
    )
    db.add(entry)
    return entry
