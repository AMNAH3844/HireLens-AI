"""Echo-agent2 workflow: HR approves a profile (GATE 1) -> candidate joins the call queue with the job's question list
-> calls run one at a time in approval order -> HR reviews -> GATE 2 (progress to interview).

Status changes go through approval_service.transition_candidate (the only place they may change). The audit trail
records ids, counts and outcomes only - never what the candidate said (that lives in the Screening row).
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from agents.screening.agent import EchoAgent
from agents.screening.questions import validate_questions
from agents.screening.summarizer import NEEDS_HR_FOLLOW_UP, NEXT_STEP
from app.schemas.screening import DialogueState, Question
from app.services.approval_service import transition_candidate
from app.services import question_service as qsvc
from app.services.audit_service import record_event
from app.services.outreach_service import auto_availability_email, emails_for
from app.services.requisition_service import to_spec
from db.base import utcnow
from db.models.candidate import Candidate
from db.models.evaluation import ResumeEvaluation
from db.models.requisition import Requisition
from db.models.screening import Screening
from db.models.user import User
from workflow.states import ActorType, CandidateStatus as S, Role
from workflow.transitions import HR_ROLES, ApprovalRequired

SCREENING_STATUSES = {S.APPROVED_FOR_SCREENING.value, S.SCREENING_PENDING.value, S.SCREENING_COMPLETED_HR_REVIEW.value,
                      S.APPROVED_FOR_INTERVIEW.value, S.NEEDS_MANUAL_REVIEW.value}


class NoPhoneNumber(ValueError):
    """The profile has no phone number, so no call can be placed."""


def _require_hr(user: User) -> Role:
    role = Role(user.role)
    if role not in HR_ROLES:
        raise ApprovalRequired("Only HR recruiters or admins can run or review screening calls.")
    return role


def _questions(scr: Screening) -> list[Question]:
    return [Question.model_validate(q) for q in (scr.questions or [])]


def _state(scr: Screening) -> DialogueState:
    return DialogueState.model_validate(scr.dialogue_state or {})


def latest_screening(session: Session, candidate_id: str) -> Screening | None:
    return session.scalars(select(Screening).where(Screening.candidate_id == candidate_id)
                           .order_by(Screening.attempt_number.desc(), Screening.call_timestamp.desc())).first()


def _job_title(session: Session, cand: Candidate) -> str:
    return session.get(Requisition, cand.requisition_id).title


# ------------------------------------------------------------------ 1. approval -> queue
def _compose_for(session: Session, cand: Candidate, echo: EchoAgent) -> list[dict]:
    ev = session.scalars(select(ResumeEvaluation).where(ResumeEvaluation.candidate_id == cand.candidate_id)
                         .order_by(ResumeEvaluation.created_at.desc())).first()
    spec = to_spec(session.get(Requisition, cand.requisition_id))
    qset = qsvc.get_for_requisition(session, cand.requisition_id)
    qs = echo.compose_questions(qset["questions"], candidate_name=cand.name, missing=list(ev.missing_or_unclear or []) if ev else [],
                                entry_level=spec.entry_level, include_gap=qset["include_gap"])
    return [q.model_dump() for q in validate_questions(qs)]


def _link_mode() -> bool:
    from app.core.config import get_settings
    return bool(get_settings().call_link_base_url)


def queue_call(session: Session, *, candidate_id: str, user: User, echo: EchoAgent, mailer=None) -> Screening:
    """Put a finalised profile in the call queue with its job's question list. Safe to call twice.
    In link mode the candidate is emailed their private call link right away (no phone number needed)."""
    _require_hr(user)
    cand = session.get(Candidate, candidate_id)
    if cand is None:
        raise ValueError("That candidate no longer exists.")
    if cand.current_status != S.APPROVED_FOR_SCREENING.value:
        raise ValueError("Only profiles approved for screening can join the call queue.")
    existing = latest_screening(session, candidate_id)
    if existing is not None and existing.call_status in ("queued", "in_progress"):
        return existing
    if not _link_mode() and not (cand.phone or "").strip():
        raise NoPhoneNumber("There is no phone number for this candidate, so Echo cannot call. Add one, or email the candidate.")
    scr = Screening(candidate_id=candidate_id, call_status="queued", consent_status="not_asked", is_simulated=True,
                    attempt_number=(existing.attempt_number + 1) if existing else 1, queued_at=utcnow(),
                    questions=_compose_for(session, cand, echo), transcript=[], dialogue_state={}, flags=[], answers=[])
    session.add(scr)
    session.flush()
    record_event(session, actor=user.user_id, actor_type="human", action="screening_queued", entity_type="candidate",
                 entity_id=candidate_id, details={"screening_id": scr.screening_id, "questions": len(scr.questions)})
    if _link_mode():
        from app.services import call_link_service as cls
        cls.ensure_token(scr)
        if mailer is not None:
            cls.send_call_link(session, screening_id=scr.screening_id, user=user, provider=mailer, automatic=True)
    return scr


def queue_waiting(session: Session, *, requisition_id: str, user: User, echo: EchoAgent, mailer=None,
                  hold: set[str] | frozenset[str] = frozenset()) -> int:
    """Queue every approved profile of this job that has no call yet, in the order they were approved.
    `hold` = candidates whose questions HR is editing right now. Profiles with no phone number get the availability
    email automatically (once) when a mailer is given."""
    _require_hr(user)
    session.flush()
    waiting = list(session.scalars(select(Candidate).where(
        Candidate.requisition_id == requisition_id, Candidate.current_status == S.APPROVED_FOR_SCREENING.value
    ).order_by(Candidate.updated_at, Candidate.created_at)))
    n = 0
    for cand in waiting:
        latest = latest_screening(session, cand.candidate_id)
        if cand.candidate_id in hold:
            continue
        if latest is None or latest.call_status not in ("queued", "in_progress"):
            if not _link_mode() and not (cand.phone or "").strip():
                auto_availability_email(session, candidate_id=cand.candidate_id, user=user, provider=mailer, reason="no_phone")
                continue  # shown on the Screening page as 'phone number missing'
            queue_call(session, candidate_id=cand.candidate_id, user=user, echo=echo, mailer=mailer)
            n += 1
    advance_queue(session, requisition_id=requisition_id, user=user, echo=echo)
    return n


def waiting_without_phone(session: Session, requisition_id: str) -> int:
    """Approved profiles of this job that cannot be called because the resume has no phone number."""
    session.flush()
    rows = session.scalars(select(Candidate).where(Candidate.requisition_id == requisition_id,
                                                   Candidate.current_status == S.APPROVED_FOR_SCREENING.value))
    return sum(1 for c in rows if not (c.phone or "").strip())


def approve_for_screening(session: Session, *, candidate_id: str, user: User, echo: EchoAgent, use_default: bool,
                          note: str | None = None, mailer=None) -> Candidate:
    """GATE 1 plus the HR's choice from the pop-up: go straight to the call queue with the job's questions,
    or stop here so HR can edit the questions first (the candidate then waits as 'approved')."""
    from app.services.candidate_service import shortlist_candidate

    cand = shortlist_candidate(session, candidate_id=candidate_id, user=user, note=note)
    if use_default and (_link_mode() or (cand.phone or "").strip()):
        queue_call(session, candidate_id=candidate_id, user=user, echo=echo, mailer=mailer)
        advance_queue(session, requisition_id=cand.requisition_id, user=user, echo=echo)
    elif use_default:
        auto_availability_email(session, candidate_id=candidate_id, user=user, provider=mailer, reason="no_phone")
    return cand


def refresh_queued(session: Session, *, requisition_id: str, echo: EchoAgent) -> int:
    """HR changed the job's questions: calls that have not started yet pick up the new list."""
    session.flush()
    rows = session.scalars(select(Screening).join(Candidate, Candidate.candidate_id == Screening.candidate_id)
                           .where(Candidate.requisition_id == requisition_id, Screening.call_status == "queued"))
    n = 0
    for scr in rows:
        cand = session.get(Candidate, scr.candidate_id)
        scr.questions = _compose_for(session, cand, echo)
        n += 1
    return n


