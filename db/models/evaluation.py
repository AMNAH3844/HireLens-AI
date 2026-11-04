from datetime import datetime

from sqlalchemy import JSON, DateTime, Float, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from db.base import Base, new_id, utcnow


class ResumeEvaluation(Base):
    """Agent 1 output (brief section 8). Overrides are stored, never overwritten."""
    __tablename__ = "resume_evaluations"

    evaluation_id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: new_id("eval"))
    candidate_id: Mapped[str] = mapped_column(ForeignKey("candidates.candidate_id"), index=True)
    requisition_id: Mapped[str] = mapped_column(ForeignKey("requisitions.requisition_id"), index=True)
    total_score: Mapped[float] = mapped_column(Float)                 # 0-100
    criterion_scores: Mapped[dict] = mapped_column(JSON, default=dict)
    evidence: Mapped[dict] = mapped_column(JSON, default=dict)
    missing_or_unclear: Mapped[list] = mapped_column(JSON, default=list)
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    recommendation: Mapped[str | None] = mapped_column(Text, nullable=True)
    model_version: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    # Human review of this evaluation
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("users.user_id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    override_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    review_decision: Mapped[str | None] = mapped_column(String, nullable=True)  # shortlist | decline
    review_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    candidate = relationship("Candidate", back_populates="evaluations")
