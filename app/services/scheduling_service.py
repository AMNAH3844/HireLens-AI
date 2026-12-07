"""Cal-agent3 workflow: HR sets who interviews for each job, then moves approved candidates to Cal-agent3, which picks a
time and emails the candidate and the interviewers.

Pressing 'Move to Cal-agent3' is HR's approval to send those invitations (gate: invitation_send). Audit records ids and
outcomes only - never names, addresses or the email text.
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from agents.scheduling.cal_agent import CalAgent
from agents.scheduling.email_drafter import (draft_candidate_cancel, draft_candidate_change, draft_interviewer_cancel,
                                             draft_interviewer_change, format_when)
from agents.scheduling.slot_finder import (Slot, describe_availability, earliest_stated_date, find_slot, stated_mismatch, tz_for,
                                           window_problem)
from app.core.config import get_settings
from app.services.approval_service import transition_candidate
from app.services.audit_service import record_event
from app.services.outreach_service import has_usable_email, reply_address
from app.services.screening_service import approve_candidate_for_interview, latest_screening
from db.base import utcnow
from db.models.candidate import Candidate
from db.models.communication_log import CommunicationLog
from db.models.interview import Interview
from db.models.interviewer import Interviewer, InterviewSetup
from db.models.requisition import Requisition
from db.models.user import User
from integrations.email.base import EmailError, EmailProvider, clean_address
from workflow.states import ActorType, CandidateStatus as S, Role
from workflow.transitions import HR_ROLES, ApprovalRequired

MAX_INTERVIEWERS = 5
SCHEDULING_STATUSES = {S.APPROVED_FOR_INTERVIEW.value, S.INTERVIEW_PROPOSED.value, S.INTERVIEW_SCHEDULED.value}


def _require_hr(user: User) -> Role:
    role = Role(user.role)
    if role not in HR_ROLES:
        raise ApprovalRequired("Only HR recruiters or admins can arrange interviews.")
    return role


# ------------------------------------------------------------------ who interviews, and where
_KEEP = object()


def clean_availability(days, start: str | None, end: str | None) -> dict | None:
    """Validate what HR typed for an interviewer's free times. No days and no times = free at any working time (None)."""
    days = sorted({int(d) for d in (days or [])})
    if any(d < 0 or d > 6 for d in days):
        raise ValueError("Pick days from Monday to Sunday.")
    start, end = (start or "").strip(), (end or "").strip()
    if not days and not start and not end:
        return None
    start, end = start or "00:00", end or "23:59"
    try:
        lo = datetime.strptime(start, "%H:%M")
        hi = datetime.strptime(end, "%H:%M")
    except ValueError as exc:
        raise ValueError("Enter the free times like 10:00 and 17:00.") from exc
    if hi <= lo:
        raise ValueError("The 'free until' time must be after the 'free from' time.")
    return {"days": days, "start": start, "end": end}


def list_interviewers(session: Session, requisition_id: str) -> list[dict]:
    rows = session.scalars(select(Interviewer).where(Interviewer.requisition_id == requisition_id).order_by(Interviewer.created_at))
    return [{"id": r.interviewer_id, "name": r.name, "role": r.role, "email": r.email, "availability": r.availability} for r in rows]


def _windows(panel: list[dict]) -> list[dict]:
    return [{"name": p["name"], "availability": p.get("availability")} for p in panel]


def add_interviewer(session: Session, *, user: User, requisition_id: str, name: str, role: str, email: str,
                    availability: dict | None = None) -> Interviewer:
    _require_hr(user)
    if session.get(Requisition, requisition_id) is None:
        raise ValueError("That job no longer exists.")
    name, role = " ".join((name or "").split()), " ".join((role or "").split())
    if not 2 <= len(name) <= 80:
        raise ValueError("Enter the interviewer's name.")
    if len(role) > 80:
        raise ValueError("The role is too long (80 characters at most).")
    try:
        email = clean_address(email)
    except EmailError as exc:
        raise ValueError(str(exc)) from exc
    session.flush()
    existing = list_interviewers(session, requisition_id)
    if len(existing) >= MAX_INTERVIEWERS:
        raise ValueError(f"A job can have at most {MAX_INTERVIEWERS} interviewers.")
    if any(i["email"].lower() == email.lower() for i in existing):
        raise ValueError("That email address is already on this job's interviewer list.")
    row = Interviewer(requisition_id=requisition_id, name=name, role=role, email=email, availability=availability)
    session.add(row)
    session.flush()
    record_event(session, actor=user.user_id, actor_type="human", action="interviewer_added", entity_type="requisition",
                 entity_id=requisition_id, details={"interviewer_id": row.interviewer_id})
    return row


