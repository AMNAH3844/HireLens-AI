"""Pure-Python tests of the lifecycle rules and the three approval gates."""
import pytest

from workflow.states import ActorType as A, CandidateStatus as S, Role as R
from workflow.transitions import (
    ApprovalRequired, InvalidTransition, ReasonRequired, allowed_targets, validate_transition,
)

HUMAN, SYSTEM = A.HUMAN, A.SYSTEM


def test_happy_path_full_lifecycle():
    path = [
        (S.RESUME_RECEIVED, S.SCORED_HR_REVIEW, SYSTEM, None),
        (S.SCORED_HR_REVIEW, S.APPROVED_FOR_SCREENING, HUMAN, R.RECRUITER),
        (S.APPROVED_FOR_SCREENING, S.SCREENING_PENDING, SYSTEM, None),
        (S.SCREENING_PENDING, S.SCREENING_COMPLETED_HR_REVIEW, SYSTEM, None),
        (S.SCREENING_COMPLETED_HR_REVIEW, S.APPROVED_FOR_INTERVIEW, HUMAN, R.RECRUITER),
        (S.APPROVED_FOR_INTERVIEW, S.INTERVIEW_PROPOSED, SYSTEM, None),
        (S.INTERVIEW_PROPOSED, S.INTERVIEW_SCHEDULED, HUMAN, R.RECRUITER),
    ]
    for cur, nxt, actor, role in path:
        validate_transition(cur, nxt, actor, role)


@pytest.mark.parametrize("cur,nxt", [
    (S.SCORED_HR_REVIEW, S.APPROVED_FOR_SCREENING),                 # gate 1
    (S.SCREENING_COMPLETED_HR_REVIEW, S.APPROVED_FOR_INTERVIEW),    # gate 2
    (S.INTERVIEW_PROPOSED, S.INTERVIEW_SCHEDULED),                  # gate 3
])
def test_agents_cannot_pass_approval_gates(cur, nxt):
    with pytest.raises(ApprovalRequired):
        validate_transition(cur, nxt, SYSTEM)


@pytest.mark.parametrize("role", [R.HIRING_MANAGER, None])
def test_non_hr_roles_cannot_pass_gates(role):
    with pytest.raises(ApprovalRequired):
        validate_transition(S.SCORED_HR_REVIEW, S.APPROVED_FOR_SCREENING, HUMAN, role)


@pytest.mark.parametrize("role", [R.RECRUITER, R.ADMIN])
def test_hr_roles_can_pass_gates(role):
    validate_transition(S.SCORED_HR_REVIEW, S.APPROVED_FOR_SCREENING, HUMAN, role)


@pytest.mark.parametrize("cur,nxt", [
    (S.RESUME_RECEIVED, S.APPROVED_FOR_SCREENING),     # skip scoring
    (S.SCORED_HR_REVIEW, S.SCREENING_PENDING),         # skip approval
    (S.APPROVED_FOR_SCREENING, S.INTERVIEW_SCHEDULED), # skip screening
    (S.INTERVIEW_PROPOSED, S.RESUME_RECEIVED),         # backwards
])
def test_skipping_stages_is_invalid(cur, nxt):
    with pytest.raises(InvalidTransition):
        validate_transition(cur, nxt, HUMAN, R.ADMIN)


def test_closed_is_terminal():
    assert allowed_targets(S.CLOSED) == []


def test_closing_needs_human_and_reason():
    with pytest.raises(ApprovalRequired):
        validate_transition(S.SCORED_HR_REVIEW, S.CLOSED, SYSTEM, reason="x")
    with pytest.raises(ReasonRequired):
        validate_transition(S.SCORED_HR_REVIEW, S.CLOSED, HUMAN, R.RECRUITER, reason="  ")
    validate_transition(S.SCORED_HR_REVIEW, S.CLOSED, HUMAN, R.RECRUITER, reason="Not a fit for role")


def test_system_can_flag_manual_review_from_any_open_state():
    for s in S:
        if s in (S.CLOSED, S.NEEDS_MANUAL_REVIEW, S.RESUME_RECEIVED):
            continue
        validate_transition(s, S.NEEDS_MANUAL_REVIEW, SYSTEM)


def test_manual_review_recovery_needs_human():
    with pytest.raises(ApprovalRequired):
        validate_transition(S.NEEDS_MANUAL_REVIEW, S.SCORED_HR_REVIEW, SYSTEM)
    validate_transition(S.NEEDS_MANUAL_REVIEW, S.SCORED_HR_REVIEW, HUMAN, R.RECRUITER)
