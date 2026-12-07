"""Add resumes in a pop-up (Scout-agent1 scores them one by one), then review and finalise profiles."""
import sys
import uuid
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st

from ui.theme import (
    agent_banner, chips, criterion_row, esc, note, queue_row, quote, score_pill, setup_page, stat_card,
    status_badge, tier_header,
)

setup_page("Resume review", "📄")

from agents.scoring.rubric import CRITERIA, TIER_LABELS, TIERS
from app.services import candidate_service as cs
from app.core.config import get_settings
from app.services.audit_service import list_events
from app.services.deletion_service import delete_candidate
from app.services import question_service as qsvc
from app.services import call_link_service as cls
from app.services import screening_service as ss
from app.services.engine import get_echo, get_scout
from app.services.requisition_service import list_requisitions
from db.models.requisition import Requisition
from integrations.email.factory import build_email
from db.session import session_scope
from ui import state
from workflow.states import CandidateStatus as S
from workflow.transitions import TransitionError

user = state.require_login()
state.sidebar(user)
scout, engine_note = get_scout()
echo, _echo_note = get_echo()
mailer, _mailer_note = build_email(get_settings())

FILTERS = {
    "All": None,
    "Awaiting my review": {S.SCORED_HR_REVIEW.value},
    "Finalised for screening": {S.APPROVED_FOR_SCREENING.value},
    "Needs manual review": {S.NEEDS_MANUAL_REVIEW.value},
    "Closed": {S.CLOSED.value},
}
OUTCOME_TEXT = {"scored": "scored", "manual_review": "need manual review", "duplicate": "already uploaded",
                "rejected": "rejected", "error": "failed"}


@st.dialog("Approve for screening", width="large")
def approve_dialog(cid: str, name: str, req_id: str) -> None:
    with session_scope() as s_:
        qset = qsvc.get_for_requisition(s_, req_id)
    st.markdown(f"**{esc(name or 'This candidate')}** will be approved for a screening call with Echo-agent2.", unsafe_allow_html=True)
    st.markdown("**Echo will ask these questions** " + ("(this job's own list):" if qset["customised"] else "(the default list):"))
    for i, q in enumerate(qset["questions"], 1):
        st.markdown(f"{i}. {q.text.replace('{name}', name or 'the candidate')}")
    if qset["include_gap"]:
        st.caption("Echo also adds up to 3 short questions about things the resume did not make clear.")
    st.caption("The candidate is emailed a private link. The call starts in their browser when they open it." if cls.link_mode()
               else "Calls start one at a time, in the order you approve profiles.")
    c1, c2 = st.columns(2)
    if c1.button("Use these questions and start", type="primary", key=f"dlg_use_{cid}"):
        try:
            with session_scope() as s_:
                approved = ss.approve_for_screening(s_, candidate_id=cid, user=state.db_user(s_), echo=echo,
                                                    use_default=True, mailer=mailer)
                has_phone = bool((approved.phone or "").strip())
                has_email = bool((approved.email or "").strip())
        except (ValueError, TransitionError) as exc:
            st.error(str(exc))
            return
        if cls.link_mode():
            if has_email:
                state.flash(f"{name or 'Candidate'} approved. An email with the call link was sent. Open Screening to follow the call.")
            else:
                state.flash(f"{name or 'Candidate'} approved, but the resume has no email address, so no link was sent. "
                            "Open Screening to add an email or copy the link.", "warning")
        elif has_phone:
            state.flash(f"{name or 'Candidate'} approved and added to the call queue. Open Screening to follow the call.")
        else:
            state.flash(f"{name or 'Candidate'} approved, but the resume has no phone number, so no call was queued. "
                        "Open Screening to add one or email the candidate.", "warning")
        st.rerun()
    if c2.button("Modify questions first", key=f"dlg_mod_{cid}"):
        try:
            with session_scope() as s_:
                ss.approve_for_screening(s_, candidate_id=cid, user=state.db_user(s_), echo=echo, use_default=False)
        except (ValueError, TransitionError) as exc:
            st.error(str(exc))
            return
        st.session_state["qs_job"] = req_id
        st.session_state["qs_pending"] = list(dict.fromkeys(st.session_state.get("qs_pending", []) + [cid]))
        state.go("pages/3_Screening_Questions.py")


