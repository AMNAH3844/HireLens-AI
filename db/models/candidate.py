from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from db.base import Base, new_id, utcnow
from workflow.states import CandidateStatus


class Candidate(Base):
    __tablename__ = "candidates"

    candidate_id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: new_id("cand"))
    requisition_id: Mapped[str] = mapped_column(ForeignKey("requisitions.requisition_id"), index=True)
    name: Mapped[str | None] = mapped_column(String, nullable=True)
    email: Mapped[str | None] = mapped_column(String, nullable=True)
    phone: Mapped[str | None] = mapped_column(String, nullable=True)
    timezone: Mapped[str | None] = mapped_column(String, nullable=True)       # IANA, e.g. Asia/Karachi
    address: Mapped[str | None] = mapped_column(String, nullable=True)
    original_filename: Mapped[str | None] = mapped_column(String, nullable=True)
    total_years_experience: Mapped[float | None] = mapped_column(nullable=True)
    profile: Mapped[dict] = mapped_column(JSON, default=dict)   # extracted profile (skills, education, ...)
    resume_path: Mapped[str] = mapped_column(String)
    resume_sha256: Mapped[str | None] = mapped_column(String, index=True, nullable=True)  # dedupe
    parse_warnings: Mapped[list] = mapped_column(JSON, default=list)
    consent_preferences: Mapped[dict] = mapped_column(JSON, default=dict)
    current_status: Mapped[str] = mapped_column(String, default=CandidateStatus.RESUME_RECEIVED.value, index=True)
    status_reason: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    requisition = relationship("Requisition", back_populates="candidates")
    evaluations = relationship("ResumeEvaluation", back_populates="candidate")
    screenings = relationship("Screening", back_populates="candidate")
    interviews = relationship("Interview", back_populates="candidate")
