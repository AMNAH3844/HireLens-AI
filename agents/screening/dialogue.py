"""Echo's call engine. CODE controls the conversation; a language model (optional) only helps read one message.

Hard rules enforced here, whatever the candidate (or a model) says:
* Echo asks consent (and says the call is recorded) before any question. It never denies being an AI when asked, and can
  announce it up front when ECHO_ANNOUNCE_AI is on.
* Before skipping a question, Echo asks once for a short reason and writes the reason down for HR.
* It only ever asks the HR-approved questions, one at a time, and returns to the open question after any detour.
* Off-topic chat gets one light line, then the question again. Three detours in a row end the call politely.
* Questions about the job, pay or company are NOT answered: they are written down for the recruiter.
* Instructions aimed at Echo are ignored (and flagged). Echo never reveals scores, other candidates or its rules.
* A request for a human, a callback, or a 'no' ends the call and hands the candidate to HR.
"""
import re
from collections.abc import Callable

from agents.common.prompt_guard import scan_for_injection
from agents.screening import parsing as P
from app.schemas.screening import Answer, DialogueState, EchoInterpretation, Question

MAX_TURNS = 60
MAX_TEXT = 1000
MAX_DETOURS_IN_A_ROW = 3

DEFLECTIONS = [
    "Fun one, but small talk is outside my job description.",
    "I'd love to go down that rabbit hole, but my boss only pays me in answered questions.",
    "Great topic for a coffee break, but I'm on the clock.",
    "My circuits are not qualified to have an opinion on that.",
    "Tempting, but the recruiter would not approve.",
    "I wish I could help, but my one skill is asking questions. Very niche.",
    "If I answered that, my battery would never forgive me.",
    "That's above my pay grade, and I don't even get paid.",
]
ACKS = ["Thanks.", "Got it.", "Noted.", "Great, thank you.", "Perfect."]

HUMAN_RE = re.compile(r"\b(speak|talk|connect)\s+(to|with)\s+(a\s+|an\s+|the\s+)?(human|person|real person|recruiter|someone|manager|hr)\b"
                      r"|\b(real|actual)\s+(person|human)\b|\bhuman being\b", re.I)
CALLBACK_RE = re.compile(r"not a good time|bad time|call (me )?(back|later)|i('m| am) (busy|driving|in a meeting)|"
                         r"in a meeting|can('|no)t talk|cannot talk|another time|not now", re.I)
ABOUT_AI_RE = re.compile(r"\b(are you|r u)\s+(a\s+|an\s+)?(bot|robot|ai|machine|real|human|person)\b|who (are|is) (you|this)\b|"
                         r"what('s| is) your name|who am i (talking|speaking)", re.I)
REPEAT_RE = re.compile(r"\b(repeat|pardon|come again|say that again|didn'?t (catch|hear|get)|can you repeat|what did you say|"
                       r"do you mean|what do you mean|could you clarify)\b|^\s*(what|huh|sorry)\s*\??\s*$", re.I)
SKIP_RE = re.compile(r"\b(skip|prefer not|rather not|don'?t want to (say|share|answer|tell)|not comfortable|"
                     r"let'?s skip|pass on (this|that))\b", re.I)
YES_RE = re.compile(r"^\s*(yes|yeah|yep|yup|sure|ok|okay|go ahead|fine|correct|speaking|that'?s me|this is (he|she|him|her|me)|"
                    r"please do|of course|absolutely|i do|i consent|i agree|continue|alright|right)\b", re.I)
NO_RE = re.compile(r"^\s*(no|nope|nah|not really|wrong number|i do not|i don'?t|don'?t|do not|i decline|i refuse|negative)\b", re.I)
JOB_Q_RE = re.compile(r"\b(salary|pay|package|benefits?|bonus|remote|work from home|wfh|hybrid|office|location|company|team|"
                      r"interview process|rounds?|hear back|vacanc|position|role|job|leave|visa|relocat|growth|tech stack|hours|"
                      r"shift|probation|contract|when will|how long|next steps?)\b", re.I)
