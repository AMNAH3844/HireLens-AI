from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from db.base import Base, new_id, utcnow


class Interview(Base):
    __tablename__ = "interviews"

    interview_id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: new_id("int"))
    candidate_id: Mapped[str] = mapped_column(ForeignKey("candidates.candidate_id"), index=True)
    interviewer_id: Mapped[str | None] = mapped_column(String, nullable=True)
    proposed_slots: Mapped[list] = mapped_column(JSON, default=list)       # ISO-8601 with offset
    confirmed_slot: Mapped[str | None] = mapped_column(String, nullable=True)
    timezone: Mapped[str | None] = mapped_column(String, nullable=True)
    duration_minutes: Mapped[int] = mapped_column(default=45)
    meeting_details: Mapped[dict] = mapped_column(JSON, default=dict)
    email_draft: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # subject + body
    approval_status: Mapped[str] = mapped_column(String, default="pending")  # pending|approved|rejected
    approved_by: Mapped[str | None] = mapped_column(ForeignKey("users.user_id"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    send_status: Mapped[str] = mapped_column(String, default="not_sent")  # not_sent|sent|failed
    provider_message_id: Mapped[str | None] = mapped_column(String, nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String, default="proposed")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    candidate = relationship("Candidate", back_populates="interviews")
