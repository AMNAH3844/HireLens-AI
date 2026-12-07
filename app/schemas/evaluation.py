"""Pydantic schemas for Scout-agent1 output (brief FR-03 / section 8, Agent 1)."""
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

CriterionStatus = Literal["found", "partial", "not_found", "uncertain"]


class CriterionResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    score: float = Field(ge=0, le=100)
    status: CriterionStatus
    reasoning: str = ""
    evidence: list[str] = Field(default_factory=list)

    @field_validator("score", mode="before")
    @classmethod
    def _clamp(cls, v):
        v = float(v)  # raises for non-numbers -> validation error
        return max(0.0, min(100.0, v))


class CandidateProfile(BaseModel):
    model_config = ConfigDict(extra="ignore")

    full_name: str | None = None
    email: str | None = None
    phone: str | None = None
    address: str | None = None
    current_title: str | None = None
    total_years_experience: float | None = Field(default=None, ge=0, le=60)
    skills: list[str] = Field(default_factory=list)
    education: list[str] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)


class ScoutLLMOutput(BaseModel):
    """What the model (or the offline engine) returns. The total score is computed in code."""
    model_config = ConfigDict(extra="ignore")

    profile: CandidateProfile
    criteria: dict[str, CriterionResult]
    missing_or_unclear: list[str] = Field(default_factory=list)
    recommendation_note: str = ""


class ScoutResult(BaseModel):
    candidate_id: str
    requisition_id: str
    overall_score: float = Field(ge=0, le=100)
    criterion_scores: dict[str, float]
    criterion_details: dict[str, CriterionResult]
    weights_used: dict[str, float]
    profile: CandidateProfile
    missing_or_unclear_items: list[str]
    parsing_warnings: list[str]
    recommendation_for_human_review: str
    model_version: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
