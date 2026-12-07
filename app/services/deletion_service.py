"""Permanent deletion of resumes and jobs (database rows AND stored files).

The audit log is append-only by design, so it keeps a record that something was deleted - but only ids and
counts, never names, contact details or resume text.
"""
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.services.audit_service import record_event
from db.models.candidate import Candidate
from db.models.communication_log import CommunicationLog
from db.models.evaluation import ResumeEvaluation
from db.models.interview import Interview
from db.models.interviewer import Interviewer, InterviewSetup
from db.models.question_set import QuestionSet
from db.models.requisition import Requisition
from db.models.screening import Screening
from db.models.user import User
from workflow.states import Role
from workflow.transitions import HR_ROLES, ApprovalRequired


def _require_hr(user: User) -> None:
    if Role(user.role) not in HR_ROLES:
        raise ApprovalRequired("Only HR recruiters or admins can delete jobs or resumes.")


def _remove_file(path_str: str | None) -> bool:
    """Delete a stored resume, but only if it really lives inside the upload folder."""
    if not path_str:
        return False
    try:
        root = get_settings().upload_dir.resolve()
        path = Path(path_str).resolve()
        if root not in path.parents or not path.is_file():
            return False
        path.unlink()
        return True
    except OSError:
        return False


def _remove_empty_folder(requisition_id: str) -> None:
    try:
        folder = get_settings().upload_dir / requisition_id
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
    except OSError:
        pass


def _delete_candidate_rows(session: Session, candidate_ids: list[str]) -> None:
    if not candidate_ids:
        return
    for model in (CommunicationLog, Interview, Screening, ResumeEvaluation):
        session.execute(delete(model).where(model.candidate_id.in_(candidate_ids)))
    session.execute(delete(Candidate).where(Candidate.candidate_id.in_(candidate_ids)))


def delete_candidate(session: Session, *, candidate_id: str, user: User) -> str:
    """Remove one resume: its profile, scores, screening/interview records and the stored file."""
    _require_hr(user)
    cand = session.get(Candidate, candidate_id)
    if cand is None:
        raise ValueError("That resume no longer exists.")
    requisition_id, status, path = cand.requisition_id, cand.current_status, cand.resume_path
    _delete_candidate_rows(session, [candidate_id])
    file_removed = _remove_file(path)
    _remove_empty_folder(requisition_id)
    record_event(
        session, actor=user.user_id, actor_type="human", action="candidate_deleted", entity_type="candidate",
        entity_id=candidate_id, details={"requisition_id": requisition_id, "status_was": status, "file_removed": file_removed},
    )
    return requisition_id


def delete_requisition(session: Session, *, requisition_id: str, user: User) -> int:
    """Remove a job and EVERYTHING under it (all resumes, scores, records, files). Returns resumes removed."""
    _require_hr(user)
    req = session.get(Requisition, requisition_id)
    if req is None:
        raise ValueError("That job no longer exists.")
    cands = list(session.scalars(select(Candidate).where(Candidate.requisition_id == requisition_id)))
    paths = [c.resume_path for c in cands]
    _delete_candidate_rows(session, [c.candidate_id for c in cands])
    session.execute(delete(ResumeEvaluation).where(ResumeEvaluation.requisition_id == requisition_id))
    session.execute(delete(QuestionSet).where(QuestionSet.requisition_id == requisition_id))
    session.execute(delete(Interviewer).where(Interviewer.requisition_id == requisition_id))
    session.execute(delete(InterviewSetup).where(InterviewSetup.requisition_id == requisition_id))
    # bulk delete: the ORM relationship would otherwise try to NULL the (already deleted) children's foreign key
    session.execute(delete(Requisition).where(Requisition.requisition_id == requisition_id))
    removed_files = sum(1 for p in paths if _remove_file(p))
    _remove_empty_folder(requisition_id)
    record_event(
        session, actor=user.user_id, actor_type="human", action="requisition_deleted", entity_type="requisition",
        entity_id=requisition_id, details={"resumes_deleted": len(cands), "files_removed": removed_files},
    )
    return len(cands)
