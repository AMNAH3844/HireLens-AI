"""Cal-agent3 on a real (in-memory) database: interviewers per job, planning, emails to everyone, gates, audit, cleanup."""
from datetime import datetime, timezone

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

import db.models  # noqa: F401
from agents.scheduling.cal_agent import CalAgent
from agents.scoring.agent import ScoutAgent
from agents.scoring.rubric import load_default_rubric
from app.services import candidate_service as cs
from app.services import requisition_service as rs
from app.services import scheduling_service as sch
from app.services import screening_service as ss
from app.services import user_service as us
from db.base import Base
from db.models import AuditEvent, CommunicationLog, Interview, Interviewer
from integrations.email.base import EmailError
from integrations.email.mock_email import MockEmail
from workflow.states import CandidateStatus as S
from workflow.transitions import ApprovalRequired

cal = CalAgent(None)
NOW = datetime(2026, 11, 8, 10, 0, tzinfo=timezone.utc)


@pytest.fixture()
def env(tmp_path, monkeypatch, resumes):
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        user = us.ensure_demo_user(s)
        req = rs.create_requisition(
            s, user=user, title="Backend Python Developer", job_description="Build REST APIs.",
            required_skills=["Python", "FastAPI"], preferred_skills=[], min_experience_years=3,
            work_arrangement=None, location=None, weights=load_default_rubric()["weights"], rubric_justification="d")
        s.flush()
        name = "ayesha_khan_strong_backend.docx"
        out = cs.process_resume(s, requisition=req, filename=name, data=(resumes / name).read_bytes(), user=user, scout=ScoutAgent(None))
        s.flush()
        cand = s.get(db.models.Candidate, out.candidate_id)
        cand.email = "ayesha.private@example.com"
        cand.current_status = S.APPROVED_FOR_INTERVIEW.value  # as if HR approved it on the Screening page
        s.flush()
        yield s, user, cand, req


def add_panel(s, user, req):
    sch.add_interviewer(s, user=user, requisition_id=req.requisition_id, name="Sara Khan", role="Engineering Manager", email="sara@company.com")
    sch.add_interviewer(s, user=user, requisition_id=req.requisition_id, name="Omar Ali", role="Tech Lead", email="omar@company.com")


def test_interviewers_are_per_job_validated_and_capped(env):
    s, user, cand, req = env
    add_panel(s, user, req)
    assert [i["name"] for i in sch.list_interviewers(s, req.requisition_id)] == ["Sara Khan", "Omar Ali"]
    for bad in (dict(name="S", role="", email="a@b.com"), dict(name="Sara", role="", email="not-an-email"),
                dict(name="Sara K", role="", email="SARA@company.com")):
        with pytest.raises(ValueError):
            sch.add_interviewer(s, user=user, requisition_id=req.requisition_id, **bad)
    for i in range(3):
        sch.add_interviewer(s, user=user, requisition_id=req.requisition_id, name=f"Person {i}", role="", email=f"p{i}@company.com")
    with pytest.raises(ValueError, match="at most"):
        sch.add_interviewer(s, user=user, requisition_id=req.requisition_id, name="One More", role="", email="x@company.com")
    sch.remove_interviewer(s, user=user, interviewer_id=sch.list_interviewers(s, req.requisition_id)[0]["id"])
    s.flush()
    assert len(sch.list_interviewers(s, req.requisition_id)) == 4
    with pytest.raises(ValueError):
        sch.save_setup(s, user=user, requisition_id=req.requisition_id, location="HQ", duration_minutes=5)
    sch.save_setup(s, user=user, requisition_id=req.requisition_id, location="Office 4, Lahore", duration_minutes=60)
    assert sch.get_setup(s, req.requisition_id) == {"location": "Office 4, Lahore", "duration_minutes": 60}


def test_cannot_move_without_interviewers_or_candidate_email(env):
    s, user, cand, req = env
    mail = MockEmail()
    with pytest.raises(ValueError, match="at least one interviewer"):
        sch.move_to_cal(s, candidate_id=cand.candidate_id, user=user, cal=cal, provider=mail, now=NOW)
    add_panel(s, user, req)
    cand.email = None
    with pytest.raises(ValueError, match="email"):
        sch.move_to_cal(s, candidate_id=cand.candidate_id, user=user, cal=cal, provider=mail, now=NOW)
    assert cand.current_status == S.APPROVED_FOR_INTERVIEW.value and not mail.sent


