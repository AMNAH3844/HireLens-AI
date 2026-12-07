import pytest

from agents.scoring.rubric import (
    DEFAULT_WEIGHTS, TIERS, RubricError, apply_gates, jd_requires_education, validate_weights, weighted_total,
)
from app.schemas.evaluation import CriterionResult as C


def _d(**kw):
    return {k: C(score=s, status=st) for k, (s, st) in kw.items()}


def test_default_weights_are_valid():
    assert validate_weights(DEFAULT_WEIGHTS)


@pytest.mark.parametrize("w", [{"required_skills": 50}, {"bogus": 100}, {"required_skills": 120, "experience": -20}])
def test_invalid_weights_rejected(w):
    with pytest.raises(RubricError):
        validate_weights(w)


def test_job_requirements_carry_most_of_the_weight():
    tier1 = sum(w for k, w in DEFAULT_WEIGHTS.items() if TIERS[k] == 1)
    assert tier1 >= 70 and {k for k in TIERS if TIERS[k] == 1} == {"required_skills", "experience"}


def test_total_is_weighted_average():
    d = _d(required_skills=(100, "found"), experience=(0, "not_found"), projects=(50, "partial"),
           education=(100, "found"), other=(100, "found"))
    total, excluded, _ = weighted_total(d, DEFAULT_WEIGHTS)
    w = DEFAULT_WEIGHTS
    assert total == pytest.approx(round((100 * w["required_skills"] + 50 * w["projects"] + 100 * w["education"] + 100 * w["other"]) / 100, 1), abs=0.06)
    assert excluded == []


def test_uncertain_is_excluded_not_counted_as_zero():
    d = _d(required_skills=(80, "found"), experience=(0, "uncertain"), projects=(0, "uncertain"),
           education=(100, "found"), other=(0, "uncertain"))
    total, excluded, warnings = weighted_total(d, DEFAULT_WEIGHTS)
    w = DEFAULT_WEIGHTS
    assert total == pytest.approx((80 * w["required_skills"] + 100 * w["education"]) / (w["required_skills"] + w["education"]), abs=0.06)
    assert set(excluded) == {"experience", "projects", "other"}
    assert any("Low confidence" in x for x in warnings)


def test_gate_caps_score_when_required_skills_are_mostly_missing():
    d = _d(required_skills=(30, "partial"), experience=(100, "found"), projects=(100, "found"),
           education=(100, "found"), other=(100, "found"))
    total, _, _ = weighted_total(d, DEFAULT_WEIGHTS)
    capped, warns = apply_gates(total, d, 2)
    assert total > 55 and capped == 55 and any("required skills" in w for w in warns)


def test_gate_caps_score_when_required_experience_is_clearly_missing():
    d = _d(required_skills=(100, "found"), experience=(0, "not_found"), projects=(100, "found"),
           education=(100, "found"), other=(100, "found"))
    capped, warns = apply_gates(95, d, 2)
    assert capped == 65 and any("experience" in w for w in warns)
    assert apply_gates(95, d, None)[0] == 95  # no minimum set -> no experience gate


def test_gates_do_not_fire_on_unknown_data_or_good_candidates():
    d = _d(required_skills=(0, "uncertain"), experience=(0, "uncertain"), projects=(80, "found"),
           education=(0, "uncertain"), other=(0, "uncertain"))
    assert apply_gates(90, d, 3) == (90, [])


def test_education_counts_only_when_job_asks_for_it():
    assert jd_requires_education("Bachelor's degree in Computer Science required")
    assert jd_requires_education("Must hold a BS or MS.")
    assert not jd_requires_education("Build REST APIs with FastAPI. 3+ years of Python experience.")


def test_all_uncertain_gives_zero_with_warning():
    d = _d(**{k: (0, "uncertain") for k in DEFAULT_WEIGHTS})
    total, _, warnings = weighted_total(d, DEFAULT_WEIGHTS)
    assert total == 0 and any("Insufficient" in w for w in warnings)
