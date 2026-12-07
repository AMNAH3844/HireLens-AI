from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from db.base import Base, new_id, utcnow


class Interviewer(Base):
    """A person who interviews candidates for one job opening (each job has its own list)."""
    __tablename__ = "interviewers"

    interviewer_id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: new_id("ivr"))
    requisition_id: Mapped[str] = mapped_column(ForeignKey("requisitions.requisition_id"), index=True)
    name: Mapped[str] = mapped_column(String)
    role: Mapped[str] = mapped_column(String, default="")
    email: Mapped[str] = mapped_column(String)
    availability: Mapped[dict | None] = mapped_column(JSON, nullable=True)   # {"days":[0..6], "start":"10:00", "end":"17:00"}; None = any working time
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class InterviewSetup(Base):
    """Where and how long the interviews for a job are."""
    __tablename__ = "interview_setups"

    requisition_id: Mapped[str] = mapped_column(ForeignKey("requisitions.requisition_id"), primary_key=True)
    location: Mapped[str] = mapped_column(String, default="")        # office address or meeting link
    duration_minutes: Mapped[int] = mapped_column(default=45)