# ====================================================================== pop-up uploader
try:  # newer Streamlit can refresh the page when the pop-up is closed with the X
    _dialog = st.dialog("Add resumes", width="large", on_dismiss="rerun")
except TypeError:
    _dialog = st.dialog("Add resumes", width="large")


def _remove_from_queue(item_id: str) -> None:
    st.session_state["queue"] = [q for q in st.session_state.get("queue", []) if q["id"] != item_id]


@_dialog
def upload_dialog(req_id: str) -> None:
    ss = st.session_state
    queue = ss.setdefault("queue", [])
    st.markdown('<div class="hl-dlg">Drop a resume in the box (PDF or DOCX). <b>Scout-agent1 scores each one automatically, one by one.</b> '
                "Keep adding more, then press Done or close this window.</div>", unsafe_allow_html=True)

    files = st.file_uploader(
        "Add resumes", type=["pdf", "docx"], accept_multiple_files=True,
        key=f"dlg_up_{ss.get('dlg_n', 0)}", label_visibility="collapsed",
    )
    if files:
        for f in files:
            data = f.getvalue()
            queue.append({"id": uuid.uuid4().hex[:8], "name": f.name, "size_kb": len(data) / 1024, "data": data,
                          "state": "waiting", "detail": "", "score": None, "outcome": None})
        ss["dlg_n"] = ss.get("dlg_n", 0) + 1       # fresh, empty drop box
        st.rerun(scope="fragment")

    current = next((q for q in queue if q["state"] == "waiting"), None)
    for q in queue:
        shown = "scoring" if q is current else q["state"]
        c_row, c_x = st.columns([14, 1])
        c_row.markdown(queue_row(q["name"], q["size_kb"], shown, q["detail"], q["score"]), unsafe_allow_html=True)
        if q["state"] == "waiting" and q is not current:
            c_x.button("✕", key=f"rm_{q['id']}", on_click=_remove_from_queue, args=(q["id"],), help="Remove from the queue")

    if current:  # score the next resume, then refresh the pop-up to show it and move on
        try:
            with session_scope() as s:
                out = cs.process_resume(
                    s, requisition=s.get(Requisition, req_id), filename=current["name"], data=current["data"],
                    user=state.db_user(s), scout=get_scout()[0],
                )
        except Exception as exc:  # one bad file must never stop the others
            out = cs.UploadOutcome(current["name"], "error", f"Unexpected error ({type(exc).__name__}). The file was skipped.")
        current.update(state=out.outcome, detail="" if out.outcome == "scored" else out.message, score=out.score,
                       data=None, outcome=asdict(out))
        st.rerun(scope="fragment")

    done = [q for q in queue if q.get("outcome")]
    if done:
        n_ok = sum(q["state"] == "scored" for q in done)
        st.caption(f"{n_ok} of {len(done)} scored. Add more any time.")
    if st.button("Done — view ranked candidates", type="primary", key="dlg_done"):
        st.rerun()   # full rerun closes the pop-up and refreshes the list


# ====================================================================== page
st.title("Resume review")
st.markdown(agent_banner("scout", engine_note), unsafe_allow_html=True)
state.show_flash()
if _ap := st.session_state.pop("_approve", None):
    approve_dialog(*_ap)

