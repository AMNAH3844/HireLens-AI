"""Read-only audit trail: who did what, and when (FR-14)."""
import csv
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st

from ui.theme import esc, note, setup_page

setup_page("Audit log", "🧾")

from app.services.audit_service import list_events
from db.session import session_scope
from ui import state

user = state.require_login()
state.sidebar(user)

AGENT_NAMES = {"agent:scout-agent1": "Scout", "agent:echo-agent2": "Echo", "agent:cal-agent3": "Cal"}


def who(actor: str, actor_type: str) -> str:
    if actor in AGENT_NAMES:
        return AGENT_NAMES[actor]
    if actor.startswith("agent:"):
        return actor.split(":", 1)[1]
    return "HR user" if actor_type == "human" else actor


def tone(action: str) -> str:
    a = action.lower()
    if any(k in a for k in ("interview", "schedul", "invit", "cancel", "reschedul")):
        return "#7A1F3D"
    if any(k in a for k in ("screening", "call", "transcript")):
        return "#9A6068"
    if any(k in a for k in ("email", "sent", "reply", "availability")):
        return "#DFBE8B"
    return "#3A7564"


def short(v) -> str:
    text = ", ".join(map(str, v)) if isinstance(v, (list, tuple)) else str(v)
    return text if len(text) <= 28 else text[:26] + "…"


st.title("Audit log")
st.markdown(note("Every approval, score change, upload and status change is recorded here and cannot be edited. "
                 "Candidate names and contact details are never written to this log."), unsafe_allow_html=True)

with session_scope() as s:
    events = [(e.timestamp, e.actor, e.actor_type, e.action, e.entity_type, e.entity_id, e.details) for e in list_events(s, limit=500)]
if not events:
    st.info("Nothing recorded yet.")
    st.stop()

f1, f2 = st.columns([3, 1])
chosen = f1.multiselect("Filter by action", sorted({e[3] for e in events}), format_func=lambda a: a.replace("_", " "),
                        placeholder="All actions")
limit = f2.selectbox("Show", [50, 100, 250, 500], index=0)
shown = [e for e in events if not chosen or e[3] in chosen]

st.markdown(f'<div class="hl-count"><b>{min(limit, len(shown))}</b> of {len(shown)} events</div>', unsafe_allow_html=True)

parts, day = [], None
for t, actor, atype, action, etype, eid, details in shown[:limit]:
    if f"{t:%Y-%m-%d}" != day:
        day = f"{t:%Y-%m-%d}"
        parts.append(f'<div class="hl-day">{t:%A, %d %B %Y}</div>')
    chips = "".join(
        f'<span class="hl-dchip"><i>{esc(k.replace("_", " "))}</i> {esc(short(v))}</span>'
        for k, v in (details or {}).items() if v not in (None, "", [])
    )
    ent = f'{esc(etype)} · {esc((eid or "")[-8:])}' if eid else esc(etype)
    parts.append(
        f'<div class="hl-ev" style="--tone:{tone(action)}"><div class="tm">{t:%H:%M:%S}</div>'
        f'<div class="bd"><div class="top"><b>{esc(action.replace("_", " ").capitalize())}</b>'
        f'<span class="by">{esc(who(actor, atype))}</span><span class="en">{ent}</span></div>'
        f'<div class="ch">{chips}</div></div></div>'
    )
st.markdown("".join(parts), unsafe_allow_html=True)

buf = io.StringIO()
w = csv.writer(buf)
w.writerow(["When (UTC)", "Actor", "Type", "Action", "Entity", "Entity ID", "Details"])
for t, a, at, act, et, eid, d in shown:
    w.writerow([f"{t:%Y-%m-%d %H:%M:%S}", a, at, act, et, eid, "; ".join(f"{k}: {v}" for k, v in (d or {}).items() if v not in (None, "", []))])
st.download_button("Download as CSV", buf.getvalue(), file_name="hirelens_audit_log.csv", mime="text/csv", icon=":material/download:")