def test_move_to_cal_emails_candidate_and_every_interviewer_and_schedules(env):
    s, user, cand, req = env
    add_panel(s, user, req)
    sch.save_setup(s, user=user, requisition_id=req.requisition_id, location="Office 4, Lahore", duration_minutes=45)
    mail = MockEmail()
    iv = sch.move_to_cal(s, candidate_id=cand.candidate_id, user=user, cal=cal, provider=mail, now=NOW)
    s.flush()
    assert cand.current_status == S.INTERVIEW_SCHEDULED.value and iv.status == "scheduled" and iv.send_status == "sent"
    assert sorted(m["to"] for m in mail.sent) == ["ayesha.private@example.com", "omar@company.com", "sara@company.com"]
    cand_mail = next(m for m in mail.sent if m["to"].startswith("ayesha"))
    assert iv.email_draft["candidate"][0] in cand_mail["subject"] or "Interview" in cand_mail["subject"]
    assert "Office 4, Lahore" in cand_mail["body"] and "Sara Khan" in cand_mail["body"]
    assert iv.confirmed_slot and iv.approved_by == user.user_id
    logs = list(s.scalars(select(CommunicationLog).where(CommunicationLog.candidate_id == cand.candidate_id)))
    assert len([log for log in logs if log.purpose.startswith("interview_invitation")]) == 3 and all(log.is_simulated for log in logs)
    events = list(s.scalars(select(AuditEvent).where(AuditEvent.entity_id == cand.candidate_id)))
    assert {"moved_to_cal_agent", "interview_email_sent", "status_changed"} <= {e.action for e in events}
    blob = " ".join(str(e.details) for e in events)
    assert "ayesha.private" not in blob and "sara@company" not in blob and "Office 4" not in blob
    with pytest.raises(ValueError, match="approved for an onsite interview"):
        sch.move_to_cal(s, candidate_id=cand.candidate_id, user=user, cal=cal, provider=mail, now=NOW)  # no double booking


def test_same_interviewers_are_never_double_booked(env, resumes):
    s, user, cand, req = env
    add_panel(s, user, req)
    other = cs.process_resume(s, requisition=req, filename="bilal_ahmed_skills_listed_only.docx",
                              data=(resumes / "bilal_ahmed_skills_listed_only.docx").read_bytes(), user=user, scout=ScoutAgent(None))
    s.flush()
    c2 = s.get(db.models.Candidate, other.candidate_id)
    c2.current_status, c2.email = S.APPROVED_FOR_INTERVIEW.value, "bilal.private@example.com"
    mail = MockEmail()
    a = sch.move_to_cal(s, candidate_id=cand.candidate_id, user=user, cal=cal, provider=mail, now=NOW)
    s.flush()
    b = sch.move_to_cal(s, candidate_id=c2.candidate_id, user=user, cal=cal, provider=mail, now=NOW)
    s.flush()
    sa, sb = datetime.fromisoformat(a.confirmed_slot), datetime.fromisoformat(b.confirmed_slot)
    assert abs((sb - sa).total_seconds()) >= 45 * 60 + 15 * 60


def test_failed_candidate_email_keeps_the_interview_proposed_and_retry_finishes_it(env):
    s, user, cand, req = env
    add_panel(s, user, req)

    class Down(MockEmail):
        def send(self, **kw): raise EmailError("The email server refused the login.")

    iv = sch.move_to_cal(s, candidate_id=cand.candidate_id, user=user, cal=cal, provider=Down(), now=NOW)
    s.flush()
    assert cand.current_status == S.INTERVIEW_PROPOSED.value and iv.send_status == "failed"
    rows = sch.scheduling_rows(s, req.requisition_id)
    assert rows[0]["interview"]["candidate_delivery"]["status"] == "failed" and "refused" in rows[0]["interview"]["candidate_delivery"]["error"]
    good = MockEmail()
    sch.retry_send(s, interview_id=iv.interview_id, user=user, provider=good)
    s.flush()
    assert cand.current_status == S.INTERVIEW_SCHEDULED.value and iv.send_status == "sent" and len(good.sent) == 3
    sch.retry_send(s, interview_id=iv.interview_id, user=user, provider=good)  # nothing is sent twice
    assert len(good.sent) == 3


