"""Resume intake -> Scout-agent1 -> HR review (FR-02..FR-04, FR-12..FR-14).

Every status change goes through approval_service.transition_candidate, which enforces the human
approval gates and writes the audit trail. No resume text or contact details are put in audit events.
"""
import re
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from agents.scoring.agent import ScoutAgent
from app.core.config import get_settings
from app.schemas.evaluation import ScoutResult
from app.services.approval_service import transition_candidate
from app.services.audit_service import record_event
from app.services.requisition_service import to_spec
from app.services.resume_parser import (
    UploadRejected, parse_resume, safe_filename, sha256_of, validate_upload,
)
from db.base import utcnow
from db.models.audit_event import AuditEvent
from db.models.candidate import Candidate
from db.models.evaluation import ResumeEvaluation
from db.models.requisition import Requisition
from db.models.user import User
from workflow.states import ActorType, CandidateStatus as S, Role
from workflow.transitions import HR_ROLES, ApprovalRequired

EDITABLE_PROFILE_FIELDS = ("name", "email", "phone", "address")
EDITABLE_STATUSES = {S.SCORED_HR_REVIEW.value, S.NEEDS_MANUAL_REVIEW.value}


@dataclass
class UploadOutcome:
    filename: str
    outcome: str            # scored | manual_review | duplicate | rejected | error
    message: str
    candidate_id: str | None = None
    score: float | None = None


def _role(user: User) -> Role:
    return Role(user.role)


# ------------------------------------------------------------------ intake + scoring
def process_resume(
    session: Session, *, requisition: Requisition, filename: str, data: bytes, user: User, scout: ScoutAgent
) -> UploadOutcome:
    settings = get_settings()
    try:
        ext = validate_upload(filename, data, settings.max_upload_mb)
    except UploadRejected as exc:
        record_event(
            session, actor=user.user_id, actor_type="human", action="resume_rejected",
            entity_type="requisition", entity_id=requisition.requisition_id, details={"reason": str(exc)},
        )
        return UploadOutcome(filename, "rejected", str(exc))

    sha = sha256_of(data)
    dup = session.scalars(
        select(Candidate).where(Candidate.requisition_id == requisition.requisition_id, Candidate.resume_sha256 == sha)
    ).first()
    if dup:
        return UploadOutcome(filename, "duplicate", "This exact file was already uploaded for this job.", dup.candidate_id)

    folder = settings.upload_dir / requisition.requisition_id
    folder.mkdir(parents=True, exist_ok=True)
    stored = folder / f"{sha[:12]}_{safe_filename(filename)}"
    stored.write_bytes(data)

    cand = Candidate(
        requisition_id=requisition.requisition_id, resume_path=str(stored), resume_sha256=sha,
        original_filename=safe_filename(filename),
    )
    session.add(cand)
    session.flush()
    record_event(
        session, actor=user.user_id, actor_type="human", action="resume_uploaded",
        entity_type="candidate", entity_id=cand.candidate_id, details={"ext": ext, "size_kb": round(len(data) / 1024, 1)},
    )
    return _score_candidate(session, cand, requisition, ext, data, scout)


def _score_candidate(
    session: Session, cand: Candidate, requisition: Requisition, ext: str, data: bytes, scout: ScoutAgent
) -> UploadOutcome:
    name = cand.original_filename or "resume"
    parsed = parse_resume(data, ext)
    if not parsed.ok:
        transition_candidate(
            session, cand, S.NEEDS_MANUAL_REVIEW, actor=scout.actor_id, actor_type=ActorType.SYSTEM,
            reason=parsed.failure_reason,
        )
        cand.parse_warnings = [parsed.failure_reason]
        return UploadOutcome(name, "manual_review", parsed.failure_reason, cand.candidate_id)

    try:
        result: ScoutResult = scout.score(
            candidate_id=cand.candidate_id, spec=to_spec(requisition), resume_text=parsed.text,
            parse_warnings=parsed.warnings,
        )
    except Exception as exc:  # never lose the upload because scoring crashed
        reason = f"Scoring failed unexpectedly ({type(exc).__name__}). Retry or review manually."
        transition_candidate(
            session, cand, S.NEEDS_MANUAL_REVIEW, actor=scout.actor_id, actor_type=ActorType.SYSTEM, reason=reason,
        )
        return UploadOutcome(name, "error", reason, cand.candidate_id)

    _store_result(session, cand, result)
    transition_candidate(
        session, cand, S.SCORED_HR_REVIEW, actor=scout.actor_id, actor_type=ActorType.SYSTEM,
        details={"score": result.overall_score, "model_version": result.model_version},
    )
    return UploadOutcome(name, "scored", "Scored.", cand.candidate_id, result.overall_score)


