from datetime import datetime

from sqlalchemy import JSON, DateTime, String, event
from sqlalchemy.orm import Mapped, mapped_column

from db.base import Base, new_id, utcnow


class AuditEvent(Base):
    """Append-only record of who did what (FR-14)."""
    __tablename__ = "audit_events"

    event_id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: new_id("evt"))
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    actor: Mapped[str] = mapped_column(String)          # user_id or "agent:<name>" / "system"
    actor_type: Mapped[str] = mapped_column(String)     # human | system
    action: Mapped[str] = mapped_column(String, index=True)
    entity_type: Mapped[str] = mapped_column(String, index=True)
    entity_id: Mapped[str] = mapped_column(String, index=True)
    details: Mapped[dict] = mapped_column(JSON, default=dict)   # keep PII / full text OUT of here


@event.listens_for(AuditEvent, "before_update")
@event.listens_for(AuditEvent, "before_delete")
def _audit_is_append_only(mapper, connection, target):
    raise RuntimeError("AuditEvent rows are append-only")