def advance_queue(session: Session, *, requisition_id: str, user: User, echo: EchoAgent) -> Screening | None:
    """Start the next queued call for this job, if none is running. Calls go out in the order profiles were approved.
    In link mode nothing starts by itself: the candidate starts the call from the emailed link."""
    _require_hr(user)
    if _link_mode():
        return None
    session.flush()
    running = session.scalars(select(Screening.screening_id).join(Candidate, Candidate.candidate_id == Screening.candidate_id)
                              .where(Candidate.requisition_id == requisition_id, Screening.call_status == "in_progress")).first()
    if running is not None:
        return None
    nxt = session.scalars(select(Screening).join(Candidate, Candidate.candidate_id == Screening.candidate_id)
                          .where(Candidate.requisition_id == requisition_id, Screening.call_status == "queued")
                          .order_by(Screening.queued_at, Screening.call_timestamp)).first()
    if nxt is None:
        return None
    return start_call(session, screening_id=nxt.screening_id, user=user, echo=echo)


# ------------------------------------------------------------------ 2. the call
def start_call(session: Session, *, screening_id: str, user: User, echo: EchoAgent) -> Screening:
    """Starts the (simulated) call for a queued screening: Echo says hello."""
    role = _require_hr(user)
    scr = session.get(Screening, screening_id)
    if scr is None or scr.call_status != "queued":
        raise ValueError("This call has already started.")
    cand = session.get(Candidate, scr.candidate_id)
    if cand.current_status == S.APPROVED_FOR_SCREENING.value:
        transition_candidate(session, cand, S.SCREENING_PENDING, actor=user.user_id, actor_type=ActorType.HUMAN,
                             actor_role=role, reason="Call started")
    elif cand.current_status != S.SCREENING_PENDING.value:
        raise ValueError("This candidate is not waiting for a screening call.")
    qs = _questions(scr)
    state, opening = echo.start(qs, _job_title(session, cand))
    scr.dialogue_state = state.model_dump()
    scr.transcript = [{"role": "agent", "text": opening, "note": ""}]
    scr.call_status, scr.call_timestamp = "in_progress", utcnow()
    record_event(session, actor=user.user_id, actor_type="human", action="screening_started", entity_type="candidate",
                 entity_id=cand.candidate_id, details={"screening_id": screening_id, "simulated": bool(scr.is_simulated),
                                                       "engine": echo.model_version})
    return scr


