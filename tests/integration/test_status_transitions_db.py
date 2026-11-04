"""DB-backed test: status change + audit event are written together (needs SQLAlchemy)."""
import pytest

sa = pytest.importorskip("sqlalchemy")

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

import db.models  # noqa: F401
from app.services.approval_service import transition_candidate
from db.base import Base
from db.models import AuditEvent, Candidate, Requisition
from workflow.states import ActorType, CandidateStatus as S, Role
from workflow.transitions import ApprovalRequired


@pytest.fixture()
def session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


def _candidate(session, status=S.SCORED_HR_REVIEW):
    req = Requisition(title="Backend Dev", job_description="...")
    session.add(req)
    session.flush()
    cand = Candidate(requisition_id=req.requisition_id, resume_path="x.pdf", current_status=status.value)
    session.add(cand)
    session.flush()
    return cand


def test_transition_writes_audit_event(session):
    cand = _candidate(session)
    transition_candidate(session, cand, S.APPROVED_FOR_SCREENING,
                         actor="usr_1", actor_type=ActorType.HUMAN, actor_role=Role.RECRUITER)
    session.flush()
    assert cand.current_status == S.APPROVED_FOR_SCREENING.value
    ev = session.scalars(select(AuditEvent)).one()
    assert ev.details["gate"] == "shortlist" and ev.actor == "usr_1"


def test_rejected_transition_changes_nothing(session):
    cand = _candidate(session)
    with pytest.raises(ApprovalRequired):
        transition_candidate(session, cand, S.APPROVED_FOR_SCREENING,
                             actor="agent:scoring", actor_type=ActorType.SYSTEM)
    assert cand.current_status == S.SCORED_HR_REVIEW.value
    assert session.scalars(select(AuditEvent)).first() is None


def test_audit_events_are_append_only(session):
    cand = _candidate(session)
    transition_candidate(session, cand, S.CLOSED, actor="usr_1", actor_type=ActorType.HUMAN,
                         actor_role=Role.ADMIN, reason="Position filled")
    session.flush()
    ev = session.scalars(select(AuditEvent)).one()
    ev.action = "tampered"
    with pytest.raises(RuntimeError):
        session.flush()
