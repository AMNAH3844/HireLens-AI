"""Cal-agent3: turns 'HR approved this candidate for an onsite interview' into a concrete time and the emails for it.
Rule-based (no model needed): the slot comes from slot_finder and the emails from templates."""
from dataclasses import dataclass
from datetime import datetime

from agents.common.base_agent import BaseAgent
from agents.scheduling.email_drafter import draft_candidate_email, draft_interviewer_email, format_when
from agents.scheduling.slot_finder import Slot, find_slot, tz_for

OFFLINE_VERSION = "cal-offline-rules-v1"


@dataclass
class Plan:
    slot: Slot
    tz_name: str
    when: str
    candidate_email: tuple[str, str]
    interviewer_emails: dict[str, tuple[str, str]]  # keyed by interviewer id


class CalAgent(BaseAgent):
    name = "cal-agent3"

    @property
    def model_version(self) -> str:
        return OFFLINE_VERSION

    def plan(self, *, candidate_name: str | None, candidate_email: str, candidate_phone: str | None, job_title: str,
             availability: dict | None, busy: list, duration: int, location: str, interviewers: list[dict], hr_name: str,
             now: datetime, tz_name: str, day_start: int, day_end: int, notice_hours: int, days_ahead: int,
             windows: list[dict] | None = None) -> Plan | None:
        tz, shown = tz_for(tz_name)
        slot = find_slot(now=now, tz=tz, availability=availability, busy=busy, duration=duration, day_start=day_start,
                         day_end=day_end, notice_hours=notice_hours, days_ahead=days_ahead, windows=windows)
        if slot is None:
            return None
        when = format_when(slot.start, shown)
        cand = draft_candidate_email(candidate_name=candidate_name, job_title=job_title, when=when, duration=duration,
                                     location=location, interviewers=interviewers, hr_name=hr_name)
        panel = {i["id"]: draft_interviewer_email(
            interviewer_name=i["name"], candidate_name=candidate_name, candidate_email=candidate_email,
            candidate_phone=candidate_phone, job_title=job_title, when=when, duration=duration, location=location,
            panel=interviewers, hr_name=hr_name) for i in interviewers}
        return Plan(slot=slot, tz_name=shown, when=when, candidate_email=cand, interviewer_emails=panel)

    def plan_fixed(self, *, slot: Slot, tz_name: str, candidate_name: str | None, candidate_email: str, candidate_phone: str | None,
                   job_title: str, duration: int, location: str, interviewers: list[dict], hr_name: str) -> Plan:
        """The time was chosen by HR: only write the emails for it."""
        when = format_when(slot.start, tz_name)
        cand = draft_candidate_email(candidate_name=candidate_name, job_title=job_title, when=when, duration=duration,
                                     location=location, interviewers=interviewers, hr_name=hr_name)
        panel = {i["id"]: draft_interviewer_email(
            interviewer_name=i["name"], candidate_name=candidate_name, candidate_email=candidate_email,
            candidate_phone=candidate_phone, job_title=job_title, when=when, duration=duration, location=location,
            panel=interviewers, hr_name=hr_name) for i in interviewers}
        return Plan(slot=slot, tz_name=tz_name, when=when, candidate_email=cand, interviewer_emails=panel)
