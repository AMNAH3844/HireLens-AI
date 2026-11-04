from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from db.base import Base, new_id, utcnow


class CommunicationLog(Base):
    """Every outbound call/email. The unique idempotency_key blocks duplicate outreach (FR-13)."""
    __tablename__ = "communication_logs"

    communication_id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: new_id("comm"))
    candidate_id: Mapped[str] = mapped_column(ForeignKey("candidates.candidate_id"), index=True)
    channel: Mapped[str] = mapped_column(String)               # email | voice
    purpose: Mapped[str] = mapped_column(String)               # screening_invite | interview_invitation | ...
    template_version: Mapped[str | None] = mapped_column(String, nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String, unique=True)
    delivery_status: Mapped[str] = mapped_column(String, default="pending")
    provider_reference: Mapped[str | None] = mapped_column(String, nullable=True)
    error: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    is_simulated: Mapped[bool] = mapped_column(default=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
