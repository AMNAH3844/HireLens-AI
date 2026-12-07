"""Requisitions (job setup, FR-01 / AC-01)."""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agents.scoring.requirements import normalise_requirements
from agents.scoring.rubric import jd_requires_education, validate_weights
from app.schemas.requisition import RequisitionSpec
from app.services.audit_service import record_event
from db.models.candidate import Candidate
from db.models.requisition import Requisition
from db.models.user import User


def _clean_list(items) -> list[str]:
    seen, out = set(), []
    for it in items or []:
        it = str(it).strip()
        if it and it.lower() not in seen:
            seen.add(it.lower())
            out.append(it)
    return out


def parse_skill_text(text: str) -> list[str]:
    """'Python, SQL\nDocker' -> ['Python', 'SQL', 'Docker']"""
    import re

    return _clean_list(re.split(r"[,\n;]+", text or ""))


def create_requisition(
    session: Session, *, user: User, title: str, job_description: str, required_skills, preferred_skills,
    min_experience_years: float | None, work_arrangement: str | None, location: str | None,
    weights: dict[str, float], rubric_justification: str, jd_engine: str = "manual",
) -> Requisition:
    title = (title or "").strip()
    job_description = (job_description or "").strip()
    if not title or not job_description:
        raise ValueError("A job title and a job description are required.")
    required = _clean_list(required_skills)
    if not required:
        raise ValueError("Add at least one required skill so resumes can be scored.")
    req = Requisition(
        title=title, job_description=job_description, required_skills=required,
        preferred_skills=_clean_list(preferred_skills), min_experience_years=min_experience_years or None,
        work_arrangement=(work_arrangement or None), location=(location or None),
        rubric={"weights": validate_weights(weights), "justification": rubric_justification},
        status="open", created_by=user.user_id,
    )
    session.add(req)
    session.flush()
    record_event(
        session, actor=user.user_id, actor_type="human", action="requisition_finalised",
        entity_type="requisition", entity_id=req.requisition_id,
        details={"jd_engine": jd_engine, "required_skills": len(required), "weights": req.rubric["weights"]},
    )
    return req


def update_requisition(
    session: Session, *, user: User, requisition_id: str, title: str, job_description: str, required_skills,
    preferred_skills, min_experience_years: float | None, work_arrangement: str | None, location: str | None,
) -> list[str]:
    """HR edits a finalised job. Returns the names of the fields that changed (also written to the audit log).
    Resumes already scored keep their old scores until HR re-scores them."""
    from workflow.states import Role
    from workflow.transitions import HR_ROLES, ApprovalRequired

    if Role(user.role) not in HR_ROLES:
        raise ApprovalRequired("Only HR recruiters or admins can edit jobs.")
    req = session.get(Requisition, requisition_id)
    if req is None:
        raise ValueError("That job no longer exists.")
    new = {
        "title": (title or "").strip(), "job_description": (job_description or "").strip(),
        "required_skills": _clean_list(required_skills), "preferred_skills": _clean_list(preferred_skills),
        "min_experience_years": min_experience_years or None,
        "work_arrangement": work_arrangement or None, "location": location or None,
    }
    if not new["title"] or not new["job_description"]:
        raise ValueError("A job title and a job description are required.")
    if not new["required_skills"]:
        raise ValueError("Add at least one required skill so resumes can be scored.")
    changed = [k for k, v in new.items() if getattr(req, k) != v]
    for k in changed:
        setattr(req, k, new[k])
    if changed:
        record_event(
            session, actor=user.user_id, actor_type="human", action="requisition_edited", entity_type="requisition",
            entity_id=requisition_id, details={"fields": changed},
        )
    return changed


def list_requisitions(session: Session) -> list[Requisition]:
    return list(session.scalars(select(Requisition).order_by(Requisition.created_at.desc())))


def get_requisition(session: Session, requisition_id: str) -> Requisition | None:
    return session.get(Requisition, requisition_id)


def to_spec(req: Requisition) -> RequisitionSpec:
    """What Scout sees. Requirements are cleaned here (typos, duplicates, 'fresher' phrases), so jobs saved
    earlier are scored correctly too. An explicit minimum-experience number always beats a 'freshers welcome' phrase."""
    reqs = normalise_requirements(req.required_skills, req.job_description)
    prefs = normalise_requirements(req.preferred_skills).skills
    entry = reqs.entry_level and not req.min_experience_years
    return RequisitionSpec(
        requisition_id=req.requisition_id, title=req.title, job_description=req.job_description,
        required_skills=reqs.skills, preferred_skills=[p for p in prefs if p.lower() not in {x.lower() for x in reqs.skills}],
        min_experience_years=None if entry else req.min_experience_years, weights=dict(req.rubric["weights"]),
        education_required=jd_requires_education(req.job_description),
        entry_level=entry, requirement_notes=reqs.notes,
    )


def candidate_count(session: Session, requisition_id: str) -> int:
    return session.scalar(select(func.count()).select_from(Candidate).where(Candidate.requisition_id == requisition_id)) or 0
