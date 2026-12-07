"""Single entry point for writing audit events."""
from sqlalchemy.orm import Session

from db.models.audit_event import AuditEvent


def record_event(
    session: Session,
    *,
    actor: str,
    actor_type: str,
    action: str,
    entity_type: str,
    entity_id: str,
    details: dict | None = None,
) -> AuditEvent:
    """Add an audit event to the session (committed with the caller's transaction)."""
    event = AuditEvent(
        actor=actor,
        actor_type=actor_type,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        details=details or {},
    )
    session.add(event)
    return event


def list_events(session: Session, *, limit: int = 200, entity_id: str | None = None) -> list[AuditEvent]:
    """Newest first. Optionally only events for one entity (e.g. one candidate)."""
    from sqlalchemy import select

    q = select(AuditEvent).order_by(AuditEvent.timestamp.desc()).limit(limit)
    if entity_id:
        q = q.where(AuditEvent.entity_id == entity_id)
    return list(session.scalars(q))