def _store_result(session: Session, cand: Candidate, result: ScoutResult) -> None:
    p = result.profile
    cand.name, cand.email, cand.phone, cand.address = p.full_name, p.email, p.phone, p.address
    cand.total_years_experience = p.total_years_experience
    cand.profile = p.model_dump()
    cand.parse_warnings = result.parsing_warnings
    session.add(ResumeEvaluation(
        candidate_id=cand.candidate_id, requisition_id=result.requisition_id, total_score=result.overall_score,
        criterion_scores=result.criterion_scores,
        evidence={
            k: {"status": d.status, "reasoning": d.reasoning, "quotes": d.evidence, "weight": result.weights_used.get(k)}
            for k, d in result.criterion_details.items()
        },
        missing_or_unclear=result.missing_or_unclear_items, warnings=result.parsing_warnings,
        recommendation=result.recommendation_for_human_review, model_version=result.model_version,
    ))


def retry_scoring(session: Session, *, candidate_id: str, user: User, scout: ScoutAgent) -> UploadOutcome:
    """HR re-runs Scout on a candidate stuck in manual review (safe: re-reads the stored file)."""
    cand = session.get(Candidate, candidate_id)
    requisition = session.get(Requisition, cand.requisition_id)
    from db.models.screening import Screening

    if session.scalars(select(Screening.screening_id).where(Screening.candidate_id == candidate_id)).first():
        raise ValueError("This candidate already had a screening call. Use the Screening page to repeat it.")
    path = Path(cand.resume_path)
    if not path.exists():
        return UploadOutcome(cand.original_filename or "resume", "error", "The stored resume file is missing.", candidate_id)
    transition_candidate(
        session, cand, S.RESUME_RECEIVED, actor=user.user_id, actor_type=ActorType.HUMAN, actor_role=_role(user),
        reason="Retry scoring",
    )
    return _score_candidate(session, cand, requisition, path.suffix.lower(), path.read_bytes(), scout)


def rescore_requisition(session: Session, *, requisition_id: str, user: User, scout: ScoutAgent) -> dict:
    """After a JD edit: score every not-yet-finalised resume again against the new requirements.
    Finalised, closed or scheduled candidates are never touched. Earlier scores stay in the evaluation history."""
    _require_hr(user)
    req = session.get(Requisition, requisition_id)
    cands = session.scalars(select(Candidate).where(
        Candidate.requisition_id == requisition_id, Candidate.current_status.in_(EDITABLE_STATUSES)))
    done = failed = 0
    for cand in cands:
        path = Path(cand.resume_path)
        if not path.exists():
            failed += 1
            continue
        parsed = parse_resume(path.read_bytes(), path.suffix.lower())
        if not parsed.ok:
            failed += 1
            continue
        try:
            result = scout.score(candidate_id=cand.candidate_id, spec=to_spec(req), resume_text=parsed.text,
                                 parse_warnings=parsed.warnings)
        except Exception:
            failed += 1
            continue
        kept = {f: getattr(cand, f) for f in EDITABLE_PROFILE_FIELDS}
        hr_edited = session.scalars(select(AuditEvent.event_id).where(
            AuditEvent.entity_id == cand.candidate_id, AuditEvent.action == "profile_edited")).first() is not None
        _store_result(session, cand, result)
        if hr_edited:  # never overwrite details a person corrected by hand
            for f, v in kept.items():
                setattr(cand, f, v)
            cand.profile = {**(cand.profile or {}), "full_name": kept["name"], "email": kept["email"],
                            "phone": kept["phone"], "address": kept["address"]}
        if cand.current_status == S.NEEDS_MANUAL_REVIEW.value:
            transition_candidate(
                session, cand, S.SCORED_HR_REVIEW, actor=scout.actor_id, actor_type=ActorType.SYSTEM,
                details={"score": result.overall_score, "model_version": result.model_version})
        done += 1
    record_event(session, actor=user.user_id, actor_type="human", action="requisition_rescored",
                 entity_type="requisition", entity_id=requisition_id, details={"rescored": done, "failed": failed})
    return {"rescored": done, "failed": failed}


# ------------------------------------------------------------------ read model for the UI
def list_candidates(session: Session, requisition_id: str) -> list[dict]:
    cands = list(session.scalars(select(Candidate).where(Candidate.requisition_id == requisition_id)))
    if not cands:
        return []
    evals = session.scalars(
        select(ResumeEvaluation)
        .where(ResumeEvaluation.candidate_id.in_([c.candidate_id for c in cands]))
        .order_by(ResumeEvaluation.created_at)
    )
    latest = {e.candidate_id: e for e in evals}  # later rows overwrite earlier ones
    rows = []
    for c in cands:
        e = latest.get(c.candidate_id)
        rows.append({
            "candidate_id": c.candidate_id, "name": c.name, "email": c.email, "phone": c.phone, "address": c.address,
            "years": c.total_years_experience, "title": (c.profile or {}).get("current_title"),
            "skills": (c.profile or {}).get("skills", []), "education": (c.profile or {}).get("education", []),
            "certifications": (c.profile or {}).get("certifications", []),
            "status": c.current_status, "status_reason": c.status_reason, "filename": c.original_filename,
            "warnings": c.parse_warnings or [],
            "score": (e.override_score if e and e.override_score is not None else e.total_score) if e else None,
            "ai_score": e.total_score if e else None, "overridden": bool(e and e.override_score is not None),
            "criterion_scores": e.criterion_scores if e else {}, "evidence": e.evidence if e else {},
            "missing": e.missing_or_unclear if e else [], "recommendation": e.recommendation if e else None,
            "model_version": e.model_version if e else None, "created_at": c.created_at,
        })
    # scored candidates first, highest score on top; manual-review/closed at the bottom
    rows.sort(key=lambda r: (r["score"] is None, -(r["score"] or 0)))
    return rows


