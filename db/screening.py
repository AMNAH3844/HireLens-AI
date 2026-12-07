from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from db.base import Base, new_id, utcnow


class Screening(Base):
    """Agent 2 output. candidate_statements and agent_interpretation are kept apart (FR-07)."""
    __tablename__ = "screenings"

    screening_id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: new_id("scr"))
    candidate_id: Mapped[str] = mapped_column(ForeignKey("candidates.candidate_id"), index=True)
    call_status: Mapped[str] = mapped_column(String)       # completed|no_answer|voicemail|declined|human_requested|failed
    consent_status: Mapped[str] = mapped_column(String)    # granted|declined|not_asked
    attempt_number: Mapped[int] = mapped_column(default=1)
    answers: Mapped[list] = mapped_column(JSON, default=list)               # question_answer_pairs
    candidate_stated_availability: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    unresolved_questions: Mapped[list] = mapped_column(JSON, default=list)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    agent_interpretation: Mapped[str | None] = mapped_column(Text, nullable=True)
    recommended_next_step: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_simulated: Mapped[bool] = mapped_column(default=True)
    questions: Mapped[list] = mapped_column(JSON, default=list)             # HR-approved question list
    transcript: Mapped[list] = mapped_column(JSON, default=list)            # [{role, text, note}]
    dialogue_state: Mapped[dict] = mapped_column(JSON, default=dict)        # resumable call state
    queued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)   # order calls are made in
    call_sid: Mapped[str | None] = mapped_column(String, nullable=True, index=True)   # phone provider's id for a real call
    started_by: Mapped[str | None] = mapped_column(ForeignKey("users.user_id"), nullable=True)  # HR user who pressed Call now
    invite_token: Mapped[str | None] = mapped_column(String, nullable=True, index=True)  # secret in the emailed link
    invite_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    flags: Mapped[list] = mapped_column(JSON, default=list)                 # things HR should look at
    call_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("users.user_id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    candidate = relationship("Candidate", back_populates="screenings")
