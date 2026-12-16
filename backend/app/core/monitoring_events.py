"""Helpers for persistent, user-owned operational events."""

import uuid

from sqlalchemy import select

from app.models import OperationalEvent


def add_event(
    db,
    *,
    user_id: uuid.UUID,
    event_type: str,
    title: str,
    description: str,
    status: str,
    entity_type: str | None = None,
    entity_id: uuid.UUID | str | None = None,
    severity: str = "info",
    is_notification: bool = False,
) -> OperationalEvent:
    """Add an event once per user/type/entity; caller owns the transaction."""
    entity_value = str(entity_id) if entity_id is not None else None
    if entity_value is not None:
        existing = db.scalar(select(OperationalEvent).where(
            OperationalEvent.user_id == user_id,
            OperationalEvent.event_type == event_type,
            OperationalEvent.entity_id == entity_value,
        ))
        if existing is not None:
            return existing
    event = OperationalEvent(
        user_id=user_id,
        event_type=event_type,
        title=title[:255],
        description=description[:1000],
        status=status,
        severity=severity,
        entity_type=entity_type,
        entity_id=entity_value,
        is_notification=is_notification,
    )
    db.add(event)
    db.flush()
    return event