def _apply_turn(session: Session, scr: Screening, user: User, text: str, echo: EchoAgent, *, advance: bool = True) -> str:
    """One candidate message in, Echo's reply out. Finishes the call when the dialogue ends. Returns Echo's reply."""
    cand = session.get(Candidate, scr.candidate_id)
    qs, state = _questions(scr), _state(scr)
    new_state, reply, note = echo.reply(qs, _job_title(session, cand), state, text)
    scr.transcript = list(scr.transcript or []) + [
        {"role": "candidate", "text": (text or "").strip()[:1000], "note": note},
        {"role": "agent", "text": reply, "note": ""},
    ]
    scr.dialogue_state = new_state.model_dump()
    if new_state.phase == "done":
        _finish(session, scr, cand, qs, new_state, echo)
        if advance:
            advance_queue(session, requisition_id=cand.requisition_id, user=user, echo=echo)
    return reply


def candidate_says(session: Session, *, screening_id: str, user: User, text: str, echo: EchoAgent) -> Screening:
    """One candidate message in, Echo's reply out. Finishes the call when the dialogue ends."""
    _require_hr(user)
    scr = session.get(Screening, screening_id)
    if scr is None or scr.call_status != "in_progress":
        raise ValueError("This call is not in progress.")
    _apply_turn(session, scr, user, text, echo)
    return scr


def end_call(session: Session, *, screening_id: str, user: User, echo: EchoAgent) -> Screening:
    """HR hangs up early. Whatever was said is kept; the candidate goes to manual follow-up."""
    _require_hr(user)
    scr = session.get(Screening, screening_id)
    if scr is None or scr.call_status != "in_progress":
        raise ValueError("This call is not in progress.")
    cand = session.get(Candidate, scr.candidate_id)
    state = _state(scr)
    state.phase, state.outcome = "done", "ended_by_hr"
    scr.dialogue_state = state.model_dump()
    _finish(session, scr, cand, _questions(scr), state, echo)
    advance_queue(session, requisition_id=cand.requisition_id, user=user, echo=echo)
    return scr


