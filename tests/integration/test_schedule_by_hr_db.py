"""HR approves a finished screening AND books the interview in one step (name/email/place/date/time typed by HR).
Checks: emails go out, past times / candidate's date / clashes with another candidate of the same job are refused."""
from datetime import datetime, timedelta

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import select

import db.models
from agents.scheduling.slot_finder import tz_for
from agents.scoring.agent import ScoutAgent
from app.core.config import get_settings
from app.services import candidate_service as cs
from app.services import scheduling_service as sch
from db.models import AuditEvent, Screening
from integrations.email.mock_email import MockEmail
from workflow.states import CandidateStatus as S

from tests.integration.test_scheduling_db import NOW, cal, env  # noqa: F401

SARA = [{"name": "Sara Khan", "email": "sara@company.com", "role": "Engineering Manager"}]


def at(day: int, hour: int, minute: int = 0) -> datetime:
    tz, _ = tz_for(get_settings().interview_timezone)
    return datetime(2026, 11, day, hour, minute, tzinfo=tz)


def book(s, user, cand, start, mail=None, people=SARA, **kw):
    return sch.schedule_interview(s, candidate_id=cand.candidate_id, user=user, cal=cal, provider=mail or MockEmail(), interviewers=people,
                                  location=kw.pop("location", "Office 4, Lahore"), start=start, duration=45, now=NOW, **kw)


def test_hr_approval_books_the_time_and_emails_everyone(env):
    s, user, cand, req = env
    cand.current_status = S.SCREENING_COMPLETED_HR_REVIEW.value
    mail = MockEmail()
    iv = book(s, user, cand, at(10, 11), mail)
    s.flush()
    assert cand.current_status == S.INTERVIEW_SCHEDULED.value and iv.status == "scheduled"
    assert sorted(m["to"] for m in mail.sent) == ["ayesha.private@example.com", "sara@company.com"]
    assert "Office 4, Lahore" in next(m for m in mail.sent if m["to"].startswith("ayesha"))["body"]
    assert any(i["email"] == "sara@company.com" for i in sch.list_interviewers(s, req.requisition_id))  # remembered for next time
    blob = " ".join(str(e.details) for e in s.scalars(select(AuditEvent).where(AuditEvent.entity_id == cand.candidate_id)))
    assert "sara@company" not in blob and "ayesha.private" not in blob and "Office 4" not in blob


@pytest.mark.parametrize("people,location,msg", [
    ([], "HQ", "who will interview"), ([{"name": "S", "email": "a@b.com"}], "HQ", "name"),
    ([{"name": "Sara", "email": "nope"}], "HQ", None), (SARA, "", "where")])
def test_incomplete_details_are_refused_and_nothing_changes(env, people, location, msg):
    s, user, cand, req = env
    cand.current_status = S.SCREENING_COMPLETED_HR_REVIEW.value
    with pytest.raises(ValueError, match=msg):
        book(s, user, cand, at(10, 11), people=people, location=location)
    assert cand.current_status == S.SCREENING_COMPLETED_HR_REVIEW.value


def test_a_time_in_the_past_is_refused(env):
    s, user, cand, req = env
    cand.current_status = S.SCREENING_COMPLETED_HR_REVIEW.value
    with pytest.raises(ValueError, match="past"):
        book(s, user, cand, at(7, 11))


def test_date_before_the_one_the_candidate_gave_is_refused(env):
    s, user, cand, req = env
    cand.current_status = S.SCREENING_COMPLETED_HR_REVIEW.value
    s.add(Screening(candidate_id=cand.candidate_id, call_status="completed", consent_status="given", is_simulated=True, attempt_number=1,
                    questions=[], transcript=[], dialogue_state={}, flags=[], answers=[], call_timestamp=NOW,
                    candidate_stated_availability={"raw": "I am free from 12 Nov", "days": [], "flexible": False}))
    s.flush()
    with pytest.raises(ValueError, match="12 Nov or a later date"):
        book(s, user, cand, at(10, 11))
    assert cand.current_status == S.SCREENING_COMPLETED_HR_REVIEW.value
    book(s, user, cand, at(12, 11))          # the date they gave is fine
    assert cand.current_status == S.INTERVIEW_SCHEDULED.value


def test_clash_with_another_candidate_for_the_same_role_is_refused_with_a_suggestion(env, resumes):
    s, user, cand, req = env
    other = cs.process_resume(s, requisition=req, filename="bilal_ahmed_skills_listed_only.docx",
                              data=(resumes / "bilal_ahmed_skills_listed_only.docx").read_bytes(), user=user, scout=ScoutAgent(None))
    s.flush()
    c2 = s.get(db.models.Candidate, other.candidate_id)
    c2.current_status, c2.email = S.SCREENING_COMPLETED_HR_REVIEW.value, "bilal.private@example.com"
    cand.current_status = S.SCREENING_COMPLETED_HR_REVIEW.value
    book(s, user, cand, at(10, 11))
    s.flush()
    # a different interviewer, but the same role: still a clash
    with pytest.raises(ValueError, match="clashes with .*same role"):
        book(s, user, c2, at(10, 11, 30), people=[{"name": "Omar Ali", "email": "omar@company.com"}])
    check = sch.check_time(s, requisition_id=req.requisition_id, start=at(10, 11, 30), duration=45, now=NOW,
                           panel=[{"name": "Omar Ali", "email": "omar@company.com", "availability": None}],
                           candidate_id=c2.candidate_id, enforce_hours=False)
    assert not check["ok"] and check["suggestion"] is not None and check["suggestion"].start >= at(10, 11) + timedelta(minutes=45)
    assert c2.current_status == S.SCREENING_COMPLETED_HR_REVIEW.value
    book(s, user, c2, at(10, 14), people=[{"name": "Omar Ali", "email": "omar@company.com"}])   # a free time works
    assert c2.current_status == S.INTERVIEW_SCHEDULED.value


def test_same_interviewer_cannot_be_in_two_places_even_for_another_job_candidate(env, resumes):
    s, user, cand, req = env
    cand.current_status = S.SCREENING_COMPLETED_HR_REVIEW.value
    book(s, user, cand, at(10, 11))
    s.flush()
    check = sch.check_time(s, requisition_id=req.requisition_id, start=at(10, 11, 15), duration=45, now=NOW,
                           panel=[{"name": "Sara Khan", "email": "sara@company.com", "availability": None}], candidate_id="someone-else")
    assert not check["ok"] and any("Sara Khan" in p for p in check["problems"])


def test_reschedule_only_uses_this_interviews_people(env):
    s, user, cand, req = env
    cand.current_status = S.SCREENING_COMPLETED_HR_REVIEW.value
    mail = MockEmail()
    iv = book(s, user, cand, at(10, 11), mail)
    s.flush()
    sch.reschedule(s, interview_id=iv.interview_id, user=user, provider=mail, new_start=at(11, 15), now=NOW)
    assert datetime.fromisoformat(iv.confirmed_slot) == at(11, 15)
