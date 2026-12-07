"""Echo-agent2 on a real (in-memory) database: drafting, call, gates, audit, re-runs, cleanup. Skipped without SQLAlchemy."""
import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import Session

import db.models  # noqa: F401
from agents.scoring.agent import ScoutAgent
from agents.scoring.rubric import load_default_rubric
from agents.screening.agent import EchoAgent
from app.services import candidate_service as cs
from app.services import requisition_service as rs
from app.services import question_service as qsvc
from app.services import screening_service as ss
from app.services import user_service as us
from app.services.deletion_service import delete_candidate
from db.base import Base
from db.models import AuditEvent
from db.models.screening import Screening
from workflow.states import CandidateStatus as S
from workflow.transitions import ApprovalRequired

echo = EchoAgent(None)


@pytest.fixture()
def env(tmp_path, monkeypatch, resumes):
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        user = us.ensure_demo_user(s)
        req = rs.create_requisition(
            s, user=user, title="Backend Python Developer", job_description="Build REST APIs.",
            required_skills=["Python", "FastAPI", "PostgreSQL", "Docker"], preferred_skills=[], min_experience_years=3,
            work_arrangement=None, location=None, weights=load_default_rubric()["weights"], rubric_justification="d")
        s.flush()
        name = "ayesha_khan_strong_backend.docx"
        out = cs.process_resume(s, requisition=req, filename=name, data=(resumes / name).read_bytes(), user=user, scout=ScoutAgent(None))
        s.flush()
        yield s, user, out.candidate_id


def reply_for(echo_text: str) -> str:
    t = echo_text.lower()
    for key, answer in (("anything you would like", "nothing"), ("years of professional", "5 years"), ("city", "Lahore"),
                        ("salary", "200k PKR"), ("how soon", "immediately"), ("onsite", "Monday morning"),
                        ("am i speaking", "yes"), ("okay to continue", "yes")):
        if key in t:
            return answer
    return "I used it every day to build and tune several reporting services at work"


def run_call(env, scr):
    s, user, _ = env
    for _ in range(25):
        if scr.call_status != "in_progress":
            break
        ss.candidate_says(s, screening_id=scr.screening_id, user=user, text=reply_for(scr.transcript[-1]["text"]), echo=echo)
        s.flush()
    return scr


def approve(env, use_default=True):
    s, user, cid = env
    ss.approve_for_screening(s, candidate_id=cid, user=user, echo=echo, use_default=use_default)
    s.flush()
    return ss.latest_screening(s, cid)


def test_only_finalised_profiles_can_join_the_queue(env):
    s, user, cid = env
    with pytest.raises(ValueError):
        ss.queue_call(s, candidate_id=cid, user=user, echo=echo)


def test_default_approval_queues_and_starts_the_call_with_the_job_questions(env):
    s, user, cid = env
    scr = approve(env)
    cand = s.get(db.models.Candidate, cid)
    assert scr.call_status == "in_progress" and cand.current_status == S.SCREENING_PENDING.value
    keys = [q["key"] for q in scr.questions]
    assert keys[:5] == ["identity", "experience", "current_salary", "salary", "availability"]
    assert "Ayesha Khan" in scr.questions[0]["text"] and scr.transcript[0]["role"] == "agent"
    assert ss.advance_queue(s, requisition_id=cand.requisition_id, user=user, echo=echo) is None  # one call at a time


def test_modify_path_leaves_the_candidate_approved_until_questions_are_saved(env):
    s, user, cid = env
    approve(env, use_default=False)
    cand = s.get(db.models.Candidate, cid)
    assert cand.current_status == S.APPROVED_FOR_SCREENING.value and ss.latest_screening(s, cid) is None
    from agents.screening.questions import default_template
    qs = default_template()[:3]
    qsvc.save_for_requisition(s, user=user, requisition_id=cand.requisition_id, questions=qs, include_gap=False)
    assert ss.queue_waiting(s, requisition_id=cand.requisition_id, user=user, echo=echo) == 1
    scr = ss.latest_screening(s, cid)
    assert [q["key"] for q in scr.questions] == ["identity", "experience", "current_salary"]
    assert scr.call_status == "in_progress"


