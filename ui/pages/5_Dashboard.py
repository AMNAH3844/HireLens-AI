"""Pipeline overview: where every candidate is right now. Hover a box to see what it means."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st

from ui.theme import STATUS_STYLE, esc, setup_page

setup_page("Pipeline", "📊")

from app.services.candidate_service import list_candidates
from app.services.requisition_service import list_requisitions
from db.session import session_scope
from ui import state
from workflow.states import STATUS_LABELS, CandidateStatus as S

user = state.require_login()
state.sidebar(user)

# what each stage means, in plain words ({n} is filled in)
MEANING = {
    S.RESUME_RECEIVED: "uploaded and waiting for Scout to score.",
    S.NEEDS_MANUAL_REVIEW: "could not be scored automatically. They need your manual review.",
    S.SCORED_HR_REVIEW: "scored by Scout and waiting for your decision to approve or decline.",
    S.APPROVED_FOR_SCREENING: "approved by you for a screening call. Echo calls them next.",
    S.SCREENING_PENDING: "in Echo's screening queue, or the call is in progress.",
    S.SCREENING_COMPLETED_HR_REVIEW: "finished the screening call. Read the transcript, then approve for interview or reject.",
    S.APPROVED_FOR_INTERVIEW: "approved for an onsite interview. Move them to Cal-agent3 to schedule.",
    S.INTERVIEW_PROPOSED: "invited by Cal. Waiting for the interview to be confirmed.",
    S.INTERVIEW_SCHEDULED: "have an interview booked. The candidate and interviewers were emailed.",
    S.CLOSED: "closed: declined or no longer in the process.",
}

st.title("Pipeline")
with session_scope() as s:
    jobs = [(r.requisition_id, r.title) for r in list_requisitions(s)]
if not jobs:
    st.info("No jobs yet.")
    st.stop()

options = [None] + [j[0] for j in jobs]
pick = st.selectbox("Job", options, format_func=lambda i: "All jobs" if i is None else next(j[1] for j in jobs if j[0] == i))
with session_scope() as s:
    rows = []
    for jid, title in ([(pick, next(j[1] for j in jobs if j[0] == pick))] if pick else jobs):
        rows += [{**r, "job": title} for r in list_candidates(s, jid)]

by_status: dict[str, list[dict]] = {}
for r in rows:
    by_status.setdefault(r["status"], []).append(r)

boxes, details = [], []
for i, stage in enumerate(S):
    people = by_status.get(stage.value, [])
    n = len(people)
    colour = STATUS_STYLE.get(stage.value, ("#E4DED2", "#6B6358"))[0]
    boxes.append(
        f'<div class="hl-dbox b{i}{"" if n else " zero"}" style="--c:{colour}"><div class="n">{n}</div>'
        f'<div class="l">{esc(STATUS_LABELS[stage])}</div></div>'
    )
    names = [p["name"] or p["filename"] or "Unnamed" for p in people]
    who = ""
    if names:
        who = f'<div class="w">{esc(", ".join(names[:6]))}{f" and {len(names) - 6} more" if len(names) > 6 else ""}</div>'
    text = (f'{n} candidate{"" if n == 1 else "s"} {MEANING[stage]}' if n
            else f'Nobody is here right now. People here are {MEANING[stage].rstrip(".")}.')
    details.append(f'<div class="d{i}"><div class="h">{esc(STATUS_LABELS[stage])}</div><div class="t">{text}</div>{who}</div>')

st.markdown(
    '<div class="hl-dash"><div class="grid">' + "".join(boxes) + '</div><div class="detail">'
    '<div class="dflt"><div class="h" style="font-family:Georgia,serif;color:#7A1F3D;font-size:1.25rem;font-weight:700">Hover over a box</div>'
    "See who is in that stage and what happens next. Each candidate is in one box at a time, so someone with a scheduled "
    "interview no longer counts as “Scored”.</div>" + "".join(details) + "</div></div>",
    unsafe_allow_html=True,
)

if rows:
    st.markdown("&nbsp;", unsafe_allow_html=True)
    st.subheader("Candidates")
    st.dataframe(
        [{"Name": r["name"] or r["filename"], **({} if pick else {"Job": r["job"]}), "Score": r["score"], "Years": r["years"],
          "Stage": STATUS_LABELS[S(r["status"])]} for r in rows],
        hide_index=True, use_container_width=True,
        column_config={"Score": st.column_config.ProgressColumn("Score", min_value=0, max_value=100, format="%.0f")},
    )