def test_only_hr_can_move_candidates(env):
    s, user, cand, req = env
    add_panel(s, user, req)
    hm = us.ensure_demo_user(s)
    hm.role = "hiring_manager"
    with pytest.raises(ApprovalRequired):
        sch.move_to_cal(s, candidate_id=cand.candidate_id, user=hm, cal=cal, provider=MockEmail(), now=NOW)
    with pytest.raises(ApprovalRequired):
        sch.add_interviewer(s, user=hm, requisition_id=req.requisition_id, name="Zed Zed", role="", email="z@company.com")


def test_deleting_a_job_removes_its_interviewers_and_setup(env):
    from app.services.deletion_service import delete_requisition
    s, user, cand, req = env
    add_panel(s, user, req)
    sch.save_setup(s, user=user, requisition_id=req.requisition_id, location="HQ", duration_minutes=45)
    delete_requisition(s, requisition_id=req.requisition_id, user=user)
    s.flush()
    assert not list(s.scalars(select(Interviewer))) and not list(s.scalars(select(Interview)))
    assert ss.latest_screening(s, cand.candidate_id) is None


def test_interviewer_can_be_edited_and_overview_lists_everyone_approved(env):
    s, user, cand, req = env
    add_panel(s, user, req)
    first = sch.list_interviewers(s, req.requisition_id)[0]
    sch.update_interviewer(s, user=user, interviewer_id=first["id"], name="Sara K. Khan", role="Director", email="sara.new@company.com")
    s.flush()
    assert sch.list_interviewers(s, req.requisition_id)[0]["email"] == "sara.new@company.com"
    with pytest.raises(ValueError, match="already"):
        sch.update_interviewer(s, user=user, interviewer_id=first["id"], name="Sara", role="", email="omar@company.com")
    with pytest.raises(ValueError):
        sch.update_interviewer(s, user=user, interviewer_id=first["id"], name="Sara", role="", email="bad")
    rows = sch.overview_rows(s)
    assert rows[0]["job"] == "Backend Python Developer" and rows[0]["status"] == "Waiting for Cal-agent3" and rows[0]["email"]
    sch.move_to_cal(s, candidate_id=cand.candidate_id, user=user, cal=cal, provider=MockEmail(), now=NOW)
    s.flush()
    done = sch.overview_rows(s)[0]
    assert done["status"] == "Invitation sent" and "2026" in done["when"]


def _scheduled(env, mail):
    s, user, cand, req = env
    add_panel(s, user, req)
    iv = sch.move_to_cal(s, candidate_id=cand.candidate_id, user=user, cal=cal, provider=mail, now=NOW)
    s.flush()
    return iv


def test_reschedule_auto_picks_a_different_time_and_emails_everyone(env):
    s, user, cand, req = env
    mail = MockEmail()
    iv = _scheduled(env, mail)
    old = iv.confirmed_slot
    mail.sent.clear()
    sch.reschedule(s, interview_id=iv.interview_id, user=user, provider=mail, reason="Interviewer unavailable", now=NOW)
    s.flush()
    assert iv.confirmed_slot != old and cand.current_status == S.INTERVIEW_SCHEDULED.value and iv.status == "scheduled"
    assert sorted(m["to"] for m in mail.sent) == ["ayesha.private@example.com", "omar@company.com", "sara@company.com"]
    body = next(m for m in mail.sent if m["to"].startswith("ayesha"))["body"]
    assert "NEW time" in body and "Interviewer unavailable" in body
    assert len(list(s.scalars(select(CommunicationLog).where(CommunicationLog.candidate_id == cand.candidate_id)))) == 6
    assert len(iv.proposed_slots) == 2


def test_manual_reschedule_checks_conflicts_and_the_past(env):
    s, user, cand, req = env
    mail = MockEmail()
    iv = _scheduled(env, mail)
    old = datetime.fromisoformat(iv.confirmed_slot)
    with pytest.raises(ValueError, match="future"):
        sch.reschedule(s, interview_id=iv.interview_id, user=user, provider=mail, new_start=NOW.replace(day=1), now=NOW)
    with pytest.raises(ValueError, match="already booked"):
        sch.reschedule(s, interview_id=iv.interview_id, user=user, provider=mail, new_start=old, now=NOW)
    later = old.replace(day=old.day + 2)
    sch.reschedule(s, interview_id=iv.interview_id, user=user, provider=mail, new_start=later, now=NOW)
    s.flush()
    assert datetime.fromisoformat(iv.confirmed_slot) == later


