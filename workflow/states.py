"""Candidate lifecycle states, roles and actor types (brief section 9)."""
from enum import Enum


class CandidateStatus(str, Enum):
    RESUME_RECEIVED = "resume_received"
    NEEDS_MANUAL_REVIEW = "needs_manual_review"
    SCORED_HR_REVIEW = "scored_hr_review"
    APPROVED_FOR_SCREENING = "approved_for_screening"
    SCREENING_PENDING = "screening_pending"
    SCREENING_COMPLETED_HR_REVIEW = "screening_completed_hr_review"
    APPROVED_FOR_INTERVIEW = "approved_for_interview"
    INTERVIEW_PROPOSED = "interview_proposed"
    INTERVIEW_SCHEDULED = "interview_scheduled"
    CLOSED = "closed"

    @property
    def label(self) -> str:
        return STATUS_LABELS[self]


STATUS_LABELS = {
    CandidateStatus.RESUME_RECEIVED: "Resume Received",
    CandidateStatus.NEEDS_MANUAL_REVIEW: "Needs Manual Review",
    CandidateStatus.SCORED_HR_REVIEW: "Scored - HR Review",
    CandidateStatus.APPROVED_FOR_SCREENING: "Approved for Screening",
    CandidateStatus.SCREENING_PENDING: "Screening Scheduled / Pending",
    CandidateStatus.SCREENING_COMPLETED_HR_REVIEW: "Screening Completed - HR Review",
    CandidateStatus.APPROVED_FOR_INTERVIEW: "Approved for Interview",
    CandidateStatus.INTERVIEW_PROPOSED: "Interview Proposed",
    CandidateStatus.INTERVIEW_SCHEDULED: "Interview Scheduled",
    CandidateStatus.CLOSED: "Closed",
}


class Role(str, Enum):
    ADMIN = "admin"
    RECRUITER = "recruiter"
    HIRING_MANAGER = "hiring_manager"


class ActorType(str, Enum):
    HUMAN = "human"
    SYSTEM = "system"  # an agent or the workflow engine
