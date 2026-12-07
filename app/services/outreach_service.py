"""Contacting a candidate by email when Echo cannot reach them by phone (no number on the resume, or nobody picked up).

HR sees and can edit the message first; pressing Send is the approval. Every send is logged in the communication log and
the audit trail with ids and the reason only: never the address or the message text.
"""
import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.services.audit_service import record_event
from db.base import utcnow
from db.models.candidate import Candidate
from db.models.communication_log import CommunicationLog
from db.models.requisition import Requisition
from db.models.user import User
from integrations.email.base import ADDRESS_RE, EmailError, EmailProvider, clean_address, clean_subject
from workflow.states import Role
from workflow.transitions import HR_ROLES, ApprovalRequired

PURPOSE = "availability_request"
TEMPLATE_VERSION = "availability-v1"
REASONS = {"no_phone", "no_answer"}
PHONE_RE = re.compile(r"\+?[\d\s\-().]{7,20}")


def _require_hr(user: User) -> None:
    if Role(user.role) not in HR_ROLES:
        raise ApprovalRequired("Only HR recruiters or admins can contact candidates.")


def has_usable_email(cand: Candidate) -> bool:
    return bool(cand.email and ADDRESS_RE.fullmatch(cand.email.strip()))


def clean_phone(value: str | None) -> str | None:
    v = (value or "").strip()
    if not v:
        return None
    digits = re.sub(r"\D", "", v)
    if not PHONE_RE.fullmatch(v) or not 7 <= len(digits) <= 15:
        raise ValueError("That phone number does not look valid. Use digits with an optional + and country code.")
    return v


def set_contact(session: Session, *, candidate_id: str, user: User, phone: str | None = None, email: str | None = None) -> list[str]:
    """HR adds or fixes contact details at any stage of screening. Audit keeps only which fields changed."""
    _require_hr(user)
    cand = session.get(Candidate, candidate_id)
    if cand is None:
        raise ValueError("That candidate no longer exists.")
    changed = []
    if phone is not None and phone.strip():
        new = clean_phone(phone)
        if cand.phone != new:
            cand.phone = new
            changed.append("phone")
    if email is not None and email.strip():
        try:
            new = clean_address(email)
        except EmailError as exc:
            raise ValueError(str(exc)) from exc
        if cand.email != new:
            cand.email = new
            changed.append("email")
    if changed:
        prof = dict(cand.profile or {})
        prof.update({f: getattr(cand, f) for f in changed})
        cand.profile = prof
        record_event(session, actor=user.user_id, actor_type="human", action="contact_details_edited", entity_type="candidate",
                     entity_id=candidate_id, details={"fields": changed})
    return changed


def draft_availability_email(*, candidate_name: str | None, job_title: str, reason: str, sender_name: str) -> tuple[str, str]:
    """A plain, polite first draft. HR can change every word before it is sent."""
    if reason not in REASONS:
        raise ValueError("Unknown reason for contacting the candidate.")
    hello = f"Hello {candidate_name.split()[0]}," if candidate_name and candidate_name.strip() else "Hello,"
    why = ("We could not find a phone number on your application, so we are reaching out by email."
           if reason == "no_phone" else
           "We tried to reach you by phone about your application but could not get through, so we are writing instead.")
    body = (f"{hello}\n\nThank you for applying for the {job_title} role. {why}\n\n"
            "We would like to set up a short screening conversation. Could you reply to this email with:\n"
            "  1. A phone number we can reach you on\n"
            "  2. The days and times over the next week when you are available\n"
            "  3. Any times that do not work for you\n\n"
            "If you would prefer not to continue, just let us know and we will close your application.\n\n"
            f"Kind regards,\n{sender_name or 'The recruiting team'}")
    return f"Your application for {job_title}: when are you available?", body


def emails_for(session: Session, candidate_id: str) -> list[dict]:
    rows = session.scalars(select(CommunicationLog).where(
        CommunicationLog.candidate_id == candidate_id, CommunicationLog.channel == "email", CommunicationLog.purpose == PURPOSE
    ).order_by(CommunicationLog.created_at.desc()))
    return [{"status": r.delivery_status, "simulated": bool(r.is_simulated), "sent_at": r.sent_at, "created_at": r.created_at,
             "error": (r.error or {}).get("message")} for r in rows]