def update_interviewer(session: Session, *, user: User, interviewer_id: str, name: str, role: str, email: str,
                       availability=_KEEP) -> Interviewer:
    """Edit a person already on a job's interviewer list. Interviews already sent keep the details they were sent with."""
    _require_hr(user)
    row = session.get(Interviewer, interviewer_id)
    if row is None:
        raise ValueError("That interviewer was removed.")
    name, role = " ".join((name or "").split()), " ".join((role or "").split())
    if not 2 <= len(name) <= 80:
        raise ValueError("Enter the interviewer's name.")
    if len(role) > 80:
        raise ValueError("The role is too long (80 characters at most).")
    try:
        email = clean_address(email)
    except EmailError as exc:
        raise ValueError(str(exc)) from exc
    session.flush()
    if any(i["email"].lower() == email.lower() and i["id"] != interviewer_id for i in list_interviewers(session, row.requisition_id)):
        raise ValueError("That email address is already on this job's interviewer list.")
    row.name, row.role, row.email = name, role, email
    if availability is not _KEEP:
        row.availability = availability
    record_event(session, actor=user.user_id, actor_type="human", action="interviewer_edited", entity_type="requisition",
                 entity_id=row.requisition_id, details={"interviewer_id": interviewer_id})
    return row


def remove_interviewer(session: Session, *, user: User, interviewer_id: str) -> None:
    _require_hr(user)
    row = session.get(Interviewer, interviewer_id)
    if row is None:
        raise ValueError("That interviewer was already removed.")
    req_id = row.requisition_id
    session.delete(row)
    record_event(session, actor=user.user_id, actor_type="human", action="interviewer_removed", entity_type="requisition",
                 entity_id=req_id, details={"interviewer_id": interviewer_id})


def get_setup(session: Session, requisition_id: str) -> dict:
    row = session.get(InterviewSetup, requisition_id)
    return {"location": row.location if row else "", "duration_minutes": row.duration_minutes if row else 45}


def save_setup(session: Session, *, user: User, requisition_id: str, location: str, duration_minutes: int) -> None:
    _require_hr(user)
    if session.get(Requisition, requisition_id) is None:
        raise ValueError("That job no longer exists.")
    location = " ".join((location or "").split())[:200]
    if not 15 <= int(duration_minutes) <= 180:
        raise ValueError("The interview length must be between 15 and 180 minutes.")
    row = session.get(InterviewSetup, requisition_id)
    if row is None:
        session.add(InterviewSetup(requisition_id=requisition_id, location=location, duration_minutes=int(duration_minutes)))
    else:
        row.location, row.duration_minutes = location, int(duration_minutes)
    record_event(session, actor=user.user_id, actor_type="human", action="interview_setup_saved", entity_type="requisition",
                 entity_id=requisition_id, details={"duration_minutes": int(duration_minutes)})


# ------------------------------------------------------------------ moving a candidate to Cal-agent3
def _busy(session: Session, emails: set[str]) -> list[tuple[datetime, datetime]]:
    """Times when any of these interviewers already has an interview booked here."""
    out = []
    rows = session.scalars(select(Interview).where(Interview.status.in_(("proposed", "scheduled")), Interview.confirmed_slot.is_not(None)))
    for row in rows:
        booked = {i.get("email", "").lower() for i in (row.meeting_details or {}).get("interviewers", [])}
        if booked & emails:
            start = datetime.fromisoformat(row.confirmed_slot)
            out.append((start, start + timedelta(minutes=row.duration_minutes)))
    return out


def _job_busy(session: Session, requisition_id: str, exclude_candidate_id: str | None) -> list[tuple[datetime, datetime, str]]:
    """Interviews already booked for OTHER candidates of the same job: (start, end, candidate name)."""
    out = []
    rows = session.execute(select(Interview, Candidate).join(Candidate, Candidate.candidate_id == Interview.candidate_id)
                           .where(Candidate.requisition_id == requisition_id, Interview.status.in_(("proposed", "scheduled")),
                                  Interview.confirmed_slot.is_not(None)))
    for iv, cand in rows:
        if cand.candidate_id == exclude_candidate_id:
            continue
        start = datetime.fromisoformat(iv.confirmed_slot)
        out.append((start, start + timedelta(minutes=iv.duration_minutes), cand.name or "another candidate"))
    return out


def _clock(dt: datetime) -> str:
    return f"{dt:%I:%M %p}".lstrip("0")


