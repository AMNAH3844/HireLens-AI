"""Edit / delete jobs and resumes on a real (in-memory) database. Skipped without SQLAlchemy."""
import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

import db.models  # noqa: F401
from agents.scoring.agent import ScoutAgent
from agents.scoring.rubric import load_default_rubric
from app.services import candidate_service as cs
from app.services import requisition_service as rs
from app.services import user_service as us
from app.services.deletion_service import delete_candidate, delete_requisition
from db.base import Base
from db.models import AuditEvent, Candidate, Requisition
from db.models.evaluation import ResumeEvaluation


@pytest.fixture()
def env(tmp_path, monkeypatch, resumes):
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    from app.core.config import get_settings
    get_settings.cache_clear() if hasattr(get_settings, "cache_clear") else None
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        user = us.ensure_demo_user(s)
        req = rs.create_requisition(
            s, user=user, title="Web developer", job_description="Build websites.",
            required_skills=["Python", "SQL"], preferred_skills=[], min_experience_years=None,
            work_arrangement=None, location=None, weights=load_default_rubric()["weights"], rubric_justification="d")
        s.flush()
        yield s, user, req, resumes


def _upload(env, name="ayesha_khan_strong_backend.docx"):
    s, user, req, resumes = env
    out = cs.process_resume(s, requisition=req, filename=name, data=(resumes / name).read_bytes(), user=user, scout=ScoutAgent(None))
    s.flush()
    return out


def _count(s, model):
    return s.scalar(select(func.count()).select_from(model))


def test_delete_resume_removes_rows_and_file(env):
    s, user, req, _ = env
    out = _upload(env)
    cand = s.get(Candidate, out.candidate_id)
    from pathlib import Path
    path = Path(cand.resume_path)
    assert path.exists()
    delete_candidate(s, candidate_id=out.candidate_id, user=user)
    s.flush()
    assert s.get(Candidate, out.candidate_id) is None
    assert _count(s, ResumeEvaluation) == 0
    assert not path.exists()
    ev = s.scalars(select(AuditEvent).where(AuditEvent.action == "candidate_deleted")).one()
    assert "@" not in str(ev.details)  # no personal data in the audit trail


def test_delete_job_removes_everything_under_it(env):
    s, user, req, _ = env
    _upload(env, "ayesha_khan_strong_backend.docx")
    _upload(env, "bilal_ahmed_skills_listed_only.docx")
    n = delete_requisition(s, requisition_id=req.requisition_id, user=user)
    s.flush()
    assert n == 2
    assert s.get(Requisition, req.requisition_id) is None
    assert _count(s, Candidate) == 0 and _count(s, ResumeEvaluation) == 0


def test_edit_job_records_changed_fields_and_rescore_updates_scores(env):
    s, user, req, _ = env
    _upload(env)
    before = cs.list_candidates(s, req.requisition_id)[0]["score"]
    changed = rs.update_requisition(
        s, user=user, requisition_id=req.requisition_id, title="Web developer", job_description="Build websites.",
        required_skills=["Kubernetes", "Terraform"], preferred_skills=[], min_experience_years=None,
        work_arrangement="Remote", location=None)
    assert set(changed) == {"required_skills", "work_arrangement"}
    out = cs.rescore_requisition(s, requisition_id=req.requisition_id, user=user, scout=ScoutAgent(None))
    s.flush()
    assert out["rescored"] == 1
    assert cs.list_candidates(s, req.requisition_id)[0]["score"] != before


def test_edit_rejects_empty_required_skills(env):
    s, user, req, _ = env
    with pytest.raises(ValueError):
        rs.update_requisition(s, user=user, requisition_id=req.requisition_id, title="x", job_description="y",
                              required_skills=[], preferred_skills=[], min_experience_years=None,
                              work_arrangement=None, location=None)
