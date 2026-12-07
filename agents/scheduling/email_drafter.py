"""Plain, polite interview emails. Written from templates so every word is predictable; HR can see them on the card."""
from datetime import datetime


def format_when(start: datetime, tz_name: str) -> str:
    hour = start.hour % 12 or 12
    ampm = "AM" if start.hour < 12 else "PM"
    return f"{start.strftime('%A')}, {start.day} {start.strftime('%B %Y')} at {hour}:{start.minute:02d} {ampm} ({tz_name})"


def _people(interviewers: list[dict]) -> str:
    return "\n".join(f"  - {i['name']}" + (f", {i['role']}" if i.get("role") else "") for i in interviewers)


def draft_candidate_email(*, candidate_name: str | None, job_title: str, when: str, duration: int, location: str,
                          interviewers: list[dict], hr_name: str) -> tuple[str, str]:
    hello = f"Hello {candidate_name.split()[0]}," if candidate_name and candidate_name.strip() else "Hello,"
    where = location.strip() or "We will confirm the location shortly."
    body = (f"{hello}\n\nThank you for your time on the phone. We would like to invite you to an onsite interview for the "
            f"{job_title} role.\n\n"
            f"When: {when}\nHow long: about {duration} minutes\nWhere: {where}\n\n"
            f"You will meet:\n{_people(interviewers)}\n\n"
            "Please reply to this email to confirm, or to suggest another time if this one does not work for you.\n\n"
            f"Kind regards,\n{hr_name or 'The recruiting team'}")
    return f"Interview invitation: {job_title}", body


def draft_interviewer_email(*, interviewer_name: str, candidate_name: str | None, candidate_email: str, candidate_phone: str | None,
                            job_title: str, when: str, duration: int, location: str, panel: list[dict], hr_name: str) -> tuple[str, str]:
    where = location.strip() or "Location to be confirmed"
    others = [i for i in panel if i["name"] != interviewer_name]
    body = (f"Hello {interviewer_name.split()[0]},\n\nAn interview has been arranged for the {job_title} role.\n\n"
            f"Candidate: {candidate_name or 'Name not available'}\n"
            f"Candidate email: {candidate_email}\nCandidate phone: {candidate_phone or 'not available'}\n\n"
            f"When: {when}\nHow long: about {duration} minutes\nWhere: {where}\n"
            + (f"\nAlso interviewing:\n{_people(others)}\n" if others else "")
            + "\nThe candidate has received the same details by email. If this time does not work for you, please tell "
              f"{hr_name or 'the recruiting team'} as soon as possible.\n\n"
              f"Kind regards,\n{hr_name or 'The recruiting team'}")
    return f"Interview scheduled: {candidate_name or 'candidate'} for {job_title}", body


def draft_candidate_change(*, candidate_name: str | None, job_title: str, old_when: str, new_when: str, duration: int, location: str,
                           interviewers: list[dict], hr_name: str, reason: str = "") -> tuple[str, str]:
    hello = f"Hello {candidate_name.split()[0]}," if candidate_name and candidate_name.strip() else "Hello,"
    why = f" ({reason.strip()})" if reason and reason.strip() else ""
    body = (f"{hello}\n\nWe need to change the time of your interview for the {job_title} role{why}. Sorry for the inconvenience.\n\n"
            f"Previous time: {old_when}\nNEW time: {new_when}\nHow long: about {duration} minutes\n"
            f"Where: {location.strip() or 'We will confirm the location shortly.'}\n\nYou will meet:\n{_people(interviewers)}\n\n"
            "Please reply to this email to confirm the new time, or to suggest another one.\n\n"
            f"Kind regards,\n{hr_name or 'The recruiting team'}")
    return f"New interview time: {job_title}", body


def draft_interviewer_change(*, interviewer_name: str, candidate_name: str | None, job_title: str, old_when: str, new_when: str,
                             duration: int, location: str, hr_name: str) -> tuple[str, str]:
    body = (f"Hello {interviewer_name.split()[0]},\n\nThe interview with {candidate_name or 'the candidate'} for the {job_title} role "
            f"has been moved.\n\nPrevious time: {old_when}\nNEW time: {new_when}\nHow long: about {duration} minutes\n"
            f"Where: {location.strip() or 'Location to be confirmed'}\n\nThe candidate has been told. If the new time does not work for "
            f"you, please tell {hr_name or 'the recruiting team'} as soon as possible.\n\nKind regards,\n{hr_name or 'The recruiting team'}")
    return f"Interview moved: {candidate_name or 'candidate'} for {job_title}", body


def draft_candidate_cancel(*, candidate_name: str | None, job_title: str, when: str, hr_name: str, reason: str = "",
                           will_reschedule: bool = True) -> tuple[str, str]:
    hello = f"Hello {candidate_name.split()[0]}," if candidate_name and candidate_name.strip() else "Hello,"
    why = f" {reason.strip()}" if reason and reason.strip() else ""
    follow = " We will contact you soon with a new time." if will_reschedule else ""
    body = (f"{hello}\n\nWe are sorry to tell you that your interview for the {job_title} role on {when} has been cancelled.{why}"
            f"{follow}\n\nKind regards,\n{hr_name or 'The recruiting team'}")
    return f"Interview cancelled: {job_title}", body


def draft_interviewer_cancel(*, interviewer_name: str, candidate_name: str | None, job_title: str, when: str, hr_name: str) -> tuple[str, str]:
    body = (f"Hello {interviewer_name.split()[0]},\n\nThe interview with {candidate_name or 'the candidate'} for the {job_title} role "
            f"on {when} has been cancelled. Please remove it from your calendar.\n\nKind regards,\n{hr_name or 'The recruiting team'}")
    return f"Interview cancelled: {candidate_name or 'candidate'} for {job_title}", body