def test_calls_run_one_at_a_time_in_approval_order(env, resumes):
    s, user, cid = env
    req_id = s.get(db.models.Candidate, cid).requisition_id
    other = cs.process_resume(s, requisition=s.get(db.models.Requisition, req_id), filename="bilal_ahmed_skills_listed_only.docx",
                              data=(resumes / "bilal_ahmed_skills_listed_only.docx").read_bytes(), user=user, scout=ScoutAgent(None))
    s.flush()
    first = approve(env)
    ss.approve_for_screening(s, candidate_id=other.candidate_id, user=user, echo=echo, use_default=True)
    s.flush()
    second = ss.latest_screening(s, other.candidate_id)
    assert first.call_status == "in_progress" and second.call_status == "queued"
    rows = {r["candidate_id"]: r for r in ss.screening_rows(s, req_id)}
    assert rows[other.candidate_id]["screening"]["queue_position"] == 1
    run_call(env, first)
    s.flush()
    assert first.call_status == "completed" and second.call_status == "in_progress"  # next call began by itself


def test_full_flow_with_gate_and_clean_audit(env):
    s, user, cid = env
    scr = approve(env)
    run_call(env, scr)
    assert scr.call_status == "completed" and scr.consent_status == "granted"
    assert s.get(db.models.Candidate, cid).current_status == S.SCREENING_COMPLETED_HR_REVIEW.value
    assert scr.summary and scr.agent_interpretation and scr.candidate_stated_availability["days"] == ["monday"]

    hiring_manager = us.ensure_demo_user(s)
    hiring_manager.role = "hiring_manager"
    with pytest.raises(ApprovalRequired):
        ss.approve_for_interview(s, screening_id=scr.screening_id, user=hiring_manager)
    hiring_manager.role = "recruiter"
    cand = ss.approve_for_interview(s, screening_id=scr.screening_id, user=user, note="Good answers")
    assert cand.current_status == S.APPROVED_FOR_INTERVIEW.value and scr.reviewed_by == user.user_id

    events = list(s.scalars(select(AuditEvent).where(AuditEvent.entity_id == cid)))
    assert {"screening_queued", "screening_started", "screening_finished"} <= {e.action for e in events}
    blob = " ".join(str(e.details) for e in events)
    assert "Lahore" not in blob and "200k" not in blob


def test_default_and_job_question_sets(env):
    s, user, cid = env
    req_id = s.get(db.models.Candidate, cid).requisition_id
    qs, gap = qsvc.get_default(s)
    assert [q.key for q in qs] == ["identity", "experience", "current_salary", "salary", "availability"] and not gap
    assert qsvc.get_for_requisition(s, req_id)["customised"] is False
    from agents.screening.questions import default_template
    qsvc.save_default(s, user=user, questions=default_template()[:2])
    assert len(qsvc.get_for_requisition(s, req_id)["questions"]) == 2  # a job follows the default until customised
    qsvc.save_for_requisition(s, user=user, requisition_id=req_id, questions=default_template(), include_gap=False)
    got = qsvc.get_for_requisition(s, req_id)
    assert got["customised"] and len(got["questions"]) == 5 and got["include_gap"] is False
    qsvc.reset_requisition(s, user=user, requisition_id=req_id)
    s.flush()
    assert qsvc.get_for_requisition(s, req_id)["customised"] is False
    with pytest.raises(ValueError):
        qsvc.save_default(s, user=user, questions=[])