def check_time(session: Session, *, requisition_id: str, start: datetime, duration: int, exclude_start: datetime | None = None,
               now: datetime | None = None, panel: list[dict] | None = None, candidate_id: str | None = None,
               enforce_hours: bool = True) -> dict:
    """Can this time be booked? Returns {"ok", "problems": [plain sentences], "warnings": [...], "suggestion": Slot | None}.
    Problems block booking: the time is in the past, earlier than the date the candidate said they are free from, clashes with
    another candidate of the same job, or clashes with one of the interviewers' other interviews. Warnings do not block.
    `panel` is the people interviewing this candidate (defaults to the job's saved interviewer list)."""
    cfg = get_settings()
    tz, shown = tz_for(cfg.interview_timezone)
    if start.tzinfo is None:
        raise ValueError("The time needs a timezone.")
    start = start.astimezone(tz)
    end = start + timedelta(minutes=duration)
    session.flush()
    if panel is None:
        panel = list_interviewers(session, requisition_id)
    problems: list[str] = []
    warnings: list[str] = []
    now = now or utcnow()
    if start <= now:
        problems.append("That time is in the past.")
    hours_msg = f"That is outside normal interview hours (Monday to Friday, {cfg.interview_day_start}:00-{cfg.interview_day_end}:00)."
    if start.weekday() > 4 or start.hour < cfg.interview_day_start or end.hour * 60 + end.minute > cfg.interview_day_end * 60:
        (problems if enforce_hours else warnings).append(hours_msg)
    if candidate_id:
        cand = session.get(Candidate, candidate_id)
        scr = latest_screening(session, candidate_id)
        stated = scr.candidate_stated_availability if scr else None
        if stated:
            called = scr.call_timestamp or utcnow()
            ref = (called if called.tzinfo else called.replace(tzinfo=timezone.utc)).astimezone(tz).date()  # SQLite drops the zone
            earliest = earliest_stated_date(stated.get("raw"), ref)
            first = (cand.name or "The candidate").split()[0]
            if earliest is not None and start.date() < earliest:
                problems.append(f"{first} said they are free from {earliest:%d %b}. Choose {earliest:%d %b} or a later date.")
            elif (note := stated_mismatch(stated, start)):
                warnings.append(note)
    busy_all: list[tuple[datetime, datetime]] = []
    for jb_start, jb_end, who in _job_busy(session, requisition_id, candidate_id):
        busy_all.append((jb_start, jb_end))
        if start < jb_end and end > jb_start:
            problems.append(f"That time clashes with {who}'s interview for the same role "
                            f"({jb_start.astimezone(tz):%a %d %b}, {_clock(jb_start.astimezone(tz))} to {_clock(jb_end.astimezone(tz))}).")
    for p in panel:
        theirs = [b for b in _busy(session, {p["email"].lower()}) if exclude_start is None or b[0] != exclude_start]
        busy_all += theirs
        if (why := window_problem(p.get("availability"), start, end)):
            problems.append(f"{p['name']} {why}.")
        clash = next((b for b in theirs if _overlaps(start, end, [b])), None)
        if clash:
            problems.append(f"{p['name']} already has an interview on {clash[0].astimezone(tz):%a %d %b} at {_clock(clash[0].astimezone(tz))}.")
    suggestion = None
    if problems:
        suggestion = find_slot(now=start - timedelta(hours=cfg.interview_notice_hours), tz=tz, availability=None, busy=busy_all,
                               duration=duration, day_start=cfg.interview_day_start, day_end=cfg.interview_day_end,
                               notice_hours=cfg.interview_notice_hours, days_ahead=cfg.interview_days_ahead, windows=_windows(panel))
        if suggestion is not None and suggestion.start <= now:
            suggestion = None
    return {"ok": not problems, "problems": problems, "warnings": warnings, "suggestion": suggestion, "timezone": shown}


def _clean_people(people: list[dict]) -> list[dict]:
    """Validate the interviewers typed in the approval pop-up. Returns [{name, role, email}]."""
    out, seen = [], set()
    for p in people:
        name, email = " ".join((p.get("name") or "").split()), (p.get("email") or "").strip()
        if not name and not email:
            continue  # an empty extra row
        if not 2 <= len(name) <= 80:
            raise ValueError("Enter the name of every interviewer.")
        try:
            email = clean_address(email)
        except EmailError as exc:
            raise ValueError(f"{name}: {exc}") from exc
        if email.lower() in seen:
            raise ValueError("The same interviewer email is listed twice.")
        seen.add(email.lower())
        out.append({"name": name, "role": " ".join((p.get("role") or "").split())[:80], "email": email})
    if not out:
        raise ValueError("Enter who will interview this candidate.")
    if len(out) > MAX_INTERVIEWERS:
        raise ValueError(f"At most {MAX_INTERVIEWERS} interviewers.")
    return out


