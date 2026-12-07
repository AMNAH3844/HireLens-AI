"""Allowed status transitions and approval-gate enforcement.

Pure Python (no database) so the rules can be unit-tested in isolation.
A transition marked ``human_only`` can never be performed by an agent:
this is how the three mandatory human-approval gates are enforced.
"""
from dataclasses import dataclass

from workflow.states import ActorType, CandidateStatus as S, Role

HR_ROLES = frozenset({Role.RECRUITER, Role.ADMIN})


class TransitionError(Exception):
    """Base class for rejected transitions."""


class InvalidTransition(TransitionError):
    pass


class ApprovalRequired(TransitionError):
    """A human with an HR role must perform this transition."""


class ReasonRequired(TransitionError):
    pass


@dataclass(frozen=True)
class Rule:
    human_only: bool = False          # agents may not perform it
    gate: str | None = None           # name of the approval gate, if any
    reason_required: bool = False


# (from, to) -> Rule
RULES: dict[tuple[S, S], Rule] = {
    # Intake / Agent 1
    (S.RESUME_RECEIVED, S.SCORED_HR_REVIEW): Rule(),
    (S.RESUME_RECEIVED, S.NEEDS_MANUAL_REVIEW): Rule(),
    # GATE 1: shortlist approval
    (S.SCORED_HR_REVIEW, S.APPROVED_FOR_SCREENING): Rule(human_only=True, gate="shortlist"),
    # Agent 2
    (S.APPROVED_FOR_SCREENING, S.SCREENING_PENDING): Rule(),
    (S.SCREENING_PENDING, S.SCREENING_COMPLETED_HR_REVIEW): Rule(),
    # GATE 2: screening progression
    (S.SCREENING_COMPLETED_HR_REVIEW, S.APPROVED_FOR_INTERVIEW): Rule(human_only=True, gate="screening_progression"),
    # HR may also approve someone who could only be reached by email (no phone / no answer, then replied)
    (S.APPROVED_FOR_SCREENING, S.APPROVED_FOR_INTERVIEW): Rule(human_only=True, gate="screening_progression"),
    (S.SCREENING_COMPLETED_HR_REVIEW, S.SCREENING_PENDING): Rule(human_only=True),  # re-screen
    # Agent 3
    (S.APPROVED_FOR_INTERVIEW, S.INTERVIEW_PROPOSED): Rule(),
    # GATE 3: invitation send approval
    (S.INTERVIEW_PROPOSED, S.INTERVIEW_SCHEDULED): Rule(human_only=True, gate="invitation_send"),
    (S.INTERVIEW_SCHEDULED, S.INTERVIEW_PROPOSED): Rule(human_only=True),  # reschedule
    (S.INTERVIEW_SCHEDULED, S.APPROVED_FOR_INTERVIEW): Rule(human_only=True),  # interview cancelled, candidate stays approved
    (S.INTERVIEW_PROPOSED, S.APPROVED_FOR_INTERVIEW): Rule(human_only=True),
    # Manual-review recovery (human decides where to resume)
    (S.NEEDS_MANUAL_REVIEW, S.RESUME_RECEIVED): Rule(human_only=True),
    (S.NEEDS_MANUAL_REVIEW, S.SCORED_HR_REVIEW): Rule(human_only=True),
    (S.NEEDS_MANUAL_REVIEW, S.SCREENING_PENDING): Rule(human_only=True),
    (S.NEEDS_MANUAL_REVIEW, S.APPROVED_FOR_INTERVIEW): Rule(human_only=True),
    (S.NEEDS_MANUAL_REVIEW, S.INTERVIEW_PROPOSED): Rule(human_only=True),
}

# Any open state can be flagged for manual review by the system
# (parse failure, candidate asked for a human, no slot, API failure ...).
for _s in S:
    if _s not in (S.CLOSED, S.NEEDS_MANUAL_REVIEW, S.RESUME_RECEIVED):
        RULES[(_s, S.NEEDS_MANUAL_REVIEW)] = Rule()

# Only an authorised human can close, and a reason must be recorded.
for _s in S:
    if _s != S.CLOSED:
        RULES[(_s, S.CLOSED)] = Rule(human_only=True, reason_required=True)


def allowed_targets(current: S) -> list[S]:
    return [to for (frm, to) in RULES if frm == current]


def validate_transition(
    current: S,
    target: S,
    actor_type: ActorType,
    actor_role: Role | None = None,
    reason: str | None = None,
) -> Rule:
    """Return the matching rule or raise a TransitionError."""
    rule = RULES.get((current, target))
    if rule is None:
        raise InvalidTransition(f"{current.label} -> {target.label} is not allowed")

    if rule.human_only:
        if actor_type != ActorType.HUMAN:
            raise ApprovalRequired(
                f"{current.label} -> {target.label} needs human approval; agents cannot do this"
            )
        if actor_role not in HR_ROLES:
            raise ApprovalRequired(
                f"Role '{actor_role.value if actor_role else None}' is not authorised for this action"
            )

    if rule.reason_required and not (reason and reason.strip()):
        raise ReasonRequired(f"A reason is required for {current.label} -> {target.label}")

    return rule
