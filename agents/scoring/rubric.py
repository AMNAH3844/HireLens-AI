"""Configurable scoring rubric. Weights are validated here; totals are computed in CODE, not by the model."""
import re
from pathlib import Path

import yaml

from app.core.config import ROOT
from app.schemas.evaluation import CriterionResult

CRITERIA: dict[str, str] = {
    "required_skills": "Required skills (from the job description)",
    "experience": "Experience level (from the job description)",
    "projects": "Related work & projects",
    "education": "Education & certifications",
    "other": "Preferred skills & extras",
}
# Tier 1 = what the job description itself asks for (checked first, most weight).
# Tier 2 = supporting evidence that only refines the picture.
TIERS: dict[str, int] = {"required_skills": 1, "experience": 1, "projects": 2, "education": 2, "other": 2}
TIER_LABELS: dict[int, str] = {1: "Job requirements (checked first)", 2: "Supporting evidence"}
DEFAULT_WEIGHTS: dict[str, float] = {
    "required_skills": 45, "experience": 30, "projects": 12, "education": 8, "other": 5,
}
DEFAULT_JUSTIFICATION = (
    "What the job description asks for (required skills and experience level) carries 75% of the score and is "
    "checked first. Related work, education (only if the job requires it) and preferred skills refine the result."
)
LOW_CONFIDENCE_SHARE = 0.30  # warn when this share of the weight could not be assessed

# Must-have gates: supporting evidence can never rescue a candidate who misses the core requirements.
SKILL_GATE_BELOW = 50.0   # required-skills score under this ...
SKILL_GATE_CAP = 55.0     # ... caps the total here
EXPERIENCE_GATE_BELOW = 50.0
EXPERIENCE_GATE_CAP = 65.0

_EDU_RE = re.compile(
    r"\b(degree|bachelor'?s?|master'?s?|b\.?sc|m\.?sc|b\.?tech|m\.?tech|phd|doctorate|diploma|graduate\s+degree|bs|ms)\b", re.I)


def jd_requires_education(job_description: str) -> bool:
    """Education only counts when the job description itself asks for it."""
    return bool(_EDU_RE.search(job_description or ""))


class RubricError(ValueError):
    pass


def load_default_rubric() -> dict:
    path = Path(ROOT) / "config" / "rubric_default.yaml"
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        weights = {k: float(v) for k, v in data.get("weights", {}).items()}
        if weights:
            return {"weights": weights, "justification": str(data.get("justification", DEFAULT_JUSTIFICATION)).strip()}
    except (OSError, yaml.YAMLError, ValueError):
        pass
    return {"weights": dict(DEFAULT_WEIGHTS), "justification": DEFAULT_JUSTIFICATION}


def validate_weights(weights: dict[str, float]) -> dict[str, float]:
    unknown = set(weights) - set(CRITERIA)
    if unknown:
        raise RubricError(f"Unknown criteria: {', '.join(sorted(unknown))}")
    clean = {k: float(weights.get(k, 0)) for k in CRITERIA}
    if any(v < 0 for v in clean.values()):
        raise RubricError("Weights cannot be negative.")
    total = sum(clean.values())
    if abs(total - 100) > 0.01:
        raise RubricError(f"Weights must add up to 100 (currently {total:g}).")
    return clean


def weighted_total(
    details: dict[str, CriterionResult], weights: dict[str, float]
) -> tuple[float, list[str], list[str]]:
    """Return (score 0-100, criteria excluded as uncertain, warnings).

    A criterion marked 'uncertain' is EXCLUDED and the remaining weights are re-normalised, so missing
    data is never treated as proof that the candidate lacks the skill (brief section 8).
    """
    warnings: list[str] = []
    included = {k: w for k, w in weights.items() if w > 0 and k in details and details[k].status != "uncertain"}
    excluded = [k for k, w in weights.items() if w > 0 and k not in included]
    total_w = sum(weights.values()) or 1.0
    included_w = sum(included.values())

    if included_w == 0:
        warnings.append("Insufficient evidence to score this resume - manual review recommended.")
        return 0.0, excluded, warnings

    score = sum(details[k].score * w for k, w in included.items()) / included_w
    if excluded:
        names = ", ".join(CRITERIA[k] for k in excluded)
        warnings.append(f"Not assessed (evidence unclear, excluded from total): {names}.")
        if (total_w - included_w) / total_w >= LOW_CONFIDENCE_SHARE:
            warnings.append("Low confidence: a large share of the rubric could not be assessed.")
    return round(score, 1), excluded, warnings


def apply_gates(
    score: float, details: dict[str, CriterionResult], min_experience_years: float | None
) -> tuple[float, list[str]]:
    """Cap the total when a core job requirement is clearly not met. Returns (score, warnings)."""
    warnings: list[str] = []
    skills = details.get("required_skills")
    if skills and skills.status != "uncertain" and skills.score < SKILL_GATE_BELOW and score > SKILL_GATE_CAP:
        score = SKILL_GATE_CAP
        warnings.append(f"Score capped at {SKILL_GATE_CAP:g}: fewer than half of the job's required skills are evidenced.")
    exp = details.get("experience")
    if (
        min_experience_years and exp and exp.status != "uncertain"
        and (exp.status == "not_found" or exp.score < EXPERIENCE_GATE_BELOW) and score > EXPERIENCE_GATE_CAP
    ):
        score = EXPERIENCE_GATE_CAP
        warnings.append(f"Score capped at {EXPERIENCE_GATE_CAP:g}: the resume shows less than half of the required experience.")
    return score, warnings
