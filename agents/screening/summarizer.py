"""Turn a finished call into what HR reviews. Candidate statements and Echo's interpretation are kept apart (FR-07)."""
from app.schemas.screening import DialogueState, Question

CALL_STATUS = {
    "completed": "completed", "declined": "declined", "wrong_person": "failed", "human_requested": "human_requested",
    "callback_requested": "callback_requested", "too_off_topic": "incomplete", "turn_limit": "incomplete", "ended_by_hr": "incomplete", "no_answer": "no_answer", "hung_up": "incomplete", "call_failed": "failed", "": "incomplete",
}
NEEDS_HR_FOLLOW_UP = {"ended_by_hr", "declined", "wrong_person", "human_requested", "callback_requested", "too_off_topic", "turn_limit", "no_answer", "hung_up", "call_failed"}
NEXT_STEP = {
    "completed": "HR to read the answers and decide whether to move this candidate to interview scheduling.",
    "declined": "The candidate declined the call or recording. Contact them another way, or close the application.",
    "wrong_person": "The person who answered was not the candidate. Check the phone number on the profile.",
    "human_requested": "The candidate asked to speak to a person. Please contact them directly.",
    "callback_requested": "The candidate asked for another time. Please arrange a callback.",
    "no_answer": "The candidate did not pick up. Email them to ask when they are available, or try the call again later.",
    "hung_up": "The candidate hung up before the questions were finished. Read what was said, then email or call again.",
    "call_failed": "The call could not be connected. Check the phone number, then try again or email the candidate.",
    "too_off_topic": "The call ended early because the candidate kept moving away from the questions. Review the transcript.",
    "turn_limit": "The call ended early because it ran too long. Review the transcript.",
    "ended_by_hr": "The call was ended by HR before all questions were asked. Review the transcript or run it again.",
}


def _fmt_salary(p: dict) -> str:
    if p.get("negotiable"):
        return "negotiable"
    if "amount" in p:
        return f"{p['amount']:,.0f} {p.get('currency', '')}".strip()
    return ""


def build_result(questions: list[Question], state: DialogueState) -> dict:
    by_id = {a.question_id: a for a in state.answers}
    answers = [a.model_dump() for a in state.answers]
    for q in questions:  # questions never reached are listed as not asked
        if q.id not in by_id:
            answers.append({"question_id": q.id, "question": q.text, "kind": q.kind, "key": q.key, "answer": "",
                            "parsed": {}, "status": "not_asked"})

    said, read = [], []
    for a in state.answers:
        if a.status == "skipped":
            why = a.parsed.get("skip_reason")
            said.append(f"{a.key}: the candidate chose not to answer" + (f' (reason given: "{why[:120]}")' if why else " (no reason given)"))
            continue
        if not a.answer or a.kind == "identity":
            continue
        quote = a.answer if len(a.answer) <= 160 else a.answer[:157] + "..."
        said.append(f'{a.key}: "{quote}"')
        p = a.parsed
        if a.key == "experience" and "years" in p:
            read.append(f"Experience reads as about {p['years']:g} year(s)" + (" (fresher)" if p.get("fresher") else "") + ". Not verified.")
        elif a.key == "current_salary" and _fmt_salary(p):
            read.append(f"Current salary reads as {_fmt_salary(p)}. For HR information only; it is not scored.")
        elif a.key == "salary" and _fmt_salary(p):
            read.append(f"Expected salary reads as {_fmt_salary(p)}. For HR information only; it is not scored.")
        elif a.key == "start" and p:
            read.append("Could start immediately." if p.get("immediate") else
                        f"Could start in about {p['days']} day(s)." if "days" in p else "Gave a start time in words; see the answer.")
        elif a.kind == "gap":
            if p.get("has_experience") is False:
                read.append(f'Gap "{a.key}": the candidate says they have no experience with it.')
            else:
                read.append(f'Gap "{a.key}": the candidate gave a {p.get("words", 0)}-word answer. HR should judge whether it closes the gap.')
        if a.status == "unclear":
            read.append(f'The answer to "{a.question[:60]}" stayed unclear.')

    availability = None
    av = next((a for a in state.answers if a.key == "availability" and a.answer), None)
    if av:
        availability = {"raw": av.answer, **av.parsed}

    unresolved = list(state.candidate_questions)
    unresolved += [f'No clear answer: {a.question}' for a in state.answers if a.status == "unclear"]
    unresolved += [f'Skipped by the candidate: {a.question}' for a in state.answers if a.status == "skipped"]
    unresolved += [f'Not asked: {a["question"]}' for a in answers if a["status"] == "not_asked"]

    if state.outcome == "no_answer":
        unresolved = []
    summary = ("The phone was not picked up, so no questions were asked." if state.outcome == "no_answer" else
               ("The candidate said: " + "; ".join(said) + ".") if said else "The candidate did not answer any questions.")
    return {
        "answers": answers,
        "candidate_stated_availability": availability,
        "unresolved_questions": unresolved,
        "summary": summary,
        "agent_interpretation": " ".join(read) if read else "Nothing to interpret.",
        "recommended_next_step": NEXT_STEP.get(state.outcome, NEXT_STEP["too_off_topic"]),
        "call_status": CALL_STATUS.get(state.outcome, "incomplete"),
        "consent_status": state.consent,
        "flags": list(state.flags),
    }
