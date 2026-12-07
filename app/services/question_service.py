"""Default and per-job screening question lists (edited on the 'Screening Questions' page)."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from agents.screening.questions import default_template, normalise_template
from app.schemas.screening import Question
from app.services.audit_service import record_event
from db.models.question_set import QuestionSet
from db.models.requisition import Requisition
from db.models.user import User
from workflow.states import Role
from workflow.transitions import HR_ROLES, ApprovalRequired


def _require_hr(user: User) -> None:
    if Role(user.role) not in HR_ROLES:
        raise ApprovalRequired("Only HR recruiters or admins can change screening questions.")


def _row(session: Session, requisition_id: str | None) -> QuestionSet | None:
    cond = QuestionSet.requisition_id.is_(None) if requisition_id is None else QuestionSet.requisition_id == requisition_id
    return session.scalars(select(QuestionSet).where(cond)).first()


def _load(row: QuestionSet) -> list[Question]:
    return [Question.model_validate(q) for q in (row.questions or [])]


def get_default(session: Session) -> tuple[list[Question], bool]:
    row = _row(session, None)
    return (_load(row), False) if row else (default_template(), False)


def get_for_requisition(session: Session, requisition_id: str) -> dict:
    """The list a job uses: its own if HR customised it, otherwise the default."""
    row = _row(session, requisition_id)
    if row:
        return {"questions": _load(row), "include_gap": False, "customised": True}  # gap questions are retired: Echo asks only the listed ones
    qs, gap = get_default(session)
    return {"questions": qs, "include_gap": gap, "customised": False}


def _save(session: Session, *, user: User, requisition_id: str | None, questions: list[Question], include_gap: bool) -> list[Question]:
    _require_hr(user)
    if requisition_id is not None and session.get(Requisition, requisition_id) is None:
        raise ValueError("That job no longer exists.")
    clean = normalise_template(questions)
    row = _row(session, requisition_id)
    if row is None:
        row = QuestionSet(requisition_id=requisition_id)
        session.add(row)
    row.questions, row.include_gap_questions, row.updated_by = [q.model_dump() for q in clean], include_gap, user.user_id
    session.flush()
    record_event(session, actor=user.user_id, actor_type="human", action="screening_questions_saved",
                 entity_type="requisition" if requisition_id else "settings", entity_id=requisition_id or "default_questions",
                 details={"questions": len(clean), "include_gap_questions": include_gap})
    return clean


def save_default(session: Session, *, user: User, questions: list[Question], include_gap: bool = True) -> list[Question]:
    return _save(session, user=user, requisition_id=None, questions=questions, include_gap=include_gap)


def save_for_requisition(session: Session, *, user: User, requisition_id: str, questions: list[Question],
                         include_gap: bool = True) -> list[Question]:
    return _save(session, user=user, requisition_id=requisition_id, questions=questions, include_gap=include_gap)


def reset_requisition(session: Session, *, user: User, requisition_id: str) -> None:
    """Go back to the default list for this job."""
    _require_hr(user)
    row = _row(session, requisition_id)
    if row is not None:
        session.delete(row)
        record_event(session, actor=user.user_id, actor_type="human", action="screening_questions_reset",
                     entity_type="requisition", entity_id=requisition_id, details={})