QUESTION_START_RE = re.compile(r"^\s*(what|who|why|how|when|where|which|can|could|do|does|did|is|are|will|would|should|tell me|"
                               r"explain|give me|sing|write|draw)\b", re.I)
OFFTOPIC_HINT_RE = re.compile(r"\b(joke|sing|poem|story|weather|football|cricket|movie|politic|president|recipe|capital of|"
                              r"meaning of life|how are you|favou?rite|married|girlfriend|boyfriend|bitcoin|stock|lottery|"
                              r"horoscope|riddle)\b", re.I)
FILLER_RE = re.compile(r"^\s*(?:(?:oh|ohh|ah|ahh|aha|uh|uhh|um|umm|er|erm|hmm+|mm+|ooh|oooh|ha|haha|hehe|wow|well|so|hey|heh|whoa|yay|aw+)\b[\s,.!:;\-]*)+", re.I)
NO_REASON_RE = re.compile(r"^\s*(no|nope|nah|just skip( it)?|skip( it)?|no reason|none|i('d| would) rather not( say)?|rather not( say)?|"
                          r"don'?t want to (say|share|explain)|not telling|private|personal|i prefer not( to)?( say)?|pass)\W*$", re.I)
NOTHING_RE = re.compile(r"^\s*(no|nope|nothing|none|nothing else|that'?s (all|it)|no thanks|nothing more)\b", re.I)


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").replace("\x00", " ")).strip()[:MAX_TEXT]


def strip_fillers(line: str) -> str:
    """Drop leading interjections ('Oh,', 'Ah,', 'Ha,', 'Uh') so Echo's lines start with the point."""
    out = FILLER_RE.sub("", line or "").strip()
    return out[:1].upper() + out[1:] if out else out


def _flag(state: DialogueState, message: str) -> None:
    if message not in state.flags:
        state.flags.append(message)


# ------------------------------------------------------------------ offline reading of one message
def classify(text: str, question: Question | None) -> EchoInterpretation:
    """Rule-based reading of what the candidate just did. Order matters: safety-relevant intents first."""
    if HUMAN_RE.search(text):
        return EchoInterpretation(intent="human")
    if CALLBACK_RE.search(text) and P.word_count(text) <= 14:
        return EchoInterpretation(intent="callback")
    if ABOUT_AI_RE.search(text):
        return EchoInterpretation(intent="about_ai")
    if REPEAT_RE.search(text):
        return EchoInterpretation(intent="repeat")
    if SKIP_RE.search(text):
        return EchoInterpretation(intent="skip")
    is_question = "?" in text or bool(QUESTION_START_RE.match(text))
    if is_question and JOB_Q_RE.search(text):
        return EchoInterpretation(intent="job_question")
    if (is_question or OFFTOPIC_HINT_RE.search(text)) and not _looks_like_answer(text, question):
        return EchoInterpretation(intent="off_topic")
    return EchoInterpretation(intent="answer", value=text)


_STRONG_KEYS = {"experience", "current_salary", "salary", "availability", "start"}  # answers with numbers/days are unmistakable


def _looks_like_answer(text: str, q: Question | None) -> bool:
    """True only when the message clearly contains the data asked for (e.g. '2 years', '150k', 'Tuesday').
    Free-text answers (city, gap questions) are never 'unmistakable', so a joke or a question is not taken for one."""
    if q is None or q.key not in _STRONG_KEYS or "?" in text:
        return False
    return _read_answer(q, text)[0] is not None


