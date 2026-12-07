"""Interview-call links. After HR approves a profile, the candidate gets an email with a private link; opening it starts
the call with Echo in the browser. The link holds a long random token (nothing guessable, nothing personal), works for a
limited time, and only ever reaches that one screening. Everything the candidate says is stored in the same Screening
record HR already reviews."""
import secrets
from datetime import timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agents.screening.agent import EchoAgent
from app.core.config import get_settings
from app.services import screening_service as ss
from app.services.approval_service import transition_candidate
from app.services.audit_service import record_event
from app.services.outreach_service import has_usable_email, reply_address, sender_name
from db.base import utcnow
from db.models.candidate import Candidate
from db.models.communication_log import CommunicationLog
from db.models.requisition import Requisition
from db.models.screening import Screening
from db.models.user import User
from integrations.email.base import EmailError, EmailProvider
from workflow.states import ActorType, CandidateStatus as S

PURPOSE = "screening_invite"
TEMPLATE_VERSION = "call-link-v1"
PAGE = "Candidate_Call"


def _aware(dt):
    """SQLite hands datetimes back without a timezone; treat them as UTC so they can be compared with utcnow()."""
    return dt if dt is None or dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def link_mode() -> bool:
    return bool(get_settings().call_link_base_url)


def link_for(scr: Screening, base_url: str | None = None) -> str | None:
    base = (base_url or get_settings().call_link_base_url).rstrip("/")
    if not scr.invite_token or not base:
        return None
    return f"{base}/{PAGE}?t={scr.invite_token}"


def ensure_token(scr: Screening) -> str:
    """Create the secret once. Resending the email reuses it, so an older email keeps working."""
    if not scr.invite_token:
        scr.invite_token = secrets.token_urlsafe(24)
    if not scr.invite_expires_at:
        scr.invite_expires_at = utcnow() + timedelta(hours=get_settings().call_link_hours)
    return scr.invite_token


def draft_link_email(*, candidate_name: str | None, job_title: str, link: str, sender: str, hours: int) -> tuple[str, str]:
    hello = f"Hello {candidate_name.split()[0]}," if candidate_name and candidate_name.strip() else "Hello,"
    body = (f"{hello}\n\nThank you for applying for the {job_title} role. We would like to do a short screening call with you.\n\n"
            "The call is with Echo, an AI assistant that works for our recruiting team. It asks a few questions about your "
            "experience and when you are available. A person from our team reads your answers and makes every decision.\n\n"
            f"Start the call whenever you are ready (about 10 minutes, in a quiet place):\n{link}\n\n"
            "Please open it in Chrome or Edge on a laptop or phone and allow the microphone when asked. "
            f"If you prefer, you can type your answers instead. The link works for {hours // 24 or 1} day(s) and is only for you.\n\n"
            f"Kind regards,\n{sender or 'The recruiting team'}")
    return f"Your interview call link: {job_title}", body


def invite_emails(session: Session, candidate_id: str) -> list[dict]:
    rows = session.scalars(select(CommunicationLog).where(
        CommunicationLog.candidate_id == candidate_id, CommunicationLog.channel == "email",
        CommunicationLog.purpose == PURPOSE).order_by(CommunicationLog.created_at.desc()))
    return [{"status": r.delivery_status, "simulated": bool(r.is_simulated), "sent_at": r.sent_at,
             "error": (r.error or {}).get("message")} for r in rows]


def send_call_link(session: Session, *, screening_id: str, user: User, provider: EmailProvider, automatic: bool = False) -> dict:
    """Email the link. Returns {'status': 'sent'|'failed'|'no_email', 'simulated': bool, 'message': str}.
    Never raises for a missing address or a mail failure: HR sees the state on the card and can copy the link."""
    ss._require_hr(user)
    scr = session.get(Screening, screening_id)
    if scr is None or scr.call_status != "queued":
        raise ValueError("This call has already started, so a new link is not needed.")
    cand = session.get(Candidate, scr.candidate_id)
    token = ensure_token(scr)  # noqa: F841
    if not has_usable_email(cand):
        return {"status": "no_email", "simulated": False, "message": "This profile has no valid email address."}
    job = session.get(Requisition, cand.requisition_id)
    subject, body = draft_link_email(candidate_name=cand.name, job_title=job.title if job else "the role", link=link_for(scr),
                                     sender=sender_name(user), hours=get_settings().call_link_hours)
    session.flush()
    n = session.scalar(select(func.count()).select_from(CommunicationLog).where(
        CommunicationLog.candidate_id == cand.candidate_id, CommunicationLog.purpose == PURPOSE)) or 0
    log = CommunicationLog(candidate_id=cand.candidate_id, channel="email", purpose=PURPOSE, template_version=TEMPLATE_VERSION,
                           idempotency_key=f"{PURPOSE}:{scr.screening_id}:{n + 1}", delivery_status="pending",
                           is_simulated=bool(provider.simulated))
    session.add(log)
    try:
        res = provider.send(to=cand.email.strip(), subject=subject, body=body, reply_to=reply_address())
        log.delivery_status, log.provider_reference, log.sent_at = "sent", res.reference, utcnow()
        out = {"status": "sent", "simulated": res.simulated, "message": ""}
    except EmailError as exc:
        log.delivery_status, log.error = "failed", {"message": str(exc)[:300]}
        out = {"status": "failed", "simulated": bool(provider.simulated), "message": str(exc)}
    record_event(session, actor=user.user_id, actor_type="human", action="screening_link_" + out["status"], entity_type="candidate",
                 entity_id=cand.candidate_id, details={"screening_id": scr.screening_id, "communication_id": log.communication_id,
                                                       "simulated": out["simulated"], "automatic": automatic})
    return out


