"""Requirement clean-up, fresher handling and the two-column resume layout (all synthetic data)."""
from agents.scoring.agent import ScoutAgent
from agents.scoring.requirements import detect_entry_level, normalise_requirements
from agents.scoring.rule_engine import estimate_years, extract_profile, split_sections
from app.schemas.requisition import RequisitionSpec
from agents.scoring.rubric import DEFAULT_WEIGHTS

# Shaped like a two-column PDF export: merged headings, interleaved columns, a wrapped tech-stack line.
TWO_COLUMN = """SANA MALIK, Full-stack web developer | UI/UX Designer
INTRODUCTION CONTACT
I am a recent Computer Science graduate (BSCS) with
experience in full-stack web development and hands-on experience
across frontend, backend, and database development. I Garden Town Road, Lahore
sana.malik@example.com
PROFESSIONAL EXPERIENCE EDUCATION
Example University, Lahore
2022-2024
Graphic Designer and Social Media Manager Intern
Bachelor of Science in Computer Science
2026
Pakistan International School
2020–2022
CLIENT-BASED PROJECTS WordPress And Freelancing
Shopsie - Mobile App for Smart Shopping
A mobile application enabling users to create shopping lists and find routes to nearby stores.
Technical Skills Figma
and streamline deliveries. Developed using React Native,
JavaScript
Node.js, Express.js, MySQL, and REST APIs.
SKILLS
Canva
Git & GitHub
"""

FRESHER_REQS = ["MySQL", "React", "Web Developemnt", "Backend", "Mysql Database", "Can Be A Fresher", "Fresh Graducate"]


def _spec(skills, entry, **kw):
    return RequisitionSpec(requisition_id="r", title="Web developer", job_description="Web developer role.",
                           required_skills=skills, entry_level=entry, weights=dict(DEFAULT_WEIGHTS), **kw)


def test_fresher_phrases_are_not_skills_and_typos_are_merged():
    r = normalise_requirements(FRESHER_REQS, "Experience with Fresh Graducate")
    assert r.skills == ["MySQL", "React", "Web Development", "Backend Development"]
    assert r.entry_level
    assert any("duplicates" in n for n in r.notes)


def test_entry_level_detection_ignores_negations():
    assert detect_entry_level("Freshers are welcome to apply")
    assert detect_entry_level("Entry-level position, no experience required")
    assert not detect_entry_level("We do not hire freshers for this role")
    assert not detect_entry_level("5+ years of experience in Python")


def test_ordinary_skills_are_left_alone():
    r = normalise_requirements(["Python", "python", "Machine Learning", "Kubernetes"])
    assert r.skills == ["Python", "Machine Learning", "Kubernetes"]
    assert not r.entry_level


def test_two_column_layout_profile_and_sections():
    p = extract_profile(TWO_COLUMN)
    assert p.full_name == "Sana Malik"
    assert p.address == "Garden Town Road, Lahore"
    assert p.education == ["Bachelor of Science in Computer Science"]
    sections = split_sections(TWO_COLUMN)
    assert "projects" in sections and "skills" in sections and "education" in sections
    # study dates must not be counted as work experience
    assert estimate_years(sections, TWO_COLUMN)[0] is None


def test_fresher_job_scores_high_and_experience_is_not_counted():
    reqs = normalise_requirements(["MySQL", "React", "Web Development", "Backend", "Fresher"])
    res = ScoutAgent(None).score(candidate_id="c", spec=_spec(reqs.skills, reqs.entry_level), resume_text=TWO_COLUMN)
    assert res.criterion_details["experience"].status == "uncertain"
    assert res.weights_used["experience"] == 0
    assert res.overall_score >= 75
    assert not any("capped" in w for w in res.parsing_warnings)


def test_same_resume_is_judged_on_experience_when_the_job_wants_it():
    res = ScoutAgent(None).score(
        candidate_id="c", spec=_spec(["MySQL", "React", "Backend Development"], False, min_experience_years=3),
        resume_text=TWO_COLUMN)
    assert res.criterion_details["experience"].status != "uncertain" or res.criterion_scores["experience"] == 0
    fresher = ScoutAgent(None).score(candidate_id="c", spec=_spec(["MySQL", "React", "Backend Development"], True), resume_text=TWO_COLUMN)
    assert res.overall_score <= fresher.overall_score


def test_tech_stack_sentence_in_a_project_counts_as_real_use():
    res = ScoutAgent(None).score(candidate_id="c", spec=_spec(["MySQL"], True), resume_text=TWO_COLUMN)
    assert res.criterion_details["required_skills"].status == "found"