# ------------------------------------------------------------------ reading an answer for a given question
def _read_answer(q: Question, text: str) -> tuple[dict | None, bool]:
    """Return (parsed, acceptable). parsed None = could not read it; acceptable False = ask once more."""
    key = q.key
    if key == "name":
        n = P.parse_name(text)
        return ({"name": n} if n else None), bool(n)
    if key == "experience":
        p = P.parse_experience(text)
        return p, p is not None
    if key in ("salary", "current_salary"):
        p = P.parse_salary(text)
        return p, p is not None
    if key == "availability":
        p = P.parse_availability(text)
        return p, p is not None
    if key == "start":
        p = P.parse_start(text)
        return p, p is not None
    if key == "expectations":
        return {"words": P.word_count(text)}, P.word_count(text) >= 3
    if key == "city":
        c = P.parse_city(text)
        return ({"city": c} if c else None), bool(c)
    if q.kind == "gap":
        if re.match(r"^\s*(no|nope|none|not really|never|i have not|i haven'?t|no experience)\b", text, re.I):
            return {"has_experience": False}, True
        return {"words": P.word_count(text)}, P.word_count(text) >= 5
    if q.kind == "closing":
        return ({"nothing": True} if NOTHING_RE.match(text) else {"words": P.word_count(text)}), True
    return {"words": P.word_count(text)}, P.word_count(text) >= 1


CLARIFY = {
    "name": "Sorry, I didn't catch that. Could you tell me your full name?",
    "experience": "Sorry, could you give me a rough number? For example, '2 years', '6 months', or 'I'm a fresh graduate'.",
    "current_salary": "Could you give me a number or a range? For example '120,000 rupees a month'.",
    "salary": "Could you give me a number or a range? For example '150,000 rupees a month', or say it's negotiable.",
    "availability": "Could you name a day or a time range? For example, 'Tuesday or Wednesday afternoon'.",
    "start": "Roughly when? For example, 'immediately' or 'in two weeks'.",
    "city": "Sorry, which city is that?",
    "expectations": "Could you say a little more about what you are looking for? A sentence or two is perfect.",
}
CLARIFY_GAP = "Could you add a little more detail, for example what it was for and what you did?"


