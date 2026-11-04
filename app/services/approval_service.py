"""The ONLY place a candidate's status may change.

Validates the transition, updates the candidate and writes the audit
event in the same transaction, so state and history can never diverge.
"""
from sqlalchemy.orm import Session

from app.services.audit_service import record_event
from db.models.candidate import Candidate
from workflow.states import ActorType, CandidateStatus, Role
from workflow.transitions import validate_transition


def transition_candidate(
    session: Session,
    candidate: Candidate,
    target: CandidateStatus,
    *,
    actor: str,
    actor_type: ActorType,
    actor_role: Role | None = None,
    reason: str | None = None,
    details: dict | None = None,
) -> Candidate:
    current = CandidateStatus(candidate.current_status)
    rule = validate_transition(current, target, actor_type, actor_role, reason)

    candidate.current_status = target.value
    candidate.status_reason = reason

    record_event(
        session,
        actor=actor,
        actor_type=actor_type.value,
        action="status_changed",
        entity_type="candidate",
        entity_id=candidate.candidate_id,
        details={
            "from": current.value,
            "to": target.value,
            "gate": rule.gate,
            "reason": reason,
            **(details or {}),
        },
    )
    return candidate
