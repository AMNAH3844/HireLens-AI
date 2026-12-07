"""Jobs: write a rough JD, let Scout polish it, edit, then finalise."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st

from ui.theme import agent_banner, chips, esc, setup_page

setup_page("Job descriptions", "📝")

from agents.scoring.rubric import CRITERIA, load_default_rubric
from app.services.engine import get_scout
from app.services.jd_generator import generate_jd
from agents.scoring.requirements import normalise_requirements
from app.services import candidate_service as cs
from app.services.deletion_service import delete_requisition
from app.services.requisition_service import (
    candidate_count, create_requisition, list_requisitions, parse_skill_text, update_requisition,
)
from workflow.transitions import TransitionError
from db.session import session_scope
from ui import state

ARRANGEMENTS = ["", "Remote", "Hybrid", "On-site"]
DRAFT_KEYS = ["jd_has_draft", "jd_title", "jd_text", "jd_req", "jd_pref", "jd_minexp", "jd_arr", "jd_loc", "jd_engine", "jd_warn"]

user = state.require_login()
state.sidebar(user)


def _init_weights() -> None:
    rubric = load_default_rubric()
    for k in CRITERIA:
        st.session_state.setdefault(f"w_{k}", float(rubric["weights"].get(k, 0)))
    st.session_state.setdefault("jd_just", rubric["justification"])


def _polish() -> None:
    rough = (st.session_state.get("jd_rough") or "").strip()
    if len(rough) < 20:
        st.session_state["_jd_err"] = "Write a few sentences about the role first (at least 20 characters)."
        return
    scout, _ = get_scout()
    draft, engine, warns = generate_jd(rough, (st.session_state.get("jd_hint") or "").strip() or None, scout.llm)
    _init_weights()
    st.session_state.update(
        jd_has_draft=True, jd_title=draft.title, jd_text=draft.job_description,
        jd_req=", ".join(draft.required_skills), jd_pref=", ".join(draft.preferred_skills),
        jd_minexp=float(draft.min_experience_years or 0.0),
        jd_arr=draft.work_arrangement if draft.work_arrangement in ARRANGEMENTS else "",
        jd_loc=draft.location or "", jd_engine=engine, jd_warn=warns,
    )


def _discard() -> None:
    for k in DRAFT_KEYS:
        st.session_state.pop(k, None)


def _finalise() -> None:
    ss = st.session_state
    try:
        with session_scope() as s:
            req = create_requisition(
                s, user=state.db_user(s), title=ss["jd_title"], job_description=ss["jd_text"],
                required_skills=parse_skill_text(ss["jd_req"]), preferred_skills=parse_skill_text(ss["jd_pref"]),
                min_experience_years=ss["jd_minexp"], work_arrangement=ss["jd_arr"], location=ss["jd_loc"],
                weights={k: ss[f"w_{k}"] for k in CRITERIA}, rubric_justification=ss["jd_just"],
                jd_engine=ss.get("jd_engine", "manual"),
            )
            ss["active_req"] = req.requisition_id
            title = req.title
    except ValueError as exc:
        ss["_jd_err"] = str(exc)
        return
    _discard()
    ss["jd_rough"] = ""
    ss["_job_created"] = title


@st.dialog("Edit job", width="large")
def edit_dialog(j: dict) -> None:
    st.caption("Changes apply to resumes you upload from now on. Tick the box below to score the existing ones again.")
    title = st.text_input("Job title", j["title"])
    jd = st.text_area("Job description (Markdown)", j["jd"], height=260)
    req_txt = st.text_input("Required skills (comma-separated)", ", ".join(j["req"]))
    pref_txt = st.text_input("Preferred skills (comma-separated)", ", ".join(j["pref"]))
    c1, c2, c3 = st.columns(3)
    minexp = c1.number_input("Minimum years of experience (0 = not specified)", 0.0, 40.0, float(j["minexp"] or 0.0), 0.5)
    arr = c2.selectbox("Work arrangement", ARRANGEMENTS, index=ARRANGEMENTS.index(j["arr"]) if j["arr"] in ARRANGEMENTS else 0)
    loc = c3.text_input("Location", j["loc"] or "")

    cleaned = normalise_requirements(parse_skill_text(req_txt), jd)
    st.markdown("**Skills Scout will look for**")
    st.markdown(chips(cleaned.skills, ok=True), unsafe_allow_html=True)
    for n in cleaned.notes:
        st.caption("ℹ️ " + n)
    if cleaned.entry_level and not minexp:
        st.success("Open to freshers: experience will not be counted in the score.")

    rescore = st.checkbox(f"Re-score the {j['n']} existing resume(s) against these changes", value=bool(j["n"]), disabled=not j["n"],
                          help="Finalised, declined and scheduled candidates are never changed.")
    if st.button("Save changes", type="primary"):
        try:
            with session_scope() as s_:
                u = state.db_user(s_)
                changed = update_requisition(
                    s_, user=u, requisition_id=j["id"], title=title, job_description=jd,
                    required_skills=parse_skill_text(req_txt), preferred_skills=parse_skill_text(pref_txt),
                    min_experience_years=minexp, work_arrangement=arr, location=loc)
                msg = "Job updated." if changed else "No changes to save."
                if rescore and j["n"]:
                    out = cs.rescore_requisition(s_, requisition_id=j["id"], user=u, scout=scout)
                    msg += f" Re-scored {out['rescored']} resume(s)" + (f", {out['failed']} could not be re-scored." if out["failed"] else ".")
        except (ValueError, TransitionError) as exc:
            st.error(str(exc))
            return
        state.flash(msg)
        st.rerun()


@st.dialog("Delete job")
def delete_dialog(j: dict) -> None:
    st.markdown(f"Delete **{j['title']}**?")
    st.warning(
        "This permanently removes the job"
        + (f", its {j['n']} resume(s), their profiles, scores and stored files" if j["n"] else "")
        + " from the database. It cannot be undone. The audit log keeps only a note that it was deleted.")
    sure = st.checkbox("Yes, delete it permanently", key=f"sure_del_{j['id']}")
    if st.button("Delete permanently", type="primary", disabled=not sure):
        try:
            with session_scope() as s_:
                n = delete_requisition(s_, requisition_id=j["id"], user=state.db_user(s_))
        except (ValueError, TransitionError) as exc:
            st.error(str(exc))
            return
        if st.session_state.get("active_req") == j["id"]:
            st.session_state.pop("active_req", None)
        state.flash(f"Job deleted ({n} resume(s) removed).")
        st.rerun()


@st.dialog("Job created", width="small")
def created_dialog(title: str) -> None:
    check = ('<svg width="42" height="42" viewBox="0 0 24 24" fill="none" stroke="#FAF5EC" stroke-width="3" '
             'stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>')
    st.markdown(
        f'<div class="hl-pop"><div class="ring">{check}</div><h3>Job description created</h3>'
        f'<p><b>{esc(title)}</b> is saved. Upload resumes for it and Scout will score them.</p></div>',
        unsafe_allow_html=True,
    )
    go, stay = st.columns(2)
    if go.button("Upload resumes", type="primary", use_container_width=True):
        state.go("pages/2_Resume_Review.py")
    if stay.button("Stay here", use_container_width=True):
        st.rerun()


scout, engine_note = get_scout()
st.title("Job descriptions")
st.markdown(agent_banner("scout", engine_note, "Helps write the JD, then scores resumes against it"), unsafe_allow_html=True)
state.show_flash()
if err := st.session_state.pop("_jd_err", None):
    st.error(err)
if created := st.session_state.pop("_job_created", None):
    created_dialog(created)

with session_scope() as s:
    jobs = [
        {
            "id": r.requisition_id, "title": r.title, "created": r.created_at, "req": r.required_skills or [],
            "pref": r.preferred_skills or [], "minexp": r.min_experience_years, "arr": r.work_arrangement,
            "loc": r.location, "jd": r.job_description, "weights": (r.rubric or {}).get("weights", {}),
            "n": candidate_count(s, r.requisition_id),
        }
        for r in list_requisitions(s)
    ]

tab_new, tab_jobs = st.tabs(["Create a job", f"My jobs · {len(jobs)}"])

# ------------------------------------------------------------------ create
with tab_new:
    with st.container(key="glass_create"):
        st.subheader("1 · Describe the role in your own words")
        st.text_area(
            "Rough notes", key="jd_rough", height=150,
            placeholder="e.g. Looking for a backend Python developer. Build REST APIs with FastAPI, work with PostgreSQL and "
                        "Docker. 3+ years experience. Nice to have: AWS. Hybrid, Lahore.",
        )
        st.text_input("Job title (optional)", key="jd_hint", placeholder="Backend Python Developer")
        st.button("Polish with Scout", type="primary", on_click=_polish)

    if st.session_state.get("jd_has_draft"):
        _init_weights()
        st.divider()
        st.subheader("2 · Review, edit and finalise")
        st.caption(f"Drafted by: {st.session_state.get('jd_engine')}. Nothing is saved until you press Finalise.")
        if st.session_state.get("jd_engine") == "offline-template":
            st.info("No AI model is connected, so this is a template-based polish. Edit it freely, or connect Azure OpenAI in .env for a full rewrite.")
        for w in st.session_state.get("jd_warn", []):
            st.warning(w)

        left, right = st.columns([3, 2])
        with left:
            st.text_input("Job title", key="jd_title")
            st.text_area("Job description (Markdown)", key="jd_text", height=380)
        with right:
            st.text_input("Required skills (comma-separated)", key="jd_req",
                          help="Scout checks every resume for evidence of each of these.")
            st.text_input("Preferred skills (comma-separated)", key="jd_pref")
            st.number_input("Minimum years of experience (0 = not specified)", min_value=0.0, max_value=40.0, step=0.5, key="jd_minexp")
            st.selectbox("Work arrangement", ARRANGEMENTS, key="jd_arr")
            st.text_input("Location", key="jd_loc")
            st.markdown("**Skills Scout will look for**")
            st.markdown(chips(parse_skill_text(st.session_state["jd_req"]), ok=True), unsafe_allow_html=True)

        with st.expander("Scoring rubric (weights must add up to 100)"):
            cols = st.columns(len(CRITERIA))
            for col, (k, label) in zip(cols, CRITERIA.items()):
                col.number_input(label, min_value=0.0, max_value=100.0, step=5.0, key=f"w_{k}")
            total = sum(st.session_state[f"w_{k}"] for k in CRITERIA)
            (st.success if abs(total - 100) < 0.01 else st.error)(f"Total: {total:g} / 100")
            st.text_area("Why these weights?", key="jd_just", height=90)
            st.caption("Criteria Scout cannot assess from a resume are left out of the total and flagged, not counted as zero.")

        b1, b2, b3, _ = st.columns([1.4, 1.2, 1, 3])
        b1.button("Finalise job", type="primary", on_click=_finalise, disabled=abs(total - 100) > 0.01)
        b2.button("Polish again", on_click=_polish, help="Regenerates the draft from your rough notes (overwrites edits).")
        b3.button("Discard", on_click=_discard)

# ------------------------------------------------------------------ list
with tab_jobs:
    if not jobs:
        st.info("No jobs yet. Create one in the first tab.")
    for j in jobs:
        with st.container(key=f"glass_job_{j['id']}"):
            st.markdown(f"### {j['title']}")
            pills = [j["arr"], j["loc"], f"{j['minexp']:g}+ years" if j["minexp"] else None, f"created {j['created']:%d %b %Y}"]
            st.markdown(
                f'<span class="hl-meta hot">{j["n"]} resume{"" if j["n"] == 1 else "s"}</span>'
                + "".join(f'<span class="hl-meta">{esc(x)}</span>' for x in pills if x),
                unsafe_allow_html=True,
            )
            st.markdown(chips(j["req"], ok=True) + (chips(j["pref"]) if j["pref"] else ""), unsafe_allow_html=True)
            with st.expander("Job description"):
                st.markdown(j["jd"])
            b_go, b_edit, b_del, _sp = st.columns([2.3, 1.1, 1.2, 3])
            if b_go.button("Upload & review resumes", key=f"go_{j['id']}", type="primary", icon=":material/upload_file:", use_container_width=True):
                st.session_state["active_req"] = j["id"]
                st.switch_page("pages/2_Resume_Review.py")
            if b_edit.button("Edit", key=f"edit_{j['id']}", icon=":material/edit:", use_container_width=True):
                edit_dialog(j)
            if b_del.button("Delete", key=f"del_{j['id']}", icon=":material/delete:", use_container_width=True):
                delete_dialog(j)