def _panel_rows(session: Session, requisition_id: str, people: list[dict]) -> list[dict]:
    """Make sure each interviewer is on the job's saved list (so they can be picked again next time). Returns panel dicts with ids."""
    existing = {i["email"].lower(): i for i in list_interviewers(session, requisition_id)}
    out = []
    for p in people:
        row = existing.get(p["email"].lower())
        if row is None:
            made = Interviewer(requisition_id=requisition_id, name=p["name"], role=p["role"], email=p["email"], availability=None)
            session.add(made)
            session.flush()
            row = {"id": made.interviewer_id, "name": made.name, "role": made.role, "email": made.email, "availability": None}
        out.append({**row, "name": p["name"], "role": p["role"] or row.get("role", "")})
    return out


def schedule_interview(session: Session, *, candidate_id: str, user: User, cal: CalAgent, provider: EmailProvider,
                       interviewers: list[dict], location: str, start: datetime, duration: int = 45,
                       candidate_email: str | None = None, now: datetime | None = None) -> Interview:
    """HR approves the candidate for an onsite interview AND books it in one step: the time is checked (past, candidate's date,
    clashes), the candidate moves to 'approved for interview', then the invitations go to the candidate and the interviewers.
    Raises ValueError with nothing changed when something is wrong."""
    role = _require_hr(user)
    cand = session.get(Candidate, candidate_id)
    if cand is None:
        raise ValueError("That candidate no longer exists.")
    if cand.current_status not in (S.SCREENING_COMPLETED_HR_REVIEW.value, S.NEEDS_MANUAL_REVIEW.value, S.APPROVED_FOR_INTERVIEW.value):
        raise ValueError("This candidate is not ready for an interview yet.")
    people = _clean_people(interviewers)
    location = " ".join((location or "").split())[:200]
    if not location:
        raise ValueError("Enter where the interview will be (office address or meeting link).")
    if not 15 <= int(duration) <= 180:
        raise ValueError("The interview length must be between 15 and 180 minutes.")
    if not has_usable_email(cand):
        if not candidate_email:
            raise ValueError("This candidate has no email address, so the invitation cannot be sent. Enter it first.")
        try:
            cand.email = clean_address(candidate_email)
        except EmailError as exc:
            raise ValueError(str(exc)) from exc
    session.flush()
    check = check_time(session, requisition_id=cand.requisition_id, start=start, duration=int(duration), now=now, panel=people,
                       candidate_id=candidate_id, enforce_hours=False)
    if not check["ok"]:
        raise ValueError(" ".join(check["problems"]))
    panel = _panel_rows(session, cand.requisition_id, people)
    if cand.current_status != S.APPROVED_FOR_INTERVIEW.value:
        approve_candidate_for_interview(session, candidate_id=candidate_id, user=user)
    cfg = get_settings()
    tz, shown = tz_for(cfg.interview_timezone)
    start = start.astimezone(tz)
    job = session.get(Requisition, cand.requisition_id)
    plan = cal.plan_fixed(
        slot=Slot(start=start, end=start + timedelta(minutes=int(duration)), match="manual"), tz_name=shown,
        candidate_name=cand.name, candidate_email=cand.email.strip(), candidate_phone=cand.phone, job_title=job.title,
        duration=int(duration), location=location, interviewers=panel, hr_name=user.name or "")
    iso = start.isoformat()
    iv = Interview(
        candidate_id=candidate_id, interviewer_id=panel[0]["id"], proposed_slots=[iso], confirmed_slot=iso, timezone=shown,
        duration_minutes=int(duration),
        meeting_details={"location": location, "interviewers": panel, "match": "manual", "delivery": {}},
        email_draft={"candidate": list(plan.candidate_email), "interviewers": {k: list(v) for k, v in plan.interviewer_emails.items()}},
        approval_status="approved", approved_by=user.user_id, approved_at=utcnow(), send_status="not_sent", status="proposed")
    session.add(iv)
    session.flush()
    record_event(session, actor=user.user_id, actor_type="human", action="interview_booked_by_hr", entity_type="candidate",
                 entity_id=candidate_id, details={"interview_id": iv.interview_id, "interviewers": len(panel)})
    transition_candidate(session, cand, S.INTERVIEW_PROPOSED, actor=cal.actor_id, actor_type=ActorType.SYSTEM,
                         details={"interview_id": iv.interview_id})
    _send_all(session, iv, cand, user, role, provider)
    return iv