# ------------------------------------------------------------------ human review actions
def _require_hr(user: User) -> Role:
    role = _role(user)
    if role not in HR_ROLES:
        raise ApprovalRequired("Only HR recruiters or admins can review candidates.")
    return role


def _latest_evaluation(session: Session, candidate_id: str) -> ResumeEvaluation | None:
    return session.scalars(
        select(ResumeEvaluation).where(ResumeEvaluation.candidate_id == candidate_id)
        .order_by(ResumeEvaluation.created_at.desc())
    ).first()


def shortlist_candidate(session: Session, *, candidate_id: str, user: User, note: str | None = None) -> Candidate:
    """GATE 1. Finalises the profile: the candidate becomes 'Approved for Screening' (picked up by Agent 2 later)."""
    role = _require_hr(user)
    cand = session.get(Candidate, candidate_id)
    transition_candidate(
        session, cand, S.APPROVED_FOR_SCREENING, actor=user.user_id, actor_type=ActorType.HUMAN, actor_role=role,
        reason=note or None,
    )
    ev = _latest_evaluation(session, candidate_id)
    if ev:
        ev.reviewed_by, ev.reviewed_at, ev.review_decision, ev.review_reason = user.user_id, utcnow(), "shortlist", note
    return cand


def decline_candidate(session: Session, *, candidate_id: str, user: User, reason: str) -> Candidate:
    role = _require_hr(user)
    cand = session.get(Candidate, candidate_id)
    transition_candidate(
        session, cand, S.CLOSED, actor=user.user_id, actor_type=ActorType.HUMAN, actor_role=role, reason=reason,
    )
    ev = _latest_evaluation(session, candidate_id)
    if ev:
        ev.reviewed_by, ev.reviewed_at, ev.review_decision, ev.review_reason = user.user_id, utcnow(), "decline", reason
    return cand


def override_score(session: Session, *, candidate_id: str, user: User, new_score: float, reason: str) -> None:
    _require_hr(user)
    if not (reason or "").strip():
        raise ValueError("Please give a reason for changing the score.")
    if not 0 <= new_score <= 100:
        raise ValueError("Score must be between 0 and 100.")
    cand = session.get(Candidate, candidate_id)
    ev = _latest_evaluation(session, candidate_id)
    if ev is None or cand.current_status != S.SCORED_HR_REVIEW.value:
        raise ValueError("Only scored candidates awaiting HR review can be re-scored.")
    old = ev.override_score if ev.override_score is not None else ev.total_score
    ev.override_score = float(new_score)
    record_event(
        session, actor=user.user_id, actor_type="human", action="score_overridden", entity_type="candidate",
        entity_id=candidate_id, details={"from": old, "to": float(new_score), "reason": reason.strip(), "ai_score": ev.total_score},
    )


def update_profile(session: Session, *, candidate_id: str, user: User, changes: dict) -> list[str]:
    """HR corrects extracted details. Audit stores only WHICH fields changed, never the values (PII)."""
    _require_hr(user)
    cand = session.get(Candidate, candidate_id)
    if cand.current_status not in EDITABLE_STATUSES:
        raise ValueError("The profile can only be edited before it is finalised.")
    changed = []
    for field in EDITABLE_PROFILE_FIELDS:
        if field not in changes:
            continue
        value = (changes[field] or "").strip() or None
        if field == "email" and value and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError("That email address does not look valid.")
        if getattr(cand, field) != value:
            setattr(cand, field, value)
            changed.append(field)
    if changed:
        prof = dict(cand.profile or {})
        prof.update({"full_name" if f == "name" else f: getattr(cand, f) for f in changed})
        cand.profile = prof
        record_event(
            session, actor=user.user_id, actor_type="human", action="profile_edited", entity_type="candidate",
            entity_id=candidate_id, details={"fields": changed},
        )
    return changed


def status_counts(session: Session, requisition_id: str | None = None) -> dict[str, int]:
    q = select(Candidate.current_status)
    if requisition_id:
        q = q.where(Candidate.requisition_id == requisition_id)
    counts: dict[str, int] = {}
    for (st,) in session.execute(q):
        counts[st] = counts.get(st, 0) + 1
    return counts
