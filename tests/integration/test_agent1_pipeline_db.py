"""Agent 1 pipeline on a real (in-memory) database: upload -> score -> rank -> HR review gates -> audit.

Needs SQLAlchemy; skipped automatically otherwise.
"""
import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

import db.models  # noqa: F401
from agents.scoring.agent import ScoutAgent
from agents.scoring.rubric import load_default_rubric
from app.services import candidate_service as cs
from app.services import requisition_service as rs
from app.services import user_service as us
from db.base import Base
from db.models import AuditEvent, Candidate, User
from workflow.states import CandidateStatus as S
from workflow.transitions import ApprovalRequired, ReasonRequired


@pytest.fixture()
def env(tmp_path, monkeypatch, resumes):
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        user = us.ensure_demo_user(s)
        req = rs.create_requisition(
            s, user=user, title="Backend Python Developer", job_description="Build REST APIs.",
            required_skills=["Python", "FastAPI", "PostgreSQL", "SQL", "Docker", "REST APIs"],
            preferred_skills=["AWS"], min_experience_years=3, work_arrangement="Hybrid", location="Lahore",
            weights=load_default_rubric()["weights"], rubric_justification="default",
        )
        s.flush()
        yield s, user, req, resumes


def upload(env, name):
    s, user, req, resumes = env
    return cs.process_resume(
        s, requisition=req, filename=name, data=(resumes / name).read_bytes(), user=user, scout=ScoutAgent(None)
    )


def test_upload_scores_and_ranks_candidates(env):
    s, _, req, _ = env
    for n in ("bilal_ahmed_skills_listed_only.docx", "ayesha_khan_strong_backend.docx", "dan_stuffer_keyword_stuffing.docx"):
        assert upload(env, n).outcome == "scored"
    rows = cs.list_candidates(s, req.requisition_id)
    assert [r["status"] for r in rows] == [S.SCORED_HR_REVIEW.value] * 3
    assert rows[0]["name"] == "Ayesha Khan" and rows[0]["email"] == "ayesha.khan@example.com"
    assert [r["score"] for r in rows] == sorted((r["score"] for r in rows), reverse=True)
    assert rows[0]["evidence"]["required_skills"]["quotes"]


def test_unreadable_files_go_to_manual_review_and_bad_files_are_rejected(env):
    s, _, req, _ = env
    assert upload(env, "omar_scanned_image_only.pdf").outcome == "manual_review"
    assert upload(env, "pat_password_protected.pdf").outcome == "manual_review"
    assert upload(env, "not_a_real_pdf.pdf").outcome == "rejected"
    cands = list(s.scalars(select(Candidate)))
    assert len(cands) == 2 and all(c.current_status == S.NEEDS_MANUAL_REVIEW.value for c in cands)
    assert all(c.status_reason for c in cands)


def test_duplicate_upload_is_skipped(env):
    s, *_ = env
    assert upload(env, "ayesha_khan_strong_backend.docx").outcome == "scored"
    assert upload(env, "ayesha_khan_strong_backend.docx").outcome == "duplicate"
    assert len(list(s.scalars(select(Candidate)))) == 1


def test_gate1_shortlist_requires_hr_human(env):
    s, user, req, _ = env
    cid = upload(env, "ayesha_khan_strong_backend.docx").candidate_id
    manager = User(name="HM", email="hm@example.com", role="hiring_manager")
    s.add(manager)
    s.flush()
    with pytest.raises(ApprovalRequired):
        cs.shortlist_candidate(s, candidate_id=cid, user=manager)
    assert s.get(Candidate, cid).current_status == S.SCORED_HR_REVIEW.value
    cs.shortlist_candidate(s, candidate_id=cid, user=user, note="Great fit")
    assert s.get(Candidate, cid).current_status == S.APPROVED_FOR_SCREENING.value


def test_decline_needs_a_reason(env):
    s, user, *_ = env
    cid = upload(env, "bilal_ahmed_skills_listed_only.docx").candidate_id
    with pytest.raises(ReasonRequired):
        cs.decline_candidate(s, candidate_id=cid, user=user, reason=" ")
    cs.decline_candidate(s, candidate_id=cid, user=user, reason="Skills not demonstrated")
    assert s.get(Candidate, cid).current_status == S.CLOSED.value


def test_score_override_keeps_ai_score_and_is_audited(env):
    s, user, req, _ = env
    cid = upload(env, "bilal_ahmed_skills_listed_only.docx").candidate_id
    with pytest.raises(ValueError):
        cs.override_score(s, candidate_id=cid, user=user, new_score=80, reason="")
    cs.override_score(s, candidate_id=cid, user=user, new_score=80, reason="Strong portfolio seen in interview notes")
    row = cs.list_candidates(s, req.requisition_id)[0]
    assert row["score"] == 80 and row["overridden"] and row["ai_score"] != 80
    assert any(e.action == "score_overridden" for e in s.scalars(select(AuditEvent)))


def test_profile_edit_is_audited_without_personal_data(env):
    s, user, *_ = env
    cid = upload(env, "ayesha_khan_strong_backend.docx").candidate_id
    changed = cs.update_profile(s, candidate_id=cid, user=user, changes={"phone": "+92 311 9999999", "email": "new.mail@example.com"})
    assert set(changed) == {"phone", "email"}
    ev = next(e for e in s.scalars(select(AuditEvent)) if e.action == "profile_edited")
    assert ev.details == {"fields": changed} or set(ev.details["fields"]) == {"phone", "email"}
    assert "9999999" not in str(ev.details) and "new.mail" not in str(ev.details)
    with pytest.raises(ValueError):
        cs.update_profile(s, candidate_id=cid, user=user, changes={"email": "not-an-email"})


def test_profile_cannot_be_edited_after_finalising(env):
    s, user, *_ = env
    cid = upload(env, "ayesha_khan_strong_backend.docx").candidate_id
    cs.shortlist_candidate(s, candidate_id=cid, user=user)
    with pytest.raises(ValueError):
        cs.update_profile(s, candidate_id=cid, user=user, changes={"name": "Someone Else"})


def test_audit_trail_records_actor_and_gate(env):
    s, user, *_ = env
    cid = upload(env, "ayesha_khan_strong_backend.docx").candidate_id
    cs.shortlist_candidate(s, candidate_id=cid, user=user)
    events = [e for e in s.scalars(select(AuditEvent)) if e.entity_id == cid]
    actions = [e.action for e in events]
    assert "resume_uploaded" in actions and actions.count("status_changed") == 2
    gate = next(e for e in events if e.details.get("gate") == "shortlist")
    assert gate.actor == user.user_id and gate.actor_type == "human"
    assert next(e for e in events if e.details.get("to") == S.SCORED_HR_REVIEW.value).actor == "agent:scout-agent1"


def test_retry_scoring_on_manual_review_candidate(env):
    s, user, *_ = env
    cid = upload(env, "omar_scanned_image_only.pdf").candidate_id
    out = cs.retry_scoring(s, candidate_id=cid, user=user, scout=ScoutAgent(None))
    assert out.outcome == "manual_review"  # still unreadable, but state is consistent and nothing duplicated
    assert s.get(Candidate, cid).current_status == S.NEEDS_MANUAL_REVIEW.value
    assert len(list(s.scalars(select(Candidate)))) == 1
