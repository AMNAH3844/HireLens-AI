from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from db.base import Base, new_id, utcnow


class QuestionSet(Base):
    """Screening questions. requisition_id NULL = the default list used by every job that has no list of its own."""
    __tablename__ = "question_sets"

    set_id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: new_id("qset"))
    requisition_id: Mapped[str | None] = mapped_column(ForeignKey("requisitions.requisition_id"), nullable=True, index=True)
    questions: Mapped[list] = mapped_column(JSON, default=list)
    include_gap_questions: Mapped[bool] = mapped_column(default=True)
    updated_by: Mapped[str | None] = mapped_column(ForeignKey("users.user_id"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