def move_to_cal(session: Session, *, candidate_id: str, user: User, cal: CalAgent, provider: EmailProvider,
                now: datetime | None = None) -> Interview:
    """Plan the interview and send the invitations. Raises ValueError (nothing changed) when something is missing."""
    role = _require_hr(user)
    cand = session.get(Candidate, candidate_id)
    if cand is None:
        raise ValueError("That candidate no longer exists.")
    if cand.current_status != S.APPROVED_FOR_INTERVIEW.value:
        raise ValueError("Only candidates approved for an onsite interview can be moved to Cal-agent3.")
    if not has_usable_email(cand):
        raise ValueError("This candidate has no valid email address, so the invitation cannot be sent. Add one first.")
    session.flush()
    panel = list_interviewers(session, cand.requisition_id)
    if not panel:
        raise ValueError("Add at least one interviewer for this job first.")
    setup = get_setup(session, cand.requisition_id)
    cfg = get_settings()
    scr = latest_screening(session, candidate_id)
    job = session.get(Requisition, cand.requisition_id)
    plan = cal.plan(
        candidate_name=cand.name, candidate_email=cand.email.strip(), candidate_phone=cand.phone, job_title=job.title,
        availability=(scr.candidate_stated_availability if scr else None), busy=_busy(session, {i["email"].lower() for i in panel}),
        duration=setup["duration_minutes"], location=setup["location"], interviewers=panel, hr_name=user.name or "",
        now=now or utcnow(), tz_name=cfg.interview_timezone, day_start=cfg.interview_day_start, day_end=cfg.interview_day_end,
        notice_hours=cfg.interview_notice_hours, days_ahead=cfg.interview_days_ahead, windows=_windows(panel))
    if plan is None:
        raise ValueError(f"No time was found in the next {cfg.interview_days_ahead} days when all interviewers are free together. "
                         "Widen someone's free days or hours, add another interviewer, or shorten the interview.")
    iso = plan.slot.start.isoformat()
    iv = Interview(
        candidate_id=candidate_id, interviewer_id=panel[0]["id"], proposed_slots=[iso], confirmed_slot=iso, timezone=plan.tz_name,
        duration_minutes=setup["duration_minutes"],
        meeting_details={"location": setup["location"], "interviewers": panel, "match": plan.slot.match, "delivery": {}},
        email_draft={"candidate": list(plan.candidate_email), "interviewers": {k: list(v) for k, v in plan.interviewer_emails.items()}},
        approval_status="approved", approved_by=user.user_id, approved_at=utcnow(), send_status="not_sent", status="proposed")
    session.add(iv)
    session.flush()
    record_event(session, actor=user.user_id, actor_type="human", action="moved_to_cal_agent", entity_type="candidate",
                 entity_id=candidate_id, details={"interview_id": iv.interview_id, "interviewers": len(panel)})
    transition_candidate(session, cand, S.INTERVIEW_PROPOSED, actor=cal.actor_id, actor_type=ActorType.SYSTEM,
                         details={"interview_id": iv.interview_id})
    _send_all(session, iv, cand, user, role, provider)
    return iv


def retry_send(session: Session, *, interview_id: str, user: User, provider: EmailProvider) -> Interview:
    """Send again whatever has not been delivered yet (e.g. after fixing the email settings)."""
    role = _require_hr(user)
    iv = session.get(Interview, interview_id)
    if iv is None:
        raise ValueError("That interview no longer exists.")
    cand = session.get(Candidate, iv.candidate_id)
    _send_all(session, iv, cand, user, role, provider)
    return iv


def _overlaps(start: datetime, end: datetime, busy: list[tuple[datetime, datetime]], buffer: int = 15) -> bool:
    pad = timedelta(minutes=buffer)
    return any(start < b_end + pad and end + pad > b_start for b_start, b_end in busy)


