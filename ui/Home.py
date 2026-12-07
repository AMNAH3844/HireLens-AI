"""HireLens-AI entry page: sign-in, then an overview of the hiring pipeline."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import streamlit as st

from ui.home_view import HOME_CSS, agent_tile, welcome_hero
from ui.theme import setup_page, stat_card

setup_page("Home", "🔎", wide=True)

from app.services.candidate_service import status_counts
from app.services.requisition_service import list_requisitions
from db.session import session_scope
from ui import state

state.bootstrap()
user = state.current_user()

# ------------------------------------------------------------------ sign-in
if not user:
    from ui.login_view import render_login

    render_login()
    st.stop()

# ------------------------------------------------------------------ overview
state.sidebar(user)
st.markdown(f"<style>{HOME_CSS}</style>", unsafe_allow_html=True)
state.show_flash()
st.markdown(welcome_hero(user["name"]), unsafe_allow_html=True)

with session_scope() as s:
    n_jobs = len(list_requisitions(s))
    counts = status_counts(s)

total = sum(counts.values())
awaiting = counts.get("scored_hr_review", 0)
finalised = counts.get("approved_for_screening", 0)
manual = counts.get("needs_manual_review", 0)
cols = st.columns(5)
for col, (label, val) in zip(
    cols, [("Open jobs", n_jobs), ("Resumes processed", total), ("Awaiting your review", awaiting),
           ("Finalised for screening", finalised), ("Need manual review", manual)]
):
    col.markdown(stat_card(label, val), unsafe_allow_html=True)

st.markdown("&nbsp;", unsafe_allow_html=True)
st.subheader("How it works")
a, b, c = st.columns(3)
a.markdown(agent_tile("scout"), unsafe_allow_html=True)
b.markdown(agent_tile("echo"), unsafe_allow_html=True)
c.markdown(agent_tile("cal"), unsafe_allow_html=True)

st.markdown("&nbsp;", unsafe_allow_html=True)
btn, hint = st.columns([1.25, 2], vertical_alignment="center")
with btn:
    with st.container(key="cta"):
        st.page_link("pages/1_Requisitions.py", label="Start with a job description", icon=":material/arrow_forward:")
with hint:
    st.markdown('<div class="hl-hint"><b>Step 1.</b> Describe the role so Scout knows what to look for.</div>', unsafe_allow_html=True)
st.markdown("&nbsp;", unsafe_allow_html=True)