def mark_no_answer(session: Session, *, screening_id: str, user: User, echo: EchoAgent, mailer=None) -> Screening:
    """The phone rang and nobody picked up. (Real telephony will report this itself; for now HR can simulate it.)
    The candidate goes to HR follow-up, where an email asking for their availability can be sent."""
    _require_hr(user)
    scr = session.get(Screening, screening_id)
    if scr is None or scr.call_status != "in_progress":
        raise ValueError("This call is not in progress.")
    cand = session.get(Candidate, scr.candidate_id)
    state = DialogueState(phase="done", outcome="no_answer")
    scr.dialogue_state = state.model_dump()
    scr.transcript = []
    _finish(session, scr, cand, _questions(scr), state, echo)
    auto_availability_email(session, candidate_id=cand.candidate_id, user=user, provider=mailer, reason="no_answer")
    advance_queue(session, requisition_id=cand.requisition_id, user=user, echo=echo)
    return scr


def _finish(session: Session, scr: Screening, cand: Candidate, qs: list[Question], state: DialogueState, echo: EchoAgent) -> None:
    res = echo.summarise(qs, state)
    scr.answers, scr.candidate_stated_availability = res["answers"], res["candidate_stated_availability"]
    scr.unresolved_questions, scr.summary = res["unresolved_questions"], res["summary"]
    scr.agent_interpretation, scr.recommended_next_step = res["agent_interpretation"], res["recommended_next_step"]
    scr.call_status, scr.consent_status, scr.flags = res["call_status"], res["consent_status"], res["flags"]
    if state.outcome in NEEDS_HR_FOLLOW_UP:
        transition_candidate(session, cand, S.NEEDS_MANUAL_REVIEW, actor=echo.actor_id, actor_type=ActorType.SYSTEM,
                             reason=NEXT_STEP.get(state.outcome, "Screening call did not complete."))
    else:
        transition_candidate(session, cand, S.SCREENING_COMPLETED_HR_REVIEW, actor=echo.actor_id, actor_type=ActorType.SYSTEM,
                             details={"screening_id": scr.screening_id})
    record_event(session, actor=echo.actor_id, actor_type="system", action="screening_finished", entity_type="candidate",
                 entity_id=cand.candidate_id,
                 details={"screening_id": scr.screening_id, "outcome": state.outcome, "turns": state.turns_taken,
                          "flags": len(state.flags), "questions_for_hr": len(state.candidate_questions)})


# ------------------------------------------------------------------ 3. HR review (GATE 2) and re-runs
def approve_for_interview(session: Session, *, screening_id: str, user: User, note: str | None = None) -> Candidate:
    """GATE 2. Only a human may move the candidate on to interview scheduling."""
    role = _require_hr(user)
    scr = session.get(Screening, screening_id)
    if scr is None:
        raise ValueError("That screening no longer exists.")
    cand = session.get(Candidate, scr.candidate_id)
    transition_candidate(session, cand, S.APPROVED_FOR_INTERVIEW, actor=user.user_id, actor_type=ActorType.HUMAN,
                         actor_role=role, reason=note or None, details={"screening_id": screening_id})
    scr.reviewed_by, scr.reviewed_at = user.user_id, utcnow()
    return cand


def approve_candidate_for_interview(session: Session, *, candidate_id: str, user: User, note: str | None = None) -> Candidate:
    """GATE 2 from the candidate card. Works after a finished call, after a no-answer / no-phone email follow-up, or
    straight from the approved list. Only a human can do it. The candidate then appears in Cal-agent3's list."""
    role = _require_hr(user)
    cand = session.get(Candidate, candidate_id)
    if cand is None:
        raise ValueError("That candidate no longer exists.")
    scr = latest_screening(session, candidate_id)
    if scr is not None and scr.call_status in ("queued", "in_progress"):
        raise ValueError("A call is queued or running for this candidate. Wait until it ends.")
    transition_candidate(session, cand, S.APPROVED_FOR_INTERVIEW, actor=user.user_id, actor_type=ActorType.HUMAN,
                         actor_role=role, reason=note or None, details={"screening_id": scr.screening_id if scr else None})
    if scr is not None:
        scr.reviewed_by, scr.reviewed_at = user.user_id, utcnow()
    return cand


