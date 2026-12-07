import pytest

from agents.scoring.rubric import load_default_rubric
from app.schemas.requisition import RequisitionSpec
from tests.helpers import generate_synthetic


@pytest.fixture(autouse=True)
def _no_call_link_mode(monkeypatch):
    """Tests run in the old 'queue' mode unless a test turns the emailed call link on itself, whatever is in the real .env."""
    monkeypatch.setenv("CALL_LINK_BASE_URL", "")


@pytest.fixture(scope="session")
def resumes(tmp_path_factory):
    return generate_synthetic(tmp_path_factory.mktemp("resumes"))


@pytest.fixture()
def spec():
    return RequisitionSpec(
        requisition_id="req_test",
        title="Backend Python Developer",
        job_description="Build REST APIs with FastAPI and PostgreSQL. Docker required.",
        required_skills=["Python", "FastAPI", "PostgreSQL", "SQL", "Docker", "REST APIs"],
        preferred_skills=["AWS", "CI/CD"],
        min_experience_years=3,
        weights=load_default_rubric()["weights"],
    )
