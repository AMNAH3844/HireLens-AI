"""Which email addresses we expect replies from (candidates and interviewers), and matching incoming mail to them."""
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.services.audit_service import record_event
from app.services.outreach_service import _require_hr, reply_address
from db.base import utcnow
from integrations.email.base import EmailError, EmailProvider, clean_subject
from integrations.email.imap_reader import normalise_id
from db.models.user import User

from db.models.candidate import Candidate
from db.models.communication_log import CommunicationLog
from db.models.interviewer import Interviewer
from db.models.requisition import Requisition


def known_senders(session: Session) -> dict[str, dict]:
    """lower-case address -> who it is. A candidate wins over an interviewer if the same address is both."""
    out: dict[str, dict] = {}
    for iv, title in session.execute(select(Interviewer, Requisition.title).join(
            Requisition, Requisition.requisition_id == Interviewer.requisition_id)):
        out[iv.email.lower()] = {"kind": "interviewer", "name": iv.name, "job": title, "candidate_id": None, "role": iv.role,
                                    "interviewer_id": iv.interviewer_id}
    for c, title in session.execute(select(Candidate, Requisition.title).join(
            Requisition, Requisition.requisition_id == Candidate.requisition_id).where(Candidate.email.is_not(None))):
        if c.email and c.email.strip():
            out[c.email.strip().lower()] = {"kind": "candidate", "name": c.name or c.original_filename or "Candidate", "job": title,
                                            "candidate_id": c.candidate_id, "phone": c.phone, "status": c.current_status}
    return out


def sent_message_ids(session: Session) -> set[str]:
    """Message-IDs of the emails HireLens really sent (real mail only). A reply is only shown if it answers one of these."""
    rows = session.scalars(select(CommunicationLog.provider_reference).where(
        CommunicationLog.channel == "email", CommunicationLog.delivery_status == "sent", CommunicationLog.is_simulated.is_(False),
        CommunicationLog.provider_reference.is_not(None)))
    return {normalise_id(r) for r in rows if r}


def match_replies(replies: list, senders: dict[str, dict], sent_ids: set[str]) -> list[dict]:
    """Keep mail from known people that answers an email HireLens sent. Other mail from them (personal, older) is ignored."""
    rows = []
    for r in replies:
        who = senders.get(r.from_addr.lower())
        if who and sent_ids & set(r.refs):
            rows.append({"reply": r, **who})
    return rows


def send_reply(session: Session, *, user: User, provider: EmailProvider, to: str, subject: str, body: str) -> dict:
    """HR answers a candidate or interviewer from inside the app. Only addresses HireLens already knows can be written to.
    Returns {'status': 'sent'|'failed', 'simulated': bool, 'message': str}; raises ValueError for things HR must fix first."""
    _require_hr(user)
    who = known_senders(session).get((to or "").strip().lower())
    if who is None:
        raise ValueError("That address is not a candidate or interviewer in HireLens, so a reply cannot be sent from here.")
    if not (body or "").strip():
        raise ValueError("The reply is empty.")
    try:
        subject = clean_subject(subject)
    except EmailError as exc:
        raise ValueError(str(exc)) from exc
    log = None
    if who["candidate_id"]:  # candidates: keep the Message-ID so their next answer shows up in Replies too
        log = CommunicationLog(candidate_id=who["candidate_id"], channel="email", purpose="hr_reply", template_version="manual",
                               idempotency_key=f"hr_reply:{who['candidate_id']}:{uuid.uuid4().hex[:10]}", delivery_status="pending",
                               is_simulated=bool(provider.simulated))
        session.add(log)
    try:
        res = provider.send(to=to.strip(), subject=subject, body=body.strip(), reply_to=reply_address())
        out = {"status": "sent", "simulated": res.simulated, "message": ""}
        if log:
            log.delivery_status, log.provider_reference, log.sent_at = "sent", res.reference, utcnow()
    except EmailError as exc:
        out = {"status": "failed", "simulated": bool(provider.simulated), "message": str(exc)}
        if log:
            log.delivery_status, log.error = "failed", {"message": str(exc)[:300]}
    record_event(session, actor=user.user_id, actor_type="human", action="reply_" + out["status"],
                 entity_type="candidate" if who["candidate_id"] else "interviewer", entity_id=who["candidate_id"] or who.get("interviewer_id") or "unknown",
                 details={"kind": who["kind"], "simulated": out["simulated"]})
    return out