# summary of the last pop-up session (shown once)
_q = st.session_state.pop("queue", None)
if _q:
    _done = [q for q in _q if q.get("outcome")]
    if _done:
        parts = [f"{sum(q['state'] == k for q in _done)} {txt}" for k, txt in OUTCOME_TEXT.items() if any(q["state"] == k for q in _done)]
        (st.success if all(q["state"] == "scored" for q in _done) else st.warning)("Last upload: " + " · ".join(parts))
        bad = [q for q in _done if q["state"] != "scored"]
        if bad:
            with st.expander("Details"):
                for q in bad:
                    st.markdown(f"- **{esc(q['name'])}**: {esc(q['detail'])}", unsafe_allow_html=True)

with session_scope() as s:
    jobs = [(r.requisition_id, r.title, dict((r.rubric or {}).get("weights", {}))) for r in list_requisitions(s)]
if not jobs:
    st.info("Create and finalise a job first.")
    st.page_link("pages/1_Requisitions.py", label="Go to Job descriptions", icon="📝")
    st.stop()

ids = [j[0] for j in jobs]
default = ids.index(st.session_state["active_req"]) if st.session_state.get("active_req") in ids else 0
c_job, c_add = st.columns([3, 1])
with c_job:
    req_id = st.selectbox("Job", ids, index=default, format_func=lambda i: next(j[1] for j in jobs if j[0] == i))
with c_add:
    st.markdown("<div style='height:1.65rem'></div>", unsafe_allow_html=True)
    if st.button("＋  Add resumes", type="primary", key="open_dialog"):
        st.session_state["queue"] = []
        st.session_state["dlg_n"] = 0
        upload_dialog(req_id)
st.session_state["active_req"] = req_id
weights = next(j[2] for j in jobs if j[0] == req_id)


def run_action(fn, ok_message: str) -> None:
    """Run a review action in its own transaction and show errors in plain words."""
    try:
        with session_scope() as s:
            fn(s, state.db_user(s))
    except (ValueError, TransitionError) as exc:
        st.error(str(exc))
        return
    state.flash(ok_message)
    st.rerun()


