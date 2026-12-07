"""Questions Echo-agent2 asks: one default list for every job, which HR can customise for a single job."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pandas as pd
import streamlit as st

from ui.theme import agent_banner, note, setup_page

setup_page("Screening questions", "📝")

from agents.screening.questions import ANSWER_KINDS, DEFAULT_TEMPLATE, KIND_LABELS, compose_questions
from app.schemas.screening import Question
from app.services import question_service as qsvc
from app.services import screening_service as ss
from app.services.engine import get_echo
from app.core.config import get_settings
from integrations.email.factory import build_email
from app.services.requisition_service import list_requisitions
from db.session import session_scope
from ui import state
from workflow.transitions import TransitionError

user = state.require_login()
state.sidebar(user)
echo, echo_note = get_echo()
mailer, _mailer_note = build_email(get_settings())

LABEL_TO_KIND = {v: k for k, v in KIND_LABELS.items()}
WHY_BY_KEY = {q.key: q.why for q in DEFAULT_TEMPLATE}

st.title("Screening questions")
st.markdown(agent_banner("echo", echo_note, "What Echo asks every candidate"), unsafe_allow_html=True)
state.show_flash()
st.markdown(note(
    "Every job starts with the default list below. Change the default to change it everywhere, or pick a job to give it "
    "its own list. Use <b>{name}</b> where the candidate's name should go. Echo always asks for consent and says the call "
    "is recorded, whatever you edit here."), unsafe_allow_html=True)

with session_scope() as s:
    jobs = [(r.requisition_id, r.title) for r in list_requisitions(s)]

# coming from an approval pop-up ("Modify questions first"): open this job's own list, so saving queues its candidates
came_from_approval = bool(st.session_state.get("qs_pending")) and bool(st.session_state.get("qs_job"))
scope = st.radio("Edit the questions for", ["Default for all jobs", "One specific job"], horizontal=True,
                 index=1 if came_from_approval else 0, key="qs_scope_pending" if came_from_approval else "qs_scope")
req_id = None
if scope == "One specific job":
    if not jobs:
        st.info("Create a job first.")
        st.stop()
    ids = [j[0] for j in jobs]
    start = ids.index(st.session_state["qs_job"]) if st.session_state.get("qs_job") in ids else 0
    req_id = st.selectbox("Job", ids, index=start, format_func=lambda i: next(j[1] for j in jobs if j[0] == i))
    st.session_state["qs_job"] = req_id

with session_scope() as s:
    if req_id:
        current = qsvc.get_for_requisition(s, req_id)
    else:
        qs, gap = qsvc.get_default(s)
        current = {"questions": qs, "include_gap": gap, "customised": True}

pending = st.session_state.get("qs_pending", []) if req_id else []
if req_id:
    st.markdown("**Using:** " + ("this job's own list" if current["customised"] else "the default list (not customised yet)"))
if pending:
    st.info(f"You approved {len(pending)} candidate(s) for screening. When you press **Save questions**, "
            "they join the call queue automatically, in the order you approved them.")

df = pd.DataFrame({
    "Question": [q.text for q in current["questions"]],
    "Echo reads the answer as": [KIND_LABELS.get(q.key if q.key in KIND_LABELS else "other") for q in current["questions"]],
})
edited = st.data_editor(
    df, num_rows="dynamic", hide_index=True, key=f"qed_{req_id or 'default'}",
    column_config={
        "Question": st.column_config.TextColumn("Question", width="large", required=True, max_chars=300),
        "Echo reads the answer as": st.column_config.SelectboxColumn(
            "Echo reads the answer as", options=list(KIND_LABELS.values()), required=True,
            help="Tells Echo what a good answer looks like, so it can ask again if the answer is unclear."),
    },
)
include_gap = False  # Echo asks only the questions in this list

if any(q.kind == "identity" for q in current["questions"]) and not edited["Question"].astype(str).str.contains(r"\{name\}", regex=True).any():
    st.caption("No {name} in the list: Echo will not confirm who it is speaking to.")


def to_questions() -> list[Question]:
    out = []
    for i, row in edited.reset_index(drop=True).iterrows():
        text = str(row["Question"] or "").strip()
        if not text or text.lower() == "nan":
            continue
        kind = LABEL_TO_KIND.get(row["Echo reads the answer as"], "other")
        key = kind if kind in ANSWER_KINDS else "other"
        out.append(Question(id=f"q{i + 1}", kind="identity" if key == "identity" else "standard", key=key, text=text,
                            why=WHY_BY_KEY.get(key, "")))
    return out


def go_to_screening(queued: int, no_phone: int) -> None:
    msg = f"Questions saved. {queued} call(s) added to the queue; the first one has started." if queued else "Questions saved."
    if no_phone:
        msg += f" {no_phone} candidate(s) have no phone number: see the Screening page."
    st.session_state.pop("qs_pending", None)
    state.flash(msg)
    st.switch_page("pages/3_Screening_Review.py")


def save() -> None:
    queued = no_phone = 0
    try:
        qs = to_questions()
        with session_scope() as s:
            u = state.db_user(s)
            if req_id:
                qsvc.save_for_requisition(s, user=u, requisition_id=req_id, questions=qs, include_gap=include_gap)
                ss.refresh_queued(s, requisition_id=req_id, echo=echo)
                queued = ss.queue_waiting(s, requisition_id=req_id, user=u, echo=echo, mailer=mailer)  # approving the questions = joining the queue
                no_phone = ss.waiting_without_phone(s, req_id)
            else:
                qsvc.save_default(s, user=u, questions=qs, include_gap=include_gap)
    except (ValueError, TransitionError) as exc:
        st.error(str(exc))
        return
    if req_id and (queued or no_phone or pending):
        go_to_screening(queued, no_phone)
    state.flash("Questions saved.")
    st.rerun()


if st.button("Save questions", type="primary"):
    save()
if req_id and current["customised"]:
    if st.button("Go back to the default list for this job"):
        try:
            with session_scope() as s:
                u = state.db_user(s)
                qsvc.reset_requisition(s, user=u, requisition_id=req_id)
                ss.refresh_queued(s, requisition_id=req_id, echo=echo)
                queued = ss.queue_waiting(s, requisition_id=req_id, user=u, echo=echo, mailer=mailer)
                no_phone = ss.waiting_without_phone(s, req_id)
        except (ValueError, TransitionError) as exc:
            st.error(str(exc))
        else:
            if queued or no_phone:
                go_to_screening(queued, no_phone)
            state.flash("This job now uses the default questions.")
            st.rerun()

st.markdown("&nbsp;")
with st.expander("Preview: what a call would sound like"):
    sample = compose_questions(to_questions() or current["questions"], candidate_name="Alex Morgan",
                               missing=["MySQL is listed but its depth of use is unclear"], include_gap=include_gap)
    for q in sample:
        st.markdown(f"- {q.text}" + (f"  \n  <small>({q.why})</small>" if q.why and q.kind != "gap" else ""), unsafe_allow_html=True)
