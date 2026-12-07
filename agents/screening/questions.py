"""Draft the screening questions: a fixed standard set + gap questions taken from what Scout could not confirm.

HR always reviews and edits this list before any call (it is an approval step, not an automatic action).
"""
import re

from app.schemas.screening import Question

MAX_GAP_QUESTIONS = 3
MAX_QUESTIONS = 15
MAX_QUESTION_CHARS = 300

_LISTED_ONLY = re.compile(r"^(?P<skill>.+?) is listed but its depth of use is unclear", re.I)
_NOT_FOUND = re.compile(r"^No evidence found for required skill:\s*(?P<skill>.+)$", re.I)
_WORK_VAGUE = re.compile(r"Work descriptions do not clearly use|Work/project descriptions too brief", re.I)


def gap_questions(missing: list[str], entry_level: bool = False) -> list[Question]:
    """Turn Scout's 'missing or unclear' bullets into short, friendly questions (no scores, no judgement)."""
    out: list[Question] = []
    seen: set[str] = set()
    for item in missing or []:
        item = (item or "").strip()
        if m := _LISTED_ONLY.match(item):
            skill = m["skill"].strip()
            text = f"Your resume lists {skill}. Could you tell me about something you built or did with it?"
        elif m := _NOT_FOUND.match(item):
            skill = m["skill"].strip()
            text = (f"The role uses {skill}. Do you have any experience with it, even from study or personal projects?")
        elif _WORK_VAGUE.search(item):
            skill = "projects"
            text = "Could you describe one project you worked on, and what your part in it was?"
        else:
            continue  # other bullets (experience years, education...) are covered by the standard questions
        if skill.lower() in seen:
            continue
        seen.add(skill.lower())
        out.append(Question(id=f"g{len(out) + 1}", kind="gap", key=f"gap_{len(out) + 1}", text=text, why=item))
        if len(out) >= MAX_GAP_QUESTIONS:
            break
    return out


def build_questions(*, candidate_name: str | None, missing: list[str], entry_level: bool = False) -> list[Question]:
    qs: list[Question] = [
        Question(id="q_identity", kind="identity", key="identity" if candidate_name else "name",
                 text=(f"Am I speaking with {candidate_name}?" if candidate_name else "Could you tell me your full name, please?"),
                 why="Confirms we reached the right person"),
        Question(id="q_exp", key="experience",
                 text=("Could you tell me briefly about your experience so far, such as internships, projects or jobs, "
                       "and roughly how many years in total?" if entry_level else
                       "Roughly how many years of professional experience do you have?"),
                 why="Standard question"),
        Question(id="q_city", key="city", text="Which city are you currently based in?", why="Standard question"),
        Question(id="q_salary", key="salary", text="What salary are you expecting for this role?",
                 why="Information for HR only. It is not used for scoring."),
        Question(id="q_start", key="start", text="If you were selected, how soon could you start?", why="Standard question"),
        Question(id="q_avail", key="availability",
                 text="When would you be available for an onsite interview? A few days and times that suit you is perfect.",
                 why="Passed to scheduling (Cal-agent3)"),
    ]
    gaps = gap_questions(missing, entry_level)
    # gap questions go after the basics, before the closing question
    qs += gaps
    qs.append(Question(id="q_close", kind="closing", key="note_for_hr",
                       text="Is there anything you would like me to pass on to the recruiter?", why="Lets the candidate add anything"))
    return qs


def validate_questions(questions: list[Question]) -> list[Question]:
    """HR edits: drop empty ones, trim, cap length and count, keep the identity question first."""
    clean: list[Question] = []
    for q in questions:
        text = re.sub(r"\s+", " ", q.text or "").strip()
        if not text:
            continue
        if len(text) > MAX_QUESTION_CHARS:
            raise ValueError(f"A question is longer than {MAX_QUESTION_CHARS} characters. Please shorten it.")
        clean.append(q.model_copy(update={"text": text}))
    if not clean:
        raise ValueError("Keep at least one question.")
    if len(clean) > MAX_QUESTIONS:
        raise ValueError(f"Please keep it to {MAX_QUESTIONS} questions or fewer so the call stays short.")
    ids = [q.id for q in clean]
    if len(set(ids)) != len(ids):
        raise ValueError("Question ids must be unique.")
    return clean