def test_editing_questions_updates_calls_that_have_not_started(env, resumes):
    s, user, cid = env
    req_id = s.get(db.models.Candidate, cid).requisition_id
    first = approve(env)
    other = cs.process_resume(s, requisition=s.get(db.models.Requisition, req_id), filename="bilal_ahmed_skills_listed_only.docx",
                              data=(resumes / "bilal_ahmed_skills_listed_only.docx").read_bytes(), user=user, scout=ScoutAgent(None))
    s.flush()
    ss.approve_for_screening(s, candidate_id=other.candidate_id, user=user, echo=echo, use_default=True)
    from agents.screening.questions import default_template
    qsvc.save_for_requisition(s, user=user, requisition_id=req_id, questions=default_template()[:2], include_gap=False)
    assert ss.refresh_queued(s, requisition_id=req_id, echo=echo) == 1
    assert len(ss.latest_screening(s, other.candidate_id).questions) == 2
    assert len(first.questions) > 2  # the call already running keeps what it was started with


def test_questions_are_locked_once_the_call_starts(env):
    s, user, cid = env
    scr = approve(env)
    with pytest.raises(ValueError):
        ss.start_call(s, screening_id=scr.screening_id, user=user, echo=echo)


def test_ending_early_goes_to_manual_follow_up_and_can_be_repeated(env):
    s, user, cid = env
    scr = approve(env)
    ss.candidate_says(s, screening_id=scr.screening_id, user=user, text="yes", echo=echo)
    ss.end_call(s, screening_id=scr.screening_id, user=user, echo=echo)
    cand = s.get(db.models.Candidate, cid)
    assert cand.current_status == S.NEEDS_MANUAL_REVIEW.value and scr.call_status == "incomplete"
    with pytest.raises(ValueError):  # the resume page's 'retry scoring' must not hijack a screened candidate
        cs.retry_scoring(s, candidate_id=cid, user=user, scout=ScoutAgent(None))
    again = ss.rescreen(s, candidate_id=cid, user=user, echo=echo)
    s.flush()
    assert again.attempt_number == 2 and again.questions == scr.questions
    assert cand.current_status == S.SCREENING_PENDING.value and again.call_status == "in_progress"


def test_human_request_hands_over_to_hr(env):
    s, user, cid = env
    scr = approve(env)
    for msg in ("yes", "yes", "I want to talk to a real person"):
        ss.candidate_says(s, screening_id=scr.screening_id, user=user, text=msg, echo=echo)
    assert scr.call_status == "human_requested"
    assert s.get(db.models.Candidate, cid).current_status == S.NEEDS_MANUAL_REVIEW.value


def test_deleting_a_resume_removes_its_screenings(env):
    s, user, cid = env
    approve(env)
    s.flush()
    delete_candidate(s, candidate_id=cid, user=user)
    s.flush()
    assert s.scalars(select(Screening)).first() is None


def test_older_database_files_get_the_new_columns():
    from db.session import _add_missing_columns

    eng = create_engine("sqlite:///:memory:")
    with eng.begin() as c:
        c.execute(text("CREATE TABLE screenings (screening_id VARCHAR PRIMARY KEY, candidate_id VARCHAR, call_status VARCHAR)"))
    _add_missing_columns(Base, eng)
    cols = {c["name"] for c in inspect(eng).get_columns("screenings")}
    assert {"questions", "transcript", "dialogue_state", "flags", "queued_at"} <= cols


def test_deleting_a_job_removes_its_question_list(env):
    from agents.screening.questions import default_template
    from app.services.deletion_service import delete_requisition
    from db.models.question_set import QuestionSet

    s, user, cid = env
    req_id = s.get(db.models.Candidate, cid).requisition_id
    qsvc.save_for_requisition(s, user=user, requisition_id=req_id, questions=default_template())
    qsvc.save_default(s, user=user, questions=default_template())
    delete_requisition(s, requisition_id=req_id, user=user)
    s.flush()
    rows = list(s.scalars(select(QuestionSet)))
    assert len(rows) == 1 and rows[0].requisition_id is None  # the default list stays