def reschedule(session: Session, *, interview_id: str, user: User, provider: EmailProvider, new_start: datetime | None = None,
               reason: str = "", now: datetime | None = None) -> Interview:
    """Move a sent interview to a new time (picked by Cal-agent3, or by HR) and email everyone the change."""
    role = _require_hr(user)
    iv = session.get(Interview, interview_id)
    cand = session.get(Candidate, iv.candidate_id) if iv else None
    if iv is None or cand is None:
        raise ValueError("That interview no longer exists.")
    if iv.status != "scheduled" or cand.current_status != S.INTERVIEW_SCHEDULED.value:
        raise ValueError("Only an interview whose invitation was sent can be rescheduled. If sending failed, use 'send again' instead.")
    md = dict(iv.meeting_details or {})
    panel = md.get("interviewers", [])
    cfg = get_settings()
    tz, shown = tz_for(iv.timezone or cfg.interview_timezone)
    now = now or utcnow()
    old = datetime.fromisoformat(iv.confirmed_slot)
    dur = iv.duration_minutes
    session.flush()
    others = [b for b in _busy(session, {p["email"].lower() for p in panel}) if b[0] != old]
    others += [(a_, b_) for a_, b_, _ in _job_busy(session, cand.requisition_id, cand.candidate_id)]
    if new_start is not None:
        if new_start.tzinfo is None:
            raise ValueError("The new time needs a timezone.")
        if new_start <= now:
            raise ValueError("The new time must be in the future.")
        if new_start == old:
            raise ValueError("That is the time already booked. Choose a different one.")
        check = check_time(session, requisition_id=cand.requisition_id, start=new_start, duration=dur, exclude_start=old, now=now,
                           panel=panel, candidate_id=cand.candidate_id, enforce_hours=False)
        if not check["ok"]:
            raise ValueError("That time does not work: " + " ".join(check["problems"]))
        start, match = new_start.astimezone(tz), "manual"
    else:
        scr = latest_screening(session, cand.candidate_id)
        slot = find_slot(now=now, tz=tz, availability=(scr.candidate_stated_availability if scr else None),
                         busy=others + [(old, old + timedelta(minutes=dur))], duration=dur, day_start=cfg.interview_day_start,
                         day_end=cfg.interview_day_end, notice_hours=cfg.interview_notice_hours, days_ahead=cfg.interview_days_ahead,
                         windows=_windows(panel))
        if slot is None:
            raise ValueError("No other free time was found for these interviewers in the next days.")
        start, match = slot.start, slot.match
    job = session.get(Requisition, cand.requisition_id)
    old_when, new_when = format_when(old.astimezone(tz), shown), format_when(start.astimezone(tz), shown)
    location = md.get("location", "")
    name = user.name or ""
    iso = start.isoformat()
    iv.email_draft = {
        "candidate": list(draft_candidate_change(candidate_name=cand.name, job_title=job.title, old_when=old_when, new_when=new_when,
                                                 duration=dur, location=location, interviewers=panel, hr_name=name, reason=reason)),
        "interviewers": {p["id"]: list(draft_interviewer_change(interviewer_name=p["name"], candidate_name=cand.name, job_title=job.title,
                                                                old_when=old_when, new_when=new_when, duration=dur, location=location,
                                                                hr_name=name)) for p in panel}}
    iv.proposed_slots = list(iv.proposed_slots or []) + [iso]
    iv.confirmed_slot, iv.send_status, iv.status, iv.sent_at = iso, "not_sent", "proposed", None
    md.update({"version": int(md.get("version", 1)) + 1, "match": match, "delivery": {}, "rescheduled_from": old.isoformat()})
    iv.meeting_details = md
    record_event(session, actor=user.user_id, actor_type="human", action="interview_rescheduled", entity_type="candidate",
                 entity_id=cand.candidate_id, details={"interview_id": iv.interview_id, "manual": new_start is not None})
    transition_candidate(session, cand, S.INTERVIEW_PROPOSED, actor=user.user_id, actor_type=ActorType.HUMAN, actor_role=role,
                         reason="Interview rescheduled", details={"interview_id": iv.interview_id})
    _send_all(session, iv, cand, user, role, provider)
    return iv