# ------------------------------------------------------------------ the candidate's side (no login, token only)
def _by_token(session: Session, token: str | None) -> Screening | None:
    if not token or len(token) < 20:
        return None
    return session.scalars(select(Screening).where(Screening.invite_token == token)).first()


def candidate_view(session: Session, token: str | None) -> dict:
    """What the call page may show. state: invalid | expired | ready | live | finished."""
    scr = _by_token(session, token)
    if scr is None:
        return {"state": "invalid"}
    cand = session.get(Candidate, scr.candidate_id)
    job = session.get(Requisition, cand.requisition_id)
    base = {"screening_id": scr.screening_id, "first_name": (cand.name or "").split(" ")[0] if cand.name else "",
            "job_title": job.title if job else "the role", "transcript": list(scr.transcript or [])}
    if scr.call_status == "in_progress":
        return {**base, "state": "live"}
    if scr.call_status != "queued":
        return {**base, "state": "finished"}
    if scr.invite_expires_at and _aware(scr.invite_expires_at) < utcnow():
        return {**base, "state": "expired"}
    return {**base, "state": "ready"}


def begin(session: Session, token: str | None, echo: EchoAgent) -> bool:
    """The candidate pressed Start. Moves the candidate to 'call in progress' and Echo says hello. Safe to press twice."""
    view = candidate_view(session, token)
    if view["state"] == "live":
        return True
    if view["state"] != "ready":
        return False
    scr = _by_token(session, token)
    cand = session.get(Candidate, scr.candidate_id)
    if cand.current_status == S.APPROVED_FOR_SCREENING.value:
        transition_candidate(session, cand, S.SCREENING_PENDING, actor=echo.actor_id, actor_type=ActorType.SYSTEM,
                             reason="Candidate opened the call link")
    elif cand.current_status != S.SCREENING_PENDING.value:
        return False
    state, opening = echo.start(ss._questions(scr), ss._job_title(session, cand))
    scr.dialogue_state = state.model_dump()
    scr.transcript = [{"role": "agent", "text": opening, "note": ""}]
    scr.call_status, scr.call_timestamp, scr.is_simulated = "in_progress", utcnow(), False
    record_event(session, actor=echo.actor_id, actor_type="system", action="screening_started", entity_type="candidate",
                 entity_id=cand.candidate_id, details={"screening_id": scr.screening_id, "simulated": False,
                                                       "engine": echo.model_version, "channel": "browser_link"})
    return True


def say(session: Session, token: str | None, text: str, echo: EchoAgent) -> bool:
    """One thing the candidate said. False when the call is not live (already finished)."""
    scr = _by_token(session, token)
    if scr is None or scr.call_status != "in_progress" or not (text or "").strip():
        return False
    ss._apply_turn(session, scr, None, text, echo, advance=False)
    return True


def leave(session: Session, token: str | None, echo: EchoAgent) -> bool:
    """The candidate pressed End call. What was said is kept and HR sees it as an early hang-up."""
    scr = _by_token(session, token)
    if scr is None or scr.call_status != "in_progress":
        return False
    cand = session.get(Candidate, scr.candidate_id)
    state = ss._state(scr)
    spoke = any(t.get("role") == "candidate" for t in (scr.transcript or []))
    state.phase, state.outcome = "done", ("hung_up" if spoke else "no_answer")
    scr.dialogue_state = state.model_dump()
    ss._finish(session, scr, cand, ss._questions(scr), state, echo)
    return True