# ------------------------------------------------------------------ no phone, nobody picks up, email follow-up
def test_resume_without_phone_is_not_queued_and_can_be_fixed(env):
    from app.services import outreach_service as osvc
    s, user, cid = env
    cand = s.get(db.models.Candidate, cid)
    cand.phone = None
    approve(env)  # HR chose "use default" but there is nobody to call
    assert cand.current_status == S.APPROVED_FOR_SCREENING.value and ss.latest_screening(s, cid) is None
    with pytest.raises(ss.NoPhoneNumber):
        ss.queue_call(s, candidate_id=cid, user=user, echo=echo)
    assert ss.waiting_without_phone(s, cand.requisition_id) == 1
    assert ss.queue_waiting(s, requisition_id=cand.requisition_id, user=user, echo=echo) == 0
    with pytest.raises(ValueError):
        osvc.set_contact(s, candidate_id=cid, user=user, phone="abc")
    assert osvc.set_contact(s, candidate_id=cid, user=user, phone="+92 300 1234567") == ["phone"]
    assert ss.queue_waiting(s, requisition_id=cand.requisition_id, user=user, echo=echo) == 1
    assert ss.latest_screening(s, cid).call_status == "in_progress"
    blob = " ".join(str(e.details) for e in s.scalars(select(AuditEvent).where(AuditEvent.entity_id == cid)))
    assert "1234567" not in blob


def test_nobody_picks_up_goes_to_follow_up_and_the_call_can_be_repeated(env):
    s, user, cid = env
    scr = approve(env)
    ss.mark_no_answer(s, screening_id=scr.screening_id, user=user, echo=echo)
    s.flush()
    cand = s.get(db.models.Candidate, cid)
    assert scr.call_status == "no_answer" and cand.current_status == S.NEEDS_MANUAL_REVIEW.value
    assert "not picked up" in scr.summary and scr.unresolved_questions == [] and "email" in scr.recommended_next_step.lower()
    again = ss.rescreen(s, candidate_id=cid, user=user, echo=echo)
    assert again.attempt_number == 2 and again.call_status == "in_progress"


def test_availability_email_needs_an_address_confirms_a_second_send_and_keeps_pii_out_of_the_audit(env):
    from app.services import outreach_service as osvc
    from integrations.email.base import EmailError
    from integrations.email.mock_email import MockEmail
    s, user, cid = env
    cand = s.get(db.models.Candidate, cid)
    cand.email = None
    mail = MockEmail()
    with pytest.raises(ValueError, match="email address"):
        osvc.send_availability_email(s, candidate_id=cid, user=user, provider=mail, subject="Hi", body="Body", reason="no_phone")
    osvc.set_contact(s, candidate_id=cid, user=user, email="sana.private@example.com")
    out = osvc.send_availability_email(s, candidate_id=cid, user=user, provider=mail, subject="Hi", body="Body", reason="no_phone")
    assert out["status"] == "sent" and out["simulated"] and mail.sent[0]["to"] == "sana.private@example.com"
    with pytest.raises(ValueError, match="already sent"):
        osvc.send_availability_email(s, candidate_id=cid, user=user, provider=mail, subject="Hi", body="Body", reason="no_phone")
    osvc.send_availability_email(s, candidate_id=cid, user=user, provider=mail, subject="Hi", body="Body", reason="no_answer", confirm_resend=True)
    assert len(osvc.emails_for(s, cid)) == 2

    class Broken(MockEmail):
        def send(self, **kw): raise EmailError("The email server refused the login.")

    bad = osvc.send_availability_email(s, candidate_id=cid, user=user, provider=Broken(), subject="Hi", body="Body", reason="no_answer",
                                       confirm_resend=True)
    assert bad["status"] == "failed" and "refused" in bad["message"]
    blob = " ".join(str(e.details) for e in s.scalars(select(AuditEvent).where(AuditEvent.entity_id == cid)))
    assert "sana.private" not in blob and "Body" not in blob
    hm = us.ensure_demo_user(s)
    hm.role = "hiring_manager"
    with pytest.raises(ApprovalRequired):
        osvc.send_availability_email(s, candidate_id=cid, user=hm, provider=mail, subject="Hi", body="Body", reason="no_phone", confirm_resend=True)


