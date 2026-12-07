"""Emailed call link on an in-memory database: approve -> link emailed -> candidate opens it -> call -> HR review.
Skipped without SQLAlchemy."""
import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import select

from app.services import call_link_service as cls
from app.services import screening_service as ss
from db.models import AuditEvent
from db.models.candidate import Candidate
from integrations.email.mock_email import MockEmail
from workflow.states import CandidateStatus as S

from tests.integration.test_screening_db import echo, env, reply_for  # noqa: F401

BASE = "https://calls.example.com"


@pytest.fixture()
def linked(env, monkeypatch):  # noqa: F811
    monkeypatch.setenv("CALL_LINK_BASE_URL", BASE)
    s, user, cid = env
    cand = s.get(Candidate, cid)
    cand.email, cand.phone = "ayesha@example.com", None   # no phone needed in link mode
    mailer = MockEmail()
    ss.approve_for_screening(s, candidate_id=cid, user=user, echo=echo, use_default=True, mailer=mailer)
    s.flush()
    scr = ss.latest_screening(s, cid)
    return s, user, cid, scr, mailer


def token_of(scr):
    return cls.link_for(scr).split("t=")[1]


def test_approval_emails_a_private_link_and_does_not_start_the_call(linked):
    s, user, cid, scr, mailer = linked
    assert scr.call_status == "queued" and s.get(Candidate, cid).current_status == S.APPROVED_FOR_SCREENING.value
    assert cls.link_for(scr).startswith(f"{BASE}/Candidate_Call?t=") and len(scr.invite_token) >= 30
    assert [e["status"] for e in cls.invite_emails(s, cid)] == ["sent"]


def test_link_is_never_written_to_the_audit_log(linked):
    s, user, cid, scr, mailer = linked
    s.flush()
    for ev in s.scalars(select(AuditEvent)):
        assert scr.invite_token not in str(ev.details) and "ayesha@example.com" not in str(ev.details)


def test_wrong_and_missing_tokens_are_refused(linked):
    s, user, cid, scr, mailer = linked
    assert cls.candidate_view(s, None)["state"] == "invalid"
    assert cls.candidate_view(s, "x" * 32)["state"] == "invalid"
    assert cls.begin(s, "x" * 32, echo) is False and cls.say(s, "x" * 32, "hi", echo) is False


def test_opening_the_link_starts_the_call_and_the_conversation_reaches_hr_review(linked):
    s, user, cid, scr, mailer = linked
    t = token_of(scr)
    assert cls.candidate_view(s, t)["state"] == "ready"
    assert cls.begin(s, t, echo) is True and cls.begin(s, t, echo) is True   # pressing twice is harmless
    assert scr.call_status == "in_progress" and scr.is_simulated is False
    assert s.get(Candidate, cid).current_status == S.SCREENING_PENDING.value
    for _ in range(30):
        if scr.call_status != "in_progress":
            break
        cls.say(s, t, reply_for(scr.transcript[-1]["text"]), echo)
    assert scr.call_status == "completed" and s.get(Candidate, cid).current_status == S.SCREENING_COMPLETED_HR_REVIEW.value
    assert cls.candidate_view(s, t)["state"] == "finished"
    assert cls.say(s, t, "more", echo) is False and cls.begin(s, t, echo) is False


def test_expired_link_cannot_start(linked):
    from datetime import timedelta
    from db.base import utcnow
    s, user, cid, scr, mailer = linked
    scr.invite_expires_at = utcnow() - timedelta(hours=1)
    assert cls.candidate_view(s, token_of(scr))["state"] == "expired"
    assert cls.begin(s, token_of(scr), echo) is False and scr.call_status == "queued"


def test_candidate_leaving_early_goes_to_hr_follow_up(linked):
    s, user, cid, scr, mailer = linked
    t = token_of(scr)
    cls.begin(s, t, echo)
    cls.say(s, t, "yes", echo)
    assert cls.leave(s, t, echo) is True
    assert s.get(Candidate, cid).current_status == S.NEEDS_MANUAL_REVIEW.value and scr.call_status == "incomplete"


def test_missing_email_is_reported_not_raised(linked):
    s, user, cid, scr, mailer = linked
    s.get(Candidate, cid).email = None
    assert cls.send_call_link(s, screening_id=scr.screening_id, user=user, provider=mailer)["status"] == "no_email"


def test_resending_reuses_the_same_link(linked):
    s, user, cid, scr, mailer = linked
    first = scr.invite_token
    cls.send_call_link(s, screening_id=scr.screening_id, user=user, provider=mailer)
    assert scr.invite_token == first and len(cls.invite_emails(s, cid)) == 2


def test_hr_can_still_run_a_practice_call_from_a_queued_link(linked):
    s, user, cid, scr, mailer = linked
    ss.start_call(s, screening_id=scr.screening_id, user=user, echo=echo)
    assert scr.call_status == "in_progress"
