"""The page a candidate reaches from the emailed link. No login: the secret token in the link is the only way in, and it
only ever opens that one screening call. Echo speaks and listens in the browser; HR sees the transcript on Screening."""
import base64
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st

from ui.theme import esc, setup_page

setup_page("Interview call", icon="📞", wide=False)

from app.core.config import get_settings
from app.services import call_link_service as cls
from app.services.engine import get_echo
from db.session import session_scope
from integrations.voice.base import VoiceError
from integrations.voice.factory import build_voice
from ui import state
from ui.components.echo_voice import ACCENTS, echo_voice

st.markdown("""<style>
[data-testid="stSidebar"],[data-testid="stSidebarCollapsedControl"],[data-testid="collapsedControl"],
[data-testid="stToolbar"],header,footer{display:none!important}
.block-container{max-width:760px;padding-top:2.2rem}
.hl-call{background:linear-gradient(145deg,rgba(255,255,255,.85),rgba(250,245,236,.9));border:1px solid rgba(143,92,100,.25);
  border-radius:22px;padding:26px 30px;box-shadow:0 14px 40px rgba(7,45,51,.12);margin-bottom:16px}
.hl-call h2{margin:.1rem 0 .4rem;color:#5A1230;font-family:Georgia,serif}
.hl-call p,.hl-call li{color:#33091B}
</style>""", unsafe_allow_html=True)

state.bootstrap()
echo, _ = get_echo()
voice, _ = build_voice(get_settings())
token = st.query_params.get("t")
if isinstance(token, list):
    token = token[0] if token else None

with session_scope() as s:
    view = cls.candidate_view(s, token)
sid, status = view.get("screening_id", ""), view["state"]


def card(html: str) -> None:
    st.markdown(f'<div class="hl-call">{html}</div>', unsafe_allow_html=True)


@st.cache_data(show_spinner=False, max_entries=200)
def speak(text: str, voice_id: str) -> bytes:
    return voice.synthesize(text)


def audio_for(text: str) -> str | None:
    if voice is None:
        return None
    try:
        return base64.b64encode(speak(text, getattr(voice, "voice_id", ""))).decode()
    except VoiceError:
        return None


def act(fn) -> None:
    with session_scope() as s_:
        fn(s_)
    st.rerun()


if status == "invalid":
    card("<h2>This link does not work</h2><p>It may have been copied incompletely. Please open the link from your email again, "
         "or reply to that email and our team will help.</p>")
    st.stop()
if status == "expired":
    card("<h2>This link has expired</h2><p>Please reply to the email you received and our team will send you a new one.</p>")
    st.stop()

first = esc(view["first_name"]) or "there"
job = esc(view["job_title"])

if status == "finished":
    if state.current_user():
        # a recruiter testing the link in their own signed-in window goes straight back to the Calling agent page
        st.switch_page("pages/3_Screening_Review.py")
    card(f"<h2>Thank you, {first}</h2><p>Your answers are saved and our team will read them. "
         "We will email you about the next step. You can close this page now.</p>")
    st.page_link("Home.py", label="Recruiter? Sign in to HireLens", icon=":material/arrow_back:")
    if st.session_state.get("goodbye") == sid and view["transcript"]:
        agent_lines = [t["text"] for t in view["transcript"] if t["role"] == "agent"]
        echo_voice(key=f"voice_{sid}", session=sid, echo_text=agent_lines[-1], turn=len(view["transcript"]), active=False,
                   lang="en-US", audio_b64=audio_for(agent_lines[-1]))
    st.stop()

if status == "ready":
    card(f"<h2>Hello {first}, your screening call</h2>"
         f"<p>This is a short call (about 10 minutes) for the <b>{job}</b> role.</p>"
         "<p>You will talk with <b>Echo, an AI assistant</b> working for the recruiting team. It asks a few questions about your "
         "experience and when you are free. It does not decide anything: a person from the team reads your answers.</p>"
         "<ul><li>Use Chrome or Edge, in a quiet place.</li><li>Allow the microphone when your browser asks.</li>"
         "<li>You can type your answers instead if you prefer.</li></ul>"
         "<p>By starting, you agree that your answers are saved as text for the hiring team.</p>")
    if st.button("Start my call", type="primary", use_container_width=True):
        act(lambda s_: cls.begin(s_, token, echo))
    st.stop()

# ---------------------------------------------------------------- live call
transcript = view["transcript"]
agent_lines = [t["text"] for t in transcript if t["role"] == "agent"]
card(f"<h2>Call with Echo</h2><p>{job}. Press <b>Start voice call</b> below, allow the microphone, and just talk.</p>")
how = st.radio("I will answer by", ["Speaking", "Typing"], horizontal=True, key=f"how_{sid}")
if how == "Speaking" and agent_lines:
    accent = st.selectbox("Your English accent", list(ACCENTS), index=2, key=f"acc_{sid}",
                          help="Helps your browser understand you.")
    heard = echo_voice(key=f"voice_{sid}", session=sid, echo_text=agent_lines[-1], turn=len(transcript), active=True,
                       lang=ACCENTS[accent], audio_b64=audio_for(agent_lines[-1]))
    seen_key = f"voice_seen_{sid}"
    if heard and heard.get("id") and heard["id"] != st.session_state.get(seen_key) and (heard.get("text") or "").strip():
        st.session_state[seen_key] = heard["id"]
        st.session_state["goodbye"] = sid
        act(lambda s_: cls.say(s_, token, heard["text"], echo))

for t in transcript:
    with st.chat_message("assistant" if t["role"] == "agent" else "user"):
        st.markdown(("**Echo:** " if t["role"] == "agent" else "**You:** ") + esc(t["text"]), unsafe_allow_html=True)

with st.form(f"say_{sid}", clear_on_submit=True):
    text = st.text_input("Type your answer", placeholder="Type here and press Enter" if how == "Typing" else "Or type here if the microphone is a problem")
    c1, c2 = st.columns([1, 1])
    send = c1.form_submit_button("Send", type="primary")
    stop = c2.form_submit_button("End the call")
if send and text.strip():
    st.session_state["goodbye"] = sid
    act(lambda s_: cls.say(s_, token, text, echo))
if stop:
    act(lambda s_: cls.leave(s_, token, echo))