def test_no_phone_candidate_gets_the_availability_email_automatically_once(env):
    from app.services import outreach_service as osvc
    from integrations.email.mock_email import MockEmail
    s, user, cid = env
    cand = s.get(db.models.Candidate, cid)
    cand.phone, cand.email = None, "sana.private@example.com"
    mail = MockEmail()
    ss.approve_for_screening(s, candidate_id=cid, user=user, echo=echo, use_default=True, mailer=mail)
    s.flush()
    assert len(mail.sent) == 1 and "phone number" in mail.sent[0]["body"] and ss.latest_screening(s, cid) is None
    ss.queue_waiting(s, requisition_id=cand.requisition_id, user=user, echo=echo, mailer=mail)  # e.g. page reloads
    assert len(mail.sent) == 1 and len(osvc.emails_for(s, cid)) == 1
    ev = [e for e in s.scalars(select(AuditEvent).where(AuditEvent.entity_id == cid)) if e.action == "candidate_email_sent"]
    assert ev and ev[0].details["automatic"] is True and "sana.private" not in str(ev[0].details)


def test_no_pickup_sends_the_email_automatically_and_no_address_means_no_email(env):
    from integrations.email.mock_email import MockEmail
    s, user, cid = env
    cand = s.get(db.models.Candidate, cid)
    cand.email = "sana.private@example.com"
    mail = MockEmail()
    scr = approve(env)
    ss.mark_no_answer(s, screening_id=scr.screening_id, user=user, echo=echo, mailer=mail)
    assert len(mail.sent) == 1 and "could not get through" in mail.sent[0]["body"]
    cand.email = None
    again = ss.rescreen(s, candidate_id=cid, user=user, echo=echo)
    ss.mark_no_answer(s, screening_id=again.screening_id, user=user, echo=echo, mailer=mail)
    assert len(mail.sent) == 1  # nothing more to send to


def test_candidates_whose_questions_are_being_edited_are_held_back(env):
    s, user, cid = env
    approve(env, use_default=False)
    cand = s.get(db.models.Candidate, cid)
    assert ss.queue_waiting(s, requisition_id=cand.requisition_id, user=user, echo=echo, hold={cid}) == 0
    assert ss.latest_screening(s, cid) is None
    assert ss.queue_waiting(s, requisition_id=cand.requisition_id, user=user, echo=echo) == 1  # opening Screening queues them


def test_hr_can_approve_after_a_call_after_no_answer_or_straight_from_the_approved_list(env):
    s, user, cid = env
    cand = s.get(db.models.Candidate, cid)
    scr = approve(env)
    with pytest.raises(ValueError):  # call still running
        ss.approve_candidate_for_interview(s, candidate_id=cid, user=user)
    ss.mark_no_answer(s, screening_id=scr.screening_id, user=user, echo=echo)
    hm = us.ensure_demo_user(s)
    hm.role = "hiring_manager"
    with pytest.raises(ApprovalRequired):
        ss.approve_candidate_for_interview(s, candidate_id=cid, user=hm)
    hm.role = "recruiter"
    ss.approve_candidate_for_interview(s, candidate_id=cid, user=user, note="Replied by email")
    assert cand.current_status == S.APPROVED_FOR_INTERVIEW.value and scr.reviewed_by == user.user_id


def test_approving_from_the_approved_list_without_any_call(env):
    s, user, cid = env
    cand = s.get(db.models.Candidate, cid)
    cand.phone = None
    approve(env)
    ss.approve_candidate_for_interview(s, candidate_id=cid, user=user)
    assert cand.current_status == S.APPROVED_FOR_INTERVIEW.value