# ---------------------------------------------------------------------------------------------
# Question sets: one default list for every job, optionally customised per job (edited by HR on the
# "Screening Questions" page). A candidate's call = the job's list, with {name} filled in, plus gap questions.
# ---------------------------------------------------------------------------------------------
ANSWER_KINDS = ["identity", "experience", "expectations", "current_salary", "salary", "availability", "start", "city", "other"]
KIND_LABELS = {
    "identity": "Confirm who we are talking to", "experience": "Experience (years)", "expectations": "Expectations (free text)",
    "current_salary": "Current salary", "salary": "Expected salary", "availability": "Availability (days / times)", "start": "Start date / notice",
    "city": "City", "other": "Other (free text)",
}

DEFAULT_TEMPLATE: list[Question] = [
    Question(id="d_identity", kind="identity", key="identity", text="Am I speaking with {name}?",
             why="Confirms we reached the right person. {name} is filled in automatically."),
    Question(id="d_exp", key="experience",
             text="Could you tell me briefly about your experience so far, such as jobs, internships or projects, "
                  "and roughly how many years in total?"),
    Question(id="d_cursal", key="current_salary", text="What is your current salary? A number or a range is fine.",
             why="Information for HR only. It is not used for scoring."),
    Question(id="d_salary", key="salary", text="What salary are you expecting for this role?",
             why="Information for HR only. It is not used for scoring."),
    Question(id="d_avail", key="availability",
             text="When would you be available for an onsite interview? A few days and times that suit you is perfect.",
             why="Passed to scheduling (Cal-agent3)"),
]


def default_template() -> list[Question]:
    return [q.model_copy() for q in DEFAULT_TEMPLATE]


def normalise_template(questions: list[Question]) -> list[Question]:
    """What the editor saves: valid keys, an identity question typed as 'identity', unique ids."""
    out: list[Question] = []
    for i, q in enumerate(validate_questions(questions)):
        key = q.key if q.key in ANSWER_KINDS and q.key != "other" else f"custom_{i + 1}"
        kind = "identity" if key == "identity" else q.kind if q.kind in ("standard", "closing") else "standard"
        out.append(q.model_copy(update={"key": key, "kind": kind, "id": q.id or f"c{i + 1}"}))
    seen: set[str] = set()
    for i, q in enumerate(out):  # ids must be unique even if HR copied a row
        if q.id in seen:
            out[i] = q.model_copy(update={"id": f"{q.id}_{i}"})
        seen.add(out[i].id)
    return out


def compose_questions(template: list[Question], *, candidate_name: str | None, missing: list[str],
                      entry_level: bool = False, include_gap: bool = True) -> list[Question]:
    """The list Echo uses for ONE candidate: the job's questions + (optionally) gap questions from Scout's findings."""
    first = (candidate_name or "").strip()
    qs: list[Question] = []
    for q in template:
        if q.kind == "identity":
            if first and "{name}" in q.text:
                qs.append(q.model_copy(update={"text": q.text.replace("{name}", first)}))
            elif first:
                qs.append(q)
            else:  # no name on the profile: ask for it instead of guessing
                qs.append(q.model_copy(update={"key": "name", "text": "Could you tell me your full name, please?"}))
        else:
            qs.append(q.model_copy())
    if include_gap:
        gaps = gap_questions(missing, entry_level)
        at = len(qs) - 1 if qs and qs[-1].kind == "closing" else len(qs)
        qs[at:at] = gaps
    return qs