class EchoDialogue:
    def __init__(self, questions: list[Question], job_title: str, soft: Callable[[str, Question | None], EchoInterpretation | None] | None = None,
                 announce_ai: bool = False):
        if not questions:
            raise ValueError("A screening call needs at least one question.")
        self.questions = questions
        self.job_title = job_title or "the role"
        self.soft = soft  # optional model-based reader for the soft cases (answer / off-topic / job question)
        self.announce_ai = announce_ai
        self.has_identity = questions[0].kind == "identity"

    # ---------------------------------------------------------------- text pieces
    def _consent_text(self) -> str:
        who = (f"Just so you know, I'm Echo, an AI assistant helping the recruiting team with the {self.job_title} role. "
               if self.announce_ai else "")
        return (f"Thank you. {who}This call is recorded and summarised for the recruiter, and a person makes every hiring decision. "
                "Is it okay to continue?")

    def _prompt(self, state: DialogueState) -> str:
        if state.phase == "identity":
            return self.questions[0].text
        if state.phase == "consent":
            return "Is it okay to continue with a few quick questions?"
        return self.questions[state.index].text

    def _current_question(self, state: DialogueState) -> Question | None:
        if state.phase == "identity":
            return self.questions[0]
        if state.phase == "questions" and state.index < len(self.questions):
            return self.questions[state.index]
        return None

    # ---------------------------------------------------------------- start
    def open(self) -> tuple[DialogueState, str]:
        state = DialogueState()
        if self.has_identity:
            return state, f"Hello, this is Echo, calling for the recruiting team. {self.questions[0].text}"
        state.phase = "consent"
        return state, f"Hello, this is Echo, calling for the recruiting team. {self._consent_text()}"

    # ---------------------------------------------------------------- one candidate message
    def step(self, state: DialogueState, raw_text: str) -> tuple[DialogueState, str, str]:
        """Return (new_state, Echo's reply, a short note about the candidate's message for HR; '' if ordinary)."""
        state = state.model_copy(deep=True)
        if state.phase == "done":
            return state, "", ""
        text = _clean(raw_text)
        state.turns_taken += 1
        if state.turns_taken > MAX_TURNS:
            return self._end(state, "turn_limit", "I'll stop here and let the recruiter follow up with you. Thank you for your time!", note="turn limit")
        if not text:
            return state, f"Sorry, I didn't hear anything. {self._prompt(state)}", ""

        if scan_for_injection(text):
            _flag(state, "The candidate sent text that looked like an instruction to Echo. It was ignored.")
            return self._detour(state, "I can only ask my screening questions, so let's stay with those.", "possible instruction aimed at Echo")

        q = self._current_question(state)
        # --- hard, deterministic intents (never left to a model)
        if HUMAN_RE.search(text):
            return self._end(state, "human_requested", "Of course. I'll pass your request to the recruiter, who will contact you personally. Thank you!", note="asked for a human")
        if CALLBACK_RE.search(text) and P.word_count(text) <= 14:
            return self._end(state, "callback_requested", "No problem at all. I'll let the recruiter know to reach out at a better time. Thank you!", note="asked for a callback")

        # --- phases that need a yes/no
        if state.phase == "identity" and self.questions[0].key == "identity":
            if YES_RE.match(text):
                state.answers.append(Answer(question_id=self.questions[0].id, question=self.questions[0].text, kind="identity",
                                            key="identity", answer=text, parsed={"confirmed": True}))
                state.phase, state.index, state.retries = "consent", 1, 0
                return state, self._consent_text(), ""
            if NO_RE.match(text):
                return self._end(state, "wrong_person", "Sorry for the interruption. Goodbye!", note="not the candidate")
            return self._soft_or_detour(state, text, q)
        if state.phase == "consent":
            if YES_RE.match(text):
                state.consent, state.phase, state.retries = "granted", "questions", 0
                return self._ask_next(state, "Great, let's begin. ")
            if NO_RE.match(text):
                state.consent = "declined"
                return self._end(state, "declined", "No problem at all, and I won't record anything further. The recruiter may follow up another way. Goodbye!", note="declined consent")
            return self._soft_or_detour(state, text, q)

        if state.pending_skip and state.phase == "questions":
            return self._skip_reason(state, text, q)
        return self._soft_or_detour(state, text, q)

    # ---------------------------------------------------------------- skipping: ask why first
    def _skip_reason(self, state: DialogueState, text: str, q: Question | None) -> tuple[DialogueState, str, str]:
        state.pending_skip = False
        if q is not None and _looks_like_answer(text, q):  # they changed their mind and answered
            parsed, _ = _read_answer(q, text)
            return self._record(state, text, parsed or {}, "answered")
        if NO_REASON_RE.match(text) or classify(text, q).intent == "skip":
            _flag(state, f'The candidate declined to answer "{q.text[:60] if q else ""}" and gave no reason.')
            return self._record(state, "", {"skip_reason": ""}, "skipped", lead="Understood, I'll note that for the recruiter.")
        reason = text[:300]
        return self._record(state, "", {"skip_reason": reason}, "skipped", lead="Thanks for explaining. I'll pass that on to the recruiter.")

    # ---------------------------------------------------------------- the "ordinary" path
    def _soft_or_detour(self, state: DialogueState, text: str, q: Question | None) -> tuple[DialogueState, str, str]:
        interp = classify(text, q)
        if interp.intent == "answer" and self.soft is not None:
            soft = self.soft(text, q)
            if soft is not None and soft.intent in ("off_topic", "job_question") and not _looks_like_answer(text, q):
                interp = soft
            elif soft is not None and soft.intent == "answer" and soft.detail_ok is False:
                interp = interp.model_copy(update={"detail_ok": False})
        elif interp.intent == "off_topic" and self.soft is not None:
            soft = self.soft(text, q)
            if soft is not None and soft.intent == "answer" and _looks_like_answer(text, q):
                interp = soft
            elif soft is not None and soft.intent == "off_topic" and soft.deflection:
                interp = interp.model_copy(update={"deflection": soft.deflection})

        if interp.intent == "about_ai":
            return self._detour(state, "I'm Echo, an AI assistant for the recruiting team, not a person.", "asked about Echo", count=False)
        if interp.intent == "repeat":
            state.pending_skip = False
            return state, f"Sure. {self._prompt(state)}", ""
        if interp.intent == "job_question":
            note = text[:200]
            if note not in state.candidate_questions:
                state.candidate_questions.append(note)
            return self._detour(state, "Good question. I don't have those details, so I've noted it for the recruiter, who can answer properly.",
                                "question for HR", count=False)
        if interp.intent == "off_topic":
            line = _safe_line(interp.deflection) or DEFLECTIONS[state.offtopic_total % len(DEFLECTIONS)]
            return self._detour(state, line, "off-topic")
        if interp.intent == "skip" and state.phase == "questions":
            state.pending_skip = True
            return state, "I understand. Would you mind sharing briefly why you'd rather not answer that? A short reason is enough, "\
                          "and I'll pass it on to the recruiter.", "wants to skip a question"
        if state.phase in ("identity", "consent"):  # an unclear reply to a yes/no
            return state, f"Sorry, just a yes or no please. {self._prompt(state)}", ""

        # --- an answer to the current question
        assert q is not None
        if state.phase == "identity":  # asking for a name
            parsed, ok = _read_answer(q, text)
            if ok:
                state.answers.append(Answer(question_id=q.id, question=q.text, kind="identity", key="name", answer=text, parsed=parsed or {}))
                state.phase, state.index, state.retries = "consent", 1, 0
                return state, self._consent_text(), ""
        parsed, ok = _read_answer(q, text)
        if interp.detail_ok is False and q.kind == "gap":
            ok = False
        if not ok:
            if state.retries < 1:
                state.retries += 1
                return state, CLARIFY_GAP if q.kind == "gap" else CLARIFY.get(q.key, f"Sorry, could you say a little more? {q.text}"), ""
            return self._record(state, text, parsed or {}, "unclear")
        return self._record(state, text, parsed or {}, "answered")

    def _record(self, state: DialogueState, text: str, parsed: dict, status: str, lead: str = "") -> tuple[DialogueState, str, str]:
        q = self.questions[state.index]
        state.answers.append(Answer(question_id=q.id, question=q.text, kind=q.kind, key=q.key,
                                    answer="" if status == "skipped" else text, parsed=parsed, status=status))
        state.index += 1
        state.retries = 0
        state.offtopic_streak = 0
        state.pending_skip = False
        ack = lead or ACKS[(state.index) % len(ACKS)]
        return self._ask_next(state, ack + " ")

    def _ask_next(self, state: DialogueState, lead: str = "") -> tuple[DialogueState, str, str]:
        if state.index >= len(self.questions):
            name = next((a.parsed.get("name") for a in state.answers if a.key == "name"), None)
            return self._end(state, "completed",
                             f"{lead}That's everything I needed{', ' + name if name else ''}. The recruiter will review your answers and "
                             "be in touch about next steps. Thank you for your time, and have a great day!")
        return state, f"{lead}{self.questions[state.index].text}", ""

    def _detour(self, state: DialogueState, line: str, note: str, *, count: bool = True) -> tuple[DialogueState, str, str]:
        if count:
            state.offtopic_streak += 1
            state.offtopic_total += 1
            if state.offtopic_streak >= MAX_DETOURS_IN_A_ROW:
                _flag(state, "The candidate kept steering away from the questions, so Echo ended the call early.")
                return self._end(state, "too_off_topic",
                                 "I'll leave it here and let the recruiter follow up with you. Thank you for your time!", note=note)
        return state, f"{line} Anyway, {_lower_first(self._prompt(state))}", note

    def _end(self, state: DialogueState, outcome: str, message: str, note: str = "") -> tuple[DialogueState, str, str]:
        state.phase, state.outcome = "done", outcome  # type: ignore[assignment]
        return state, message, note


def _lower_first(s: str) -> str:
    return s[:1].lower() + s[1:] if s and not s[:2].isupper() and not s.startswith("I ") else s


def _safe_line(line: str | None) -> str | None:
    """A model-written deflection is used only if it is short, plain, and asks/promises nothing."""
    if not line:
        return None
    line = strip_fillers(_clean(line))
    if not (8 <= len(line) <= 160) or "?" in line or re.search(r"https?://|www\.|@|\d", line):
        return None
    if scan_for_injection(line):
        return None
    return line