@st.dialog("Candidate profile", width="large")
def profile_dialog(cid: str, req_id: str, weights: dict) -> None:
    """One candidate at a time. Three tabs keep it short: Scoring, Profile, Decision."""
    with session_scope() as s_:
        r = next((x for x in cs.list_candidates(s_, req_id) if x["candidate_id"] == cid), None)
    if r is None:
        st.info("This candidate is no longer on the list.")
        return
    status = r["status"]
    sub = " · ".join(x for x in [r["title"], f"{r['years']:g} yrs" if r["years"] is not None else None] if x)
    st.markdown(
        '<div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap">'
        f'<span style="font-family:Georgia,serif;font-size:1.6rem;font-weight:700;color:#7A1F3D">{esc(r["name"] or r["filename"] or "Unnamed candidate")}</span>'
        f'{score_pill(r["score"], "edited" if r["overridden"] else "match")}{status_badge(status)}</div>'
        + (f'<div style="color:#6B3D45;font-size:.9rem;margin:.2rem 0 .6rem">{esc(sub)}</div>' if sub else ""),
        unsafe_allow_html=True,
    )
    tab_score, tab_profile, tab_decide = st.tabs(["Scoring", "Profile", "Decision"])

    # ---- scoring: the job's own requirements first, then supporting evidence
    with tab_score:
        if r["ai_score"] is None:
            st.error(r["status_reason"] or "This resume could not be scored automatically.")
        else:
            last_tier = None
            for key, label in CRITERIA.items():
                if TIERS[key] != last_tier:
                    last_tier = TIERS[key]
                    st.markdown(tier_header(TIER_LABELS[last_tier]), unsafe_allow_html=True)
                ev = (r["evidence"] or {}).get(key, {})
                st.markdown(
                    criterion_row(label, (r["criterion_scores"] or {}).get(key, 0), weights.get(key), ev.get("status", "uncertain")),
                    unsafe_allow_html=True)
            if r["recommendation"]:
                st.markdown(note(r["recommendation"]), unsafe_allow_html=True)
            if r["overridden"]:
                st.caption(f"Score edited by HR. The AI score was {r['ai_score']:.0f}.")
            for w in r["warnings"]:
                st.warning(w)
            with st.expander("Evidence from the resume"):
                for key, label in CRITERIA.items():
                    ev = (r["evidence"] or {}).get(key, {})
                    if ev.get("reasoning") or ev.get("quotes"):
                        st.markdown(f"**{esc(label)}**", unsafe_allow_html=True)
                        if ev.get("reasoning"):
                            st.caption(ev["reasoning"])
                        for q in ev.get("quotes", []):
                            st.markdown(quote(q), unsafe_allow_html=True)
            if r["missing"]:
                with st.expander(f"Missing or unclear ({len(r['missing'])})"):
                    for item in r["missing"]:
                        st.markdown(f"- {esc(item)}", unsafe_allow_html=True)

    # ---- profile (editable until finalised)
    with tab_profile:
        if status in cs.EDITABLE_STATUSES:
            with st.form(f"edit_{cid}", border=False):
                c1, c2 = st.columns(2)
                vals = {
                    "name": c1.text_input("Name", r["name"] or ""),
                    "email": c2.text_input("Email", r["email"] or ""),
                    "phone": c1.text_input("Phone", r["phone"] or ""),
                    "address": c2.text_input("Address", r["address"] or ""),
                }
                saved = st.form_submit_button("Save corrections")
            if saved:
                run_action(lambda s_, u_: cs.update_profile(s_, candidate_id=cid, user=u_, changes=vals), "Profile updated.")
        else:
            for label, key in (("Name", "name"), ("Email", "email"), ("Phone", "phone"), ("Address", "address")):
                st.markdown(f"{label}: **{esc(r[key] or 'not found')}**", unsafe_allow_html=True)
        st.markdown("**Skills**")
        st.markdown(chips(r["skills"]), unsafe_allow_html=True)
        if r["education"]:
            st.markdown("**Education**")
            st.markdown(chips(r["education"]), unsafe_allow_html=True)
        if r["certifications"]:
            st.markdown("**Certifications**")
            st.markdown(chips(r["certifications"]), unsafe_allow_html=True)

    # ---- HR decision (the approval gate)
    with tab_decide:
        if status == S.SCORED_HR_REVIEW.value:
            sure = st.checkbox("I have reviewed this profile", key=f"ok_{cid}")
            if st.button("Approve for screening", type="primary", key=f"fin_{cid}", disabled=not sure, icon=":material/check:"):
                st.session_state["_approve"] = (cid, r["name"], req_id)   # opens once this pop-up is closed
                st.rerun()
            why2 = st.text_input("Reason (required to decline)", key=f"dr_{cid}")
            if st.button("Decline candidate", key=f"dec_{cid}"):
                run_action(lambda s_, u_: cs.decline_candidate(s_, candidate_id=cid, user=u_, reason=why2),
                           "Candidate closed with your reason recorded.")
            with st.expander("Adjust score"):
                new = st.number_input("New score", 0.0, 100.0, float(r["score"] or 0), 1.0, key=f"ov_{cid}")
                why = st.text_input("Reason for change", key=f"ovr_{cid}")
                if st.button("Apply score change", key=f"ovb_{cid}"):
                    run_action(lambda s_, u_: cs.override_score(s_, candidate_id=cid, user=u_, new_score=new, reason=why),
                               "Score updated and recorded.")
        elif status == S.NEEDS_MANUAL_REVIEW.value:
            if st.button("Retry scoring", key=f"retry_{cid}", type="primary"):
                try:
                    with session_scope() as s_:
                        out = cs.retry_scoring(s_, candidate_id=cid, user=state.db_user(s_), scout=scout)
                except (ValueError, TransitionError) as exc:
                    st.error(str(exc))
                else:
                    state.flash(out.message, "success" if out.outcome == "scored" else "warning")
                    st.rerun()
            why3 = st.text_input("Reason (required to close)", key=f"mr_{cid}")
            if st.button("Close this candidate", key=f"close_{cid}"):
                run_action(lambda s_, u_: cs.decline_candidate(s_, candidate_id=cid, user=u_, reason=why3),
                           "Candidate closed with your reason recorded.")
        elif status == S.APPROVED_FOR_SCREENING.value:
            st.success("Approved for screening.")
        elif status == S.CLOSED.value:
            st.info(f"Closed. Reason: {r['status_reason'] or 'not recorded'}")

        with st.expander("History"):
            with session_scope() as s_:
                evs = [(e.timestamp, e.actor, e.action, e.details) for e in list_events(s_, limit=50, entity_id=cid)]
            st.dataframe(
                [{"When (UTC)": f"{t:%Y-%m-%d %H:%M}",
                  "Who": "Scout-agent1" if a == "agent:scout-agent1" else ("HR user" if not a.startswith("agent:") else a),
                  "What": act.replace("_", " "), "Details": ", ".join(f"{k}: {v}" for k, v in d.items() if v not in (None, ""))}
                 for t, a, act, d in evs],
                hide_index=True,
            )
        with st.expander("Delete this resume"):
            st.caption("This permanently removes the resume, profile and scores. It cannot be undone.")
            sure_del = st.checkbox("Yes, delete it permanently", key=f"sd_{cid}")
            if st.button("Delete permanently", key=f"rd_{cid}", type="primary", disabled=not sure_del):
                run_action(lambda s_, u_: delete_candidate(s_, candidate_id=cid, user=u_), "Resume deleted.")