def test_cancel_notifies_and_returns_the_candidate_to_the_approved_list_or_closes_them(env):
    s, user, cand, req = env
    mail = MockEmail()
    iv = _scheduled(env, mail)
    mail.sent.clear()
    sch.cancel_interview(s, interview_id=iv.interview_id, user=user, provider=mail, reason="Role on hold")
    s.flush()
    assert iv.status == "cancelled" and cand.current_status == S.APPROVED_FOR_INTERVIEW.value and len(mail.sent) == 3
    assert "cancelled" in mail.sent[0]["subject"].lower()
    with pytest.raises(ValueError, match="already cancelled"):
        sch.cancel_interview(s, interview_id=iv.interview_id, user=user, provider=mail)
    again = sch.move_to_cal(s, candidate_id=cand.candidate_id, user=user, cal=cal, provider=mail, now=NOW)  # can be scheduled again
    s.flush()
    assert again.interview_id != iv.interview_id and cand.current_status == S.INTERVIEW_SCHEDULED.value
    with pytest.raises(ValueError, match="reason"):
        sch.cancel_interview(s, interview_id=again.interview_id, user=user, provider=mail, close_candidate=True)
    sch.cancel_interview(s, interview_id=again.interview_id, user=user, provider=mail, reason="Withdrew", notify=False, close_candidate=True)
    s.flush()
    assert cand.current_status == S.CLOSED.value


def test_replies_are_matched_to_known_candidates_and_interviewers_only(env):
    from datetime import datetime as dt

    from app.services import reply_service as rps
    from integrations.email.imap_reader import Reply
    s, user, cand, req = env
    add_panel(s, user, req)
    s.flush()
    senders = rps.known_senders(s)
    assert senders["ayesha.private@example.com"]["kind"] == "candidate" and senders["sara@company.com"]["kind"] == "interviewer"
    mk = lambda a: Reply(uid=a, from_addr=a, from_name="", subject="Re", date=dt.now(), body="ok", refs=("m1",))  # noqa: E731
    rows = rps.match_replies([mk("ayesha.private@example.com"), mk("sara@company.com"), mk("stranger@spam.com")], senders, {"m1"})
    assert [r["kind"] for r in rows] == ["candidate", "interviewer"] and rows[0]["candidate_id"] == cand.candidate_id


def test_every_email_asks_for_replies_to_the_real_mailbox_not_the_demo_user(env, monkeypatch):
    from app.services import outreach_service as osvc
    monkeypatch.setenv("EMAIL_FROM", "amnaarif82960@gmail.com")
    s, user, cand, req = env
    add_panel(s, user, req)
    mail = MockEmail()
    sch.move_to_cal(s, candidate_id=cand.candidate_id, user=user, cal=cal, provider=mail, now=NOW)
    osvc.send_availability_email(s, candidate_id=cand.candidate_id, user=user, provider=mail, subject="Hi", body="Body", reason="no_phone",
                                 confirm_resend=True)
    assert len(mail.sent) == 4 and {m["reply_to"] for m in mail.sent} == {"amnaarif82960@gmail.com"}


def test_hr_can_reply_to_a_candidate_and_an_interviewer_but_not_a_stranger(env):
    from app.services import reply_service as rps

    s, user, cand, req = env
    add_panel(s, user, req)
    mailer = MockEmail()
    out = rps.send_reply(s, user=user, provider=mailer, to=cand.email, subject="Re: Interview", body="Thank you, see you then.")
    assert out["status"] == "sent" and mailer.sent[-1]["to"] == cand.email
    s.flush()
    logs = s.scalars(select(CommunicationLog).where(CommunicationLog.purpose == "hr_reply")).all()
    assert len(logs) == 1 and logs[0].candidate_id == cand.candidate_id and logs[0].provider_reference
    assert rps.send_reply(s, user=user, provider=mailer, to="sara@company.com", subject="Re: Panel", body="Noted.")["status"] == "sent"
    with pytest.raises(ValueError):
        rps.send_reply(s, user=user, provider=mailer, to="stranger@example.com", subject="Hi", body="Hello")
    with pytest.raises(ValueError):
        rps.send_reply(s, user=user, provider=mailer, to=cand.email, subject="Re: x", body="   ")
    events = s.scalars(select(AuditEvent).where(AuditEvent.action == "reply_sent")).all()
    assert len(events) == 2 and all(cand.email not in str(e.details) for e in events)