def send_availability_email(session: Session, *, candidate_id: str, user: User, provider: EmailProvider, subject: str, body: str,
                            reason: str, confirm_resend: bool = False, automatic: bool = False) -> dict:
    """Send the HR-approved email. Returns {'status': 'sent'|'failed', 'simulated': bool, 'message': str}.
    Raises ValueError for things HR must fix first (no email on file, a second send not confirmed)."""
    _require_hr(user)
    if reason not in REASONS:
        raise ValueError("Unknown reason for contacting the candidate.")
    cand = session.get(Candidate, candidate_id)
    if cand is None:
        raise ValueError("That candidate no longer exists.")
    if not has_usable_email(cand):
        raise ValueError("There is no valid email address on this profile. Add one first.")
    if not (body or "").strip():
        raise ValueError("The email body is empty.")
    try:
        subject = clean_subject(subject)
    except EmailError as exc:
        raise ValueError(str(exc)) from exc
    session.flush()
    earlier = session.scalar(select(func.count()).select_from(CommunicationLog).where(
        CommunicationLog.candidate_id == candidate_id, CommunicationLog.purpose == PURPOSE,
        CommunicationLog.delivery_status == "sent")) or 0
    if earlier and not confirm_resend:
        raise ValueError("An email was already sent to this candidate. Tick the box to send another one.")
    attempts = session.scalar(select(func.count()).select_from(CommunicationLog).where(
        CommunicationLog.candidate_id == candidate_id, CommunicationLog.purpose == PURPOSE)) or 0
    log = CommunicationLog(candidate_id=candidate_id, channel="email", purpose=PURPOSE, template_version=TEMPLATE_VERSION,
                           idempotency_key=f"{PURPOSE}:{candidate_id}:{attempts + 1}", delivery_status="pending",
                           is_simulated=bool(provider.simulated))
    session.add(log)
    try:
        res = provider.send(to=cand.email.strip(), subject=subject, body=body, reply_to=reply_address())
        log.delivery_status, log.provider_reference, log.sent_at = "sent", res.reference, utcnow()
        out = {"status": "sent", "simulated": res.simulated, "message": ""}
    except EmailError as exc:
        log.delivery_status, log.error = "failed", {"message": str(exc)[:300]}
        out = {"status": "failed", "simulated": bool(provider.simulated), "message": str(exc)}
    record_event(session, actor=user.user_id, actor_type="human", action="candidate_email_" + out["status"], entity_type="candidate",
                 entity_id=candidate_id, details={"reason": reason, "communication_id": log.communication_id,
                                                  "simulated": out["simulated"], "automatic": automatic})
    return out


def auto_availability_email(session: Session, *, candidate_id: str, user: User, provider: EmailProvider | None, reason: str) -> dict | None:
    """Send the standard availability email by itself when a candidate cannot be reached by phone.
    Only if there is a usable address, a provider, and nothing was sent to this candidate before (so it never repeats).
    Returns the send result, or None when nothing was sent."""
    if provider is None:
        return None
    cand = session.get(Candidate, candidate_id)
    if cand is None or not has_usable_email(cand):
        return None
    session.flush()
    if session.scalar(select(func.count()).select_from(CommunicationLog).where(
            CommunicationLog.candidate_id == candidate_id, CommunicationLog.purpose == PURPOSE)):
        return None
    job = session.get(Requisition, cand.requisition_id)
    subject, body = draft_availability_email(candidate_name=cand.name, job_title=job.title if job else "the role", reason=reason,
                                             sender_name=sender_name(user))
    return send_availability_email(session, candidate_id=candidate_id, user=user, provider=provider, subject=subject, body=body,
                                   reason=reason, automatic=True)


def reply_address() -> str | None:
    """Where candidates' replies must go: the real mailbox HireLens sends from (never the demo HR user's address)."""
    cfg = get_settings()
    for candidate in (cfg.email_reply_to, cfg.email_from, cfg.smtp_user):
        if candidate and ADDRESS_RE.fullmatch(candidate.strip()):
            return candidate.strip()
    return None


def sender_name(user: User) -> str:
    return (getattr(user, "name", None) or getattr(user, "full_name", None) or "").strip()
