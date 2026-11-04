from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from db.base import Base, new_id, utcnow


class Requisition(Base):
    __tablename__ = "requisitions"

    requisition_id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: new_id("req"))
    title: Mapped[str] = mapped_column(String)
    job_description: Mapped[str] = mapped_column(Text)
    required_skills: Mapped[list] = mapped_column(JSON, default=list)
    preferred_skills: Mapped[list] = mapped_column(JSON, default=list)
    min_experience_years: Mapped[float | None] = mapped_column(nullable=True)
    work_arrangement: Mapped[str | None] = mapped_column(String, nullable=True)
    location: Mapped[str | None] = mapped_column(String, nullable=True)
    rubric: Mapped[dict] = mapped_column(JSON, default=dict)            # weights + justification
    screening_questions: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String, default="open")
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.user_id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    candidates = relationship("Candidate", back_populates="requisition")