# ====================================================================== ranked candidates
with session_scope() as s:
    rows = cs.list_candidates(s, req_id)
    counts = cs.status_counts(s, req_id)

for col, (label, val) in zip(st.columns(4), [
    ("Resumes", len(rows)), ("Awaiting my review", counts.get(S.SCORED_HR_REVIEW.value, 0)),
    ("Finalised for screening", counts.get(S.APPROVED_FOR_SCREENING.value, 0)),
    ("Need manual review", counts.get(S.NEEDS_MANUAL_REVIEW.value, 0)),
]):
    col.markdown(stat_card(label, val), unsafe_allow_html=True)
st.markdown("&nbsp;", unsafe_allow_html=True)

if not rows:
    st.markdown(note("No resumes for this job yet. Press “＋ Add resumes” to open the upload box. Scout scores each resume as soon as you add it."),
                unsafe_allow_html=True)
    st.stop()

choice = st.radio("Show", list(FILTERS), horizontal=True, label_visibility="collapsed")
wanted = FILTERS[choice]
shown = [r for r in rows if wanted is None or r["status"] in wanted]
if not shown:
    st.info("No candidates match this filter.")

for rank, r in enumerate(shown, start=1):
    cid, status = r["candidate_id"], r["status"]
    with st.container(key=f"glass_{cid}"):
        c_rank, c_name, c_score, c_status, c_open = st.columns([0.6, 3.4, 1.3, 2.1, 1.7], vertical_alignment="center")
        c_rank.markdown(f'<div class="hl-rank">#{rank}</div>', unsafe_allow_html=True)
        sub = " · ".join(x for x in [r["title"], f"{r['years']:g} yrs" if r["years"] is not None else None, r["email"]] if x)
        c_name.markdown(f'<b>{esc(r["name"] or r["filename"] or "Unnamed candidate")}</b><br><small>{esc(sub)}</small>', unsafe_allow_html=True)
        c_score.markdown(score_pill(r["score"], "edited" if r["overridden"] else "match"), unsafe_allow_html=True)
        c_status.markdown(status_badge(status), unsafe_allow_html=True)
        if c_open.button("Open profile", key=f"open_{cid}", icon=":material/person_search:", use_container_width=True):
            profile_dialog(cid, req_id, weights)
