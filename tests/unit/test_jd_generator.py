from app.services.jd_generator import generate_jd, polish_offline
from agents.common.llm_client import LLMError
from tests.fakes import ScriptedLLM

ROUGH = """looking for a backend python developer. build and maintain REST APIs with FastAPI,
work with postgresql and SQL, and ship with docker. needs 3+ years experience. nice to have: AWS and
CI/CD experience. hybrid, based in Lahore."""


def test_offline_polish_extracts_structure():
    d = polish_offline(ROUGH)
    assert d.title == "Backend Python Developer"
    assert {"Python", "FastAPI", "PostgreSQL", "Docker"} <= set(d.required_skills)
    assert set(d.preferred_skills) == {"AWS", "CI/CD"}
    assert d.min_experience_years == 3 and d.work_arrangement == "Hybrid" and d.location == "Lahore"
    assert "## Requirements" in d.job_description and "## Nice to have" in d.job_description


def test_offline_does_not_invent_salary_or_benefits():
    text = polish_offline(ROUGH).job_description.lower()
    assert "salary" not in text and "benefits" not in text


def test_llm_draft_used_when_available():
    canned = {"title": "Backend Engineer", "job_description": "# Backend Engineer\n...", "required_skills": ["Python"]}
    llm = ScriptedLLM(canned)
    draft, engine, _ = generate_jd(ROUGH, None, llm)
    assert draft.title == "Backend Engineer" and engine == "fake-llm"
    assert "<job_description>" in llm.calls[0][1]  # rough text was wrapped as untrusted


def test_llm_failure_falls_back_to_template_with_warning():
    draft, engine, warnings = generate_jd(ROUGH, None, ScriptedLLM(LLMError("boom")))
    assert engine == "offline-template" and any("unavailable" in w for w in warnings) and draft.title


def test_title_is_never_invented_when_it_cannot_be_found():
    draft, _engine, warnings = generate_jd("Need 2+ years experience with Python and Machine Learning.", None, None)
    assert draft.title == "" and "Open Position" not in draft.job_description
    assert "We are looking for a candidate" in draft.job_description
    assert any("job title" in w for w in warnings)


def test_title_hint_is_used():
    draft, _e, warnings = generate_jd("Need 2+ years of Python.", "ML Engineer", None)
    assert draft.title == "ML Engineer" and not any("job title" in w for w in warnings)


def test_plain_sentence_skills_are_all_picked_up():
    d = polish_offline("a person should know python, datasets, pipelines")
    assert d.required_skills == ["Python", "Datasets", "Pipelines"]


def test_skill_phrases_do_not_include_actions_or_split_acronyms():
    d = polish_offline("looking for a backend developer. work with postgresql and SQL, and ship with docker. "
                       "nice to have: AWS and CI/CD experience.")
    assert "Ship With Docker" not in d.required_skills and "Docker" in d.required_skills
    assert d.preferred_skills == ["AWS", "CI/CD"]


def test_someone_is_never_used_as_a_title():
    assert polish_offline("We need someone with experience in machine learning and feature engineering.").title == ""
    d = polish_offline("We need someone with experience in machine learning, feature engineering and model evaluation.")
    assert d.required_skills == ["Machine Learning", "Feature Engineering", "Model Evaluation"]