def rescreen(session: Session, *, candidate_id: str, user: User, echo: EchoAgent, mailer=None) -> Screening:
    """Run the call again (after a callback request, a declined call, or if HR wants a second attempt)."""
    role = _require_hr(user)
    cand = session.get(Candidate, candidate_id)
    prev = latest_screening(session, candidate_id)
    if prev is None or cand.current_status not in (S.SCREENING_COMPLETED_HR_REVIEW.value, S.NEEDS_MANUAL_REVIEW.value):
        raise ValueError("There is no earlier screening to repeat.")
    if not _link_mode() and not (cand.phone or "").strip():
        raise NoPhoneNumber("There is no phone number for this candidate, so Echo cannot call. Add one first.")
    transition_candidate(session, cand, S.SCREENING_PENDING, actor=user.user_id, actor_type=ActorType.HUMAN, actor_role=role,
                         reason="Screening repeated by HR")
    scr = Screening(candidate_id=candidate_id, call_status="queued", consent_status="not_asked", is_simulated=True,
                    attempt_number=prev.attempt_number + 1, queued_at=utcnow(), questions=list(prev.questions or []),
                    transcript=[], dialogue_state={}, flags=[], answers=[])
    session.add(scr)
    session.flush()
    record_event(session, actor=user.user_id, actor_type="human", action="screening_repeated", entity_type="candidate",
                 entity_id=candidate_id, details={"screening_id": scr.screening_id, "attempt": scr.attempt_number})
    if _link_mode():
        from app.services import call_link_service as cls
        cls.ensure_token(scr)
        if mailer is not None:
            cls.send_call_link(session, screening_id=scr.screening_id, user=user, provider=mailer, automatic=True)
    advance_queue(session, requisition_id=cand.requisition_id, user=user, echo=echo)
    return scr


# ------------------------------------------------------------------ read model for the UI
def screening_rows(session: Session, requisition_id: str) -> list[dict]:
    cands = list(session.scalars(select(Candidate).where(Candidate.requisition_id == requisition_id,
                                                         Candidate.current_status.in_(SCREENING_STATUSES))))
    from app.services import call_link_service as cls

    rows = []
    for c in cands:
        scr = latest_screening(session, c.candidate_id)
        if c.current_status == S.NEEDS_MANUAL_REVIEW.value and scr is None:
            continue  # manual review from resume parsing: not a screening matter
        rows.append({
            "emails": emails_for(session, c.candidate_id),
            "candidate_id": c.candidate_id, "name": c.name, "phone": c.phone, "email": c.email, "status": c.current_status,
            "status_reason": c.status_reason, "filename": c.original_filename,
            "screening": None if scr is None else {
                "id": scr.screening_id, "call_status": scr.call_status, "attempt": scr.attempt_number,
                "questions": scr.questions or [], "transcript": scr.transcript or [], "answers": scr.answers or [],
                "summary": scr.summary, "interpretation": scr.agent_interpretation, "next_step": scr.recommended_next_step,
                "unresolved": scr.unresolved_questions or [], "flags": scr.flags or [], "consent": scr.consent_status,
                "availability": scr.candidate_stated_availability, "reviewed_at": scr.reviewed_at,
                "simulated": bool(scr.is_simulated), "queued_at": scr.queued_at, "queue_position": None,
                "link": cls.link_for(scr) if _link_mode() else None, "link_expires": scr.invite_expires_at,
            },
            "link_emails": cls.invite_emails(session, c.candidate_id) if _link_mode() else [],
        })
    queued = sorted((r for r in rows if r["screening"] and r["screening"]["call_status"] == "queued"),
                    key=lambda r: r["screening"]["queued_at"] or utcnow())
    for i, r in enumerate(queued, 1):
        r["screening"]["queue_position"] = i
    order = {S.SCREENING_PENDING.value: 0, S.SCREENING_COMPLETED_HR_REVIEW.value: 1, S.APPROVED_FOR_SCREENING.value: 2,
             S.NEEDS_MANUAL_REVIEW.value: 3, S.APPROVED_FOR_INTERVIEW.value: 4}
    rows.sort(key=lambda r: (order.get(r["status"], 9), r["name"] or ""))
    return rows
