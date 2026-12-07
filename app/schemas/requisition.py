from pydantic import BaseModel, ConfigDict, Field


class JDDraft(BaseModel):
    """A polished job description proposed by the system. HR edits and finalises it."""
    model_config = ConfigDict(extra="ignore")

    title: str
    summary: str = ""
    responsibilities: list[str] = Field(default_factory=list)
    required_skills: list[str] = Field(default_factory=list)
    preferred_skills: list[str] = Field(default_factory=list)
    min_experience_years: float | None = Field(default=None, ge=0, le=40)
    work_arrangement: str | None = None
    location: str | None = None
    job_description: str  # full polished text (markdown)


class RequisitionSpec(BaseModel):
    """The slice of a requisition that Scout needs. Keeps the agent independent of the database."""
    requisition_id: str
    title: str
    job_description: str
    required_skills: list[str] = Field(default_factory=list)
    preferred_skills: list[str] = Field(default_factory=list)
    min_experience_years: float | None = None
    education_required: bool = False
    entry_level: bool = False  # open to freshers: experience is not scored
    requirement_notes: list[str] = Field(default_factory=list)
    weights: dict[str, float]
