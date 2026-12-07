"""Replies: emails that candidates and interviewers sent back to the HR mailbox. Read-only; nothing is marked as read."""
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st

from ui.theme import esc, setup_page

setup_page("Replies", "📬")

from app.core.config import get_settings
from app.services import outreach_service as osvc
from app.services import reply_service as rps
from app.services import screening_service as ss
from app.services.engine import get_echo
from db.models.candidate import Candidate
from db.session import session_scope
from integrations.email.base import EmailError
from integrations.email.factory import build_email, build_imap
from integrations.email.imap_reader import extract_phones
from ui import state
from workflow.transitions import TransitionError

user = state.require_login()
state.sidebar(user)
reader, reader_note = build_imap(get_settings())
mailer, _mailer_note = build_email(get_settings())

st.title("Replies")
state.show_flash()
if reader is None:
    st.warning(reader_note)
    st.stop()


@st.dialog("Reply", width="large")
def reply_dialog(to: str, name: str, subject: str, original: str) -> None:
    with session_scope() as s_:
        sender = osvc.sender_name(state.db_user(s_)) or "HR team"
    st.markdown(f'<span class="hl-meta hot">To</span><span class="hl-meta">{esc(name)} · {esc(to)}</span>', unsafe_allow_html=True)
    subj = st.text_input("Subject", value=subject if subject.lower().startswith("re:") else f"Re: {subject}", key=f"rs_{to}")
    first = (name or "").split(" ")[0] or "there"
    body = st.text_area("Message", value=f"Hi {first},\n\n\n\nBest regards,\n{sender}", height=220, key=f"rb_{to}")
    if mailer.simulated:
        st.caption("Practice mode: EMAIL_PROVIDER is not set to smtp in .env, so nothing is really sent.")
    with st.expander("Their message"):
        st.text(original or "(no text)")
    send, cancel = st.columns(2)
    if send.button("Send reply", type="primary", use_container_width=True, icon=":material/send:", key=f"rsend_{to}"):
        try:
            with session_scope() as s_:
                out = rps.send_reply(s_, user=state.db_user(s_), provider=mailer, to=to, subject=subj, body=body)
        except (ValueError, TransitionError) as exc:
            st.error(str(exc))
            return
        if out["status"] == "failed":
            st.error(out["message"])
            return
        state.flash(f"Reply sent to {name or to}." + (" (practice mode, nothing really left your computer)" if out["simulated"] else ""))
        st.rerun()
    if cancel.button("Cancel", use_container_width=True, key=f"rcancel_{to}"):
        st.rerun()


def load() -> None:
    with session_scope() as s:
        senders = rps.known_senders(s)
        sent_ids = rps.sent_message_ids(s)
    if not sent_ids:
        st.session_state["replies_error"] = None
        st.session_state["replies"] = ([], datetime.now())
        return
    try:
        replies = reader.fetch_from(list(senders), days=30)
    except EmailError as exc:
        st.session_state["replies_error"] = str(exc)
        st.session_state["replies"] = None
        return
    st.session_state["replies_error"] = None
    st.session_state["replies"] = (rps.match_replies(replies, senders, sent_ids), datetime.now())


if "replies" not in st.session_state:
    with st.spinner("Reading your mailbox..."):
        load()
top, btn = st.columns([5, 1], vertical_alignment="bottom")
who = top.radio("Show replies from", ["Candidates", "Interviewers", "Everyone"], horizontal=True, label_visibility="collapsed")
if btn.button("Refresh", type="primary"):
    with st.spinner("Reading your mailbox..."):
        load()
    st.rerun()

if st.session_state.get("replies_error"):
    st.error(st.session_state["replies_error"])
    st.stop()
rows, fetched = st.session_state["replies"] or ([], None)
kinds = {"Candidates": {"candidate"}, "Interviewers": {"interviewer"}, "Everyone": {"candidate", "interviewer"}}[who]
rows = [r for r in rows if r["kind"] in kinds]
if fetched:
    st.caption(f"{len(rows)} repl{'y' if len(rows) == 1 else 'ies'} from the last 30 days · checked {fetched:%H:%M}")
if not rows:
    st.info("No replies to your emails yet.")

for r in rows:
    rep = r["reply"]
    with st.container(key=f"glass_reply_{rep.uid}"):
        a, b = st.columns([4, 2], vertical_alignment="center")
        a.markdown(f"<b>{esc(r['name'])}</b> &nbsp;<small>{esc(r['kind'])} · {esc(r['job'])}</small>", unsafe_allow_html=True)
        b.markdown(f"<small>{rep.date:%d %b %Y, %H:%M}</small>" if rep.date else "", unsafe_allow_html=True)
        st.markdown(f'<span class="hl-meta hot">From</span><span class="hl-meta">{esc(rep.from_addr)}</span>', unsafe_allow_html=True)
        st.markdown(f"**{esc(rep.subject or '(no subject)')}**")
        st.text(rep.body or "(no text in this reply, it may only have an attachment)")
        if st.button("Reply", key=f"rp_{rep.uid}", icon=":material/reply:"):
            reply_dialog(rep.from_addr, r["name"], rep.subject or "", rep.body or "")
        if r["kind"] == "candidate":
            cid = r["candidate_id"]
            phones = extract_phones(rep.body)
            c1, c2 = st.columns([3, 1], vertical_alignment="bottom")
            number = c1.text_input("Phone number", value=r.get("phone") or (phones[0] if phones else ""), key=f"ph_{rep.uid}",
                                   help="Saving a number lets Echo call this candidate.")
            if c2.button("Save number", key=f"sv_{rep.uid}"):
                try:
                    with session_scope() as s_:
                        u_ = state.db_user(s_)
                        changed = osvc.set_contact(s_, candidate_id=cid, user=u_, phone=number)
                        if changed:
                            cand = s_.get(Candidate, cid)
                            ss.queue_waiting(s_, requisition_id=cand.requisition_id, user=u_, echo=get_echo()[0])
                except (ValueError, TransitionError) as exc:
                    st.error(str(exc))
                else:
                    state.flash("Number saved." if changed else "That number was already saved.")
                    st.rerun()