def cancel_interview(session: Session, *, interview_id: str, user: User, provider: EmailProvider, reason: str = "",
                     notify: bool = True, close_candidate: bool = False) -> Interview:
    """Cancel a booked interview. The candidate goes back to 'approved for interview' (to be scheduled again) or is closed."""
    role = _require_hr(user)
    iv = session.get(Interview, interview_id)
    cand = session.get(Candidate, iv.candidate_id) if iv else None
    if iv is None or cand is None:
        raise ValueError("That interview no longer exists.")
    if iv.status not in ("scheduled", "proposed"):
        raise ValueError("This interview is already cancelled.")
    if close_candidate and not (reason or "").strip():
        raise ValueError("Give a reason to close this candidate.")
    md = dict(iv.meeting_details or {})
    delivery = md.get("delivery") or {}
    cfg = get_settings()
    tz, shown = tz_for(iv.timezone or cfg.interview_timezone)
    when = format_when(datetime.fromisoformat(iv.confirmed_slot).astimezone(tz), shown)
    job = session.get(Requisition, cand.requisition_id)
    v = int(md.get("version", 1))
    cancel_results: dict = {}
    if notify:
        reply_to = reply_address()
        if (delivery.get("candidate") or {}).get("status") == "sent":  # only people who were actually told
            subj, body = draft_candidate_cancel(candidate_name=cand.name, job_title=job.title, when=when, hr_name=user.name or "",
                                                reason=reason, will_reschedule=not close_candidate)
            cancel_results["candidate"] = _deliver(session, iv=iv, suffix=f"cancel-candidate-v{v}", purpose="interview_cancellation_candidate",
                                                   to=cand.email.strip(), subject=subj, body=body, provider=provider, user=user,
                                                   reply_to=reply_to, recipient="candidate")
        for p in md.get("interviewers", []):
            if ((delivery.get("interviewers") or {}).get(p["id"]) or {}).get("status") == "sent":
                subj, body = draft_interviewer_cancel(interviewer_name=p["name"], candidate_name=cand.name, job_title=job.title,
                                                      when=when, hr_name=user.name or "")
                cancel_results[p["id"]] = _deliver(session, iv=iv, suffix=f"cancel-{p['id']}-v{v}", purpose="interview_cancellation_interviewer",
                                                   to=p["email"], subject=subj, body=body, provider=provider, user=user,
                                                   reply_to=reply_to, recipient="interviewer")
    md["cancelled"] = {"notified": notify, "results": cancel_results}
    iv.meeting_details = md
    iv.status = "cancelled"
    record_event(session, actor=user.user_id, actor_type="human", action="interview_cancelled", entity_type="candidate",
                 entity_id=cand.candidate_id, details={"interview_id": iv.interview_id, "notified": notify, "closed": close_candidate})
    if cand.current_status in (S.INTERVIEW_SCHEDULED.value, S.INTERVIEW_PROPOSED.value):
        target = S.CLOSED if close_candidate else S.APPROVED_FOR_INTERVIEW
        transition_candidate(session, cand, target, actor=user.user_id, actor_type=ActorType.HUMAN, actor_role=role,
                             reason=(reason or "Interview cancelled").strip(), details={"interview_id": iv.interview_id})
    return iv


def _deliver(session: Session, *, iv: Interview, suffix: str, purpose: str, to: str, subject: str, body: str,
             provider: EmailProvider, user: User, reply_to: str | None, recipient: str) -> dict:
    key = f"interview:{iv.interview_id}:{suffix}"
    session.flush()
    log = session.scalar(select(CommunicationLog).where(CommunicationLog.idempotency_key == key))
    if log is not None and log.delivery_status == "sent":
        return {"status": "sent", "error": None}
    if log is None:
        log = CommunicationLog(candidate_id=iv.candidate_id, channel="email", purpose=purpose, template_version="interview-v1",
                               idempotency_key=key, delivery_status="pending", is_simulated=bool(provider.simulated))
        session.add(log)
    log.is_simulated = bool(provider.simulated)
    try:
        res = provider.send(to=to, subject=subject, body=body, reply_to=reply_to)
        log.delivery_status, log.provider_reference, log.sent_at, log.error = "sent", res.reference, utcnow(), None
        out = {"status": "sent", "error": None}
    except EmailError as exc:
        log.delivery_status, log.error = "failed", {"message": str(exc)[:300]}
        out = {"status": "failed", "error": str(exc)[:300]}
    record_event(session, actor=user.user_id, actor_type="human", action="interview_email_" + out["status"], entity_type="candidate",
                 entity_id=iv.candidate_id, details={"interview_id": iv.interview_id, "recipient": recipient,
                                                     "communication_id": log.communication_id, "simulated": bool(provider.simulated)})
    return out


