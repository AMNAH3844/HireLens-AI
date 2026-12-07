"""Data shapes for Echo-agent2 (screening call)."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Kind = Literal["identity", "standard", "gap", "closing"]


class Question(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    kind: Kind = "standard"
    key: str = ""          # which field it fills: name, experience, city, salary, start, availability, gap_1 ...
    text: str
    why: str = ""          # shown to HR only ("Resume lists MySQL but depth unclear")


class Turn(BaseModel):
    role: Literal["agent", "candidate"]
    text: str
    note: str = ""         # e.g. 'off-topic', 'question for HR' (shown to HR only)


class Answer(BaseModel):
    question_id: str
    question: str
    kind: str
    key: str
    answer: str = ""                     # what the candidate said (verbatim, trimmed)
    parsed: dict = Field(default_factory=dict)   # machine-readable reading, e.g. {"years": 2}
    status: Literal["answered", "unclear", "skipped", "not_asked"] = "answered"


class DialogueState(BaseModel):
    """Everything needed to continue a call after a page reload. Stored as JSON on the Screening row."""
    phase: Literal["identity", "consent", "questions", "done"] = "identity"
    index: int = 0                         # position in the question list
    retries: int = 0                       # clarification attempts for the current question
    pending_skip: bool = False             # Echo asked why the candidate wants to skip; waiting for the reason
    offtopic_streak: int = 0
    offtopic_total: int = 0
    turns_taken: int = 0
    consent: Literal["granted", "declined", "not_asked"] = "not_asked"
    outcome: Literal["", "completed", "declined", "wrong_person", "human_requested", "callback_requested",
                     "too_off_topic", "turn_limit", "ended_by_hr", "no_answer", "hung_up", "call_failed"] = ""
    answers: list[Answer] = Field(default_factory=list)
    candidate_questions: list[str] = Field(default_factory=list)   # things the candidate asked HR
    flags: list[str] = Field(default_factory=list)


class EchoInterpretation(BaseModel):
    """What the (optional) language model returns for ONE candidate message. Code decides what happens next."""
    model_config = ConfigDict(extra="ignore")

    intent: Literal["answer", "off_topic", "job_question", "repeat", "skip", "human", "callback", "yes", "no", "about_ai"]
    value: str | None = None            # cleaned answer text, if intent == answer
    deflection: str | None = None       # one short playful sentence, only for off_topic
    detail_ok: bool | None = None       # for gap questions: is the answer concrete enough?