def _send_all(session: Session, iv: Interview, cand: Candidate, user: User, role: Role, provider: EmailProvider) -> None:
    reply_to = reply_address()
    md = dict(iv.meeting_details or {})
    drafts = iv.email_draft or {}
    delivery = dict(md.get("delivery") or {})

    subject, body = drafts["candidate"]
    v = int(md.get("version", 1))
    sfx = (lambda base: base if v == 1 else f"{base}-v{v}")
    delivery["candidate"] = _deliver(session, iv=iv, suffix=sfx("candidate"), purpose="interview_invitation_candidate", to=cand.email.strip(),
                                     subject=subject, body=body, provider=provider, user=user, reply_to=reply_to, recipient="candidate")
    people = {}
    for person in md.get("interviewers", []):
        subject, body = drafts["interviewers"][person["id"]]
        people[person["id"]] = _deliver(session, iv=iv, suffix=sfx(person["id"]), purpose="interview_invitation_interviewer",
                                        to=person["email"], subject=subject, body=body, provider=provider, user=user,
                                        reply_to=reply_to, recipient="interviewer")
    delivery["interviewers"] = people
    md["delivery"] = delivery
    iv.meeting_details = md  # reassigned so the JSON column is saved

    if delivery["candidate"]["status"] == "sent":
        iv.send_status = "sent" if all(p["status"] == "sent" for p in people.values()) else "partial"
        iv.sent_at = iv.sent_at or utcnow()
        iv.status = "scheduled"
        if cand.current_status == S.INTERVIEW_PROPOSED.value:  # GATE 3: the HR click authorised these invitations
            transition_candidate(session, cand, S.INTERVIEW_SCHEDULED, actor=user.user_id, actor_type=ActorType.HUMAN, actor_role=role,
                                 details={"interview_id": iv.interview_id})
    else:
        iv.send_status, iv.status = "failed", "proposed"


# ------------------------------------------------------------------ read model for the UI
def scheduling_rows(session: Session, requisition_id: str) -> list[dict]:
    cands = list(session.scalars(select(Candidate).where(Candidate.requisition_id == requisition_id,
                                                         Candidate.current_status.in_(SCHEDULING_STATUSES))
                                 .order_by(Candidate.updated_at)))
    rows = []
    for c in cands:
        scr = latest_screening(session, c.candidate_id)
        av = (scr.candidate_stated_availability or {}).get("raw") if scr else None
        iv = session.scalars(select(Interview).where(Interview.candidate_id == c.candidate_id)
                             .order_by(Interview.created_at.desc())).first()
        info = None
        if iv is not None:
            tz, shown = tz_for(iv.timezone or "UTC")
            when = format_when(datetime.fromisoformat(iv.confirmed_slot).astimezone(tz), shown) if iv.confirmed_slot else ""
            md = iv.meeting_details or {}
            delivery = md.get("delivery") or {}
            info = {"id": iv.interview_id, "status": iv.status, "when": when, "when_iso": iv.confirmed_slot, "location": md.get("location", ""), "duration": iv.duration_minutes,
                    "send_status": iv.send_status, "match": md.get("match"), "interviewers": md.get("interviewers", []),
                    "candidate_delivery": (delivery.get("candidate") or {}), "interviewer_delivery": delivery.get("interviewers") or {},
                    "simulated": _simulated(session, iv.interview_id)}
        rows.append({"candidate_id": c.candidate_id, "name": c.name or c.original_filename, "phone": c.phone, "email": c.email,
                     "status": c.current_status, "availability": av, "interview": info})
    return rows


def overview_rows(session: Session) -> list[dict]:
    """Everyone approved for an onsite interview, across all jobs (for the summary at the top of the page)."""
    out = []
    pairs = session.execute(select(Candidate, Requisition.title).join(Requisition, Requisition.requisition_id == Candidate.requisition_id)
                            .where(Candidate.current_status.in_(SCHEDULING_STATUSES)).order_by(Requisition.title, Candidate.updated_at))
    for c, title in pairs:
        iv = session.scalars(select(Interview).where(Interview.candidate_id == c.candidate_id)
                             .order_by(Interview.created_at.desc())).first()
        when = ""
        if iv is not None and iv.confirmed_slot:
            tz, shown = tz_for(iv.timezone or "UTC")
            when = format_when(datetime.fromisoformat(iv.confirmed_slot).astimezone(tz), shown)
        status = {S.APPROVED_FOR_INTERVIEW.value: "Waiting for Cal-agent3", S.INTERVIEW_PROPOSED.value: "Email sending failed",
                  S.INTERVIEW_SCHEDULED.value: "Invitation sent"}[c.current_status]
        out.append({"name": c.name or c.original_filename or "Unnamed candidate", "job": title, "email": c.email or "",
                    "phone": c.phone or "", "status": status, "when": when})
    return out


def _simulated(session: Session, interview_id: str) -> bool:
    row = session.scalars(select(CommunicationLog).where(CommunicationLog.idempotency_key.like(f"interview:{interview_id}:%"))).first()
    return bool(row and row.is_simulated)
