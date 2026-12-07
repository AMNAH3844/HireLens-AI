"""Echo-agent2: draft questions -> HR approves -> simulated screening call -> HR reviews and decides."""
import base64
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st

from ui.theme import agent_banner, esc, note, setup_page, stat_card

setup_page("Screening", "📞")

from app.core.config import get_settings
from app.services import candidate_service as cs
from app.services import outreach_service as osvc
from app.services import call_link_service as cls
from app.services import screening_service as ss
from app.services.engine import get_echo
from app.services.requisition_service import list_requisitions
from db.session import session_scope
from ui import state
from ui.interview_dialog import schedule_dialog
from ui.components.echo_voice import ACCENTS, echo_voice
from integrations.email.factory import build_email
from integrations.voice.base import VoiceError
from integrations.voice.factory import build_voice
from workflow.states import CandidateStatus as S
from workflow.transitions import TransitionError

user = state.require_login()
state.sidebar(user)
echo, echo_note = get_echo()
voice, voice_note = build_voice(get_settings())
mailer, mailer_note = build_email(get_settings())
settings = get_settings()
LINK = cls.link_mode()


@st.cache_data(show_spinner=False, max_entries=300)
def speak(text: str, voice_id: str) -> bytes:
    """Echo's voice for one line. Cached, so a repeated question is not paid for twice. Audio is never saved to the database."""
    return voice.synthesize(text)


def echo_audio_b64(text: str) -> str | None:
    """ElevenLabs audio for Echo's line, or None (then the browser's own voice is used)."""
    if voice is None:
        return None
    try:
        return base64.b64encode(speak(text, getattr(voice, "voice_id", ""))).decode()
    except VoiceError as exc:
        st.session_state["voice_problem"] = str(exc)
        return None


st.title("Screening calls")
st.markdown(agent_banner("echo", echo_note, "Asks the approved questions, keeps to the point, then HR decides"), unsafe_allow_html=True)
state.show_flash()


def run_action(fn, ok_message: str | None = None, keep_voice: bool = False) -> None:
    if not keep_voice:
        st.session_state.pop("goodbye", None)
    try:
        with session_scope() as s:
            fn(s, state.db_user(s))
    except (ValueError, TransitionError) as exc:
        st.error(str(exc))
        return
    if ok_message:
        state.flash(ok_message)
    st.rerun()


with session_scope() as s:
    jobs = [(r.requisition_id, r.title) for r in list_requisitions(s)]
if not jobs:
    st.info("Create a job and finalise some profiles first.")
    st.stop()
ids = [j[0] for j in jobs]
default = ids.index(st.session_state["active_req"]) if st.session_state.get("active_req") in ids else 0
req_id = st.selectbox("Job", ids, index=default, format_func=lambda i: next(j[1] for j in jobs if j[0] == i))
st.session_state["active_req"] = req_id

with session_scope() as s:  # approved profiles join the queue by themselves (except ones whose questions HR is still editing)
    ss.queue_waiting(s, requisition_id=req_id, user=state.db_user(s), echo=echo, mailer=mailer,
                     hold=set(st.session_state.get("qs_pending", [])))
with session_scope() as s:
    rows = ss.screening_rows(s, req_id)

n = lambda *sts: sum(1 for r in rows if r["status"] in sts)  # noqa: E731
for col, (label, val) in zip(st.columns(4), [
    ("Waiting in queue", n(S.APPROVED_FOR_SCREENING.value)), ("Call in progress", n(S.SCREENING_PENDING.value)),
    ("Awaiting my review", n(S.SCREENING_COMPLETED_HR_REVIEW.value)), ("Needs follow-up", n(S.NEEDS_MANUAL_REVIEW.value)),
]):
    col.markdown(stat_card(label, val), unsafe_allow_html=True)
st.markdown("&nbsp;", unsafe_allow_html=True)

if LINK:
    st.markdown(note("When you approve a profile, the candidate is emailed a private link. The call starts in their browser "
                     "when they open it, and the transcript appears here. You can also copy the link and send it yourself."),
                unsafe_allow_html=True)
else:
    st.markdown(note("This is a practice call: you type the candidate's side, so you can test the whole flow at no cost. "
                     "Turn on Voice mode during a call to hear Echo and answer with your microphone (needs an ElevenLabs key in .env). "
                     "To email candidates a call link instead, set CALL_LINK_BASE_URL in .env."), unsafe_allow_html=True)

if not rows:
    st.info("No finalised profiles yet. Finalise a profile on the Resume Review page and it will appear here.")
    st.stop()


# ====================================================================== pieces
def transcript_view(transcript: list[dict], *, show_notes: bool = True) -> None:
    for t in transcript:
        who = "assistant" if t["role"] == "agent" else "user"
        with st.chat_message(who):
            st.markdown(("**Echo:** " if who == "assistant" else "**Candidate:** ") + esc(t["text"]), unsafe_allow_html=True)
            if show_notes and t.get("note"):
                st.caption(f"For HR: {t['note']}")


def voice_panel(scr: dict, *, active: bool) -> None:
    """Echo speaks, the candidate answers by voice (browser microphone). Also used once more after the call ends
    so Echo can say goodbye."""
    sid = scr["id"]
    agent_lines = [t["text"] for t in scr["transcript"] if t["role"] == "agent"]
    if not agent_lines:
        return
    c1, c2 = st.columns([2, 3])
    accent = c1.selectbox("Candidate's English accent", list(ACCENTS), index=2, key=f"acc_{sid}",
                          help="Helps the browser understand the candidate's speech.")
    audio = echo_audio_b64(agent_lines[-1])
    problem = st.session_state.get("voice_problem")
    c2.caption(("Echo's voice: ElevenLabs" if audio else "Echo's voice: your browser's built-in voice")
               + (f". {problem} Using the browser voice instead." if problem and not audio else ""))
    if voice is None:
        c2.caption(voice_note)
    heard = echo_voice(key=f"voice_{sid}", session=sid, echo_text=agent_lines[-1], turn=len(scr["transcript"]),
                       active=active, lang=ACCENTS[accent], audio_b64=audio)
    seen_key = f"voice_seen_{sid}"
    if active and heard and heard.get("id") and heard["id"] != st.session_state.get(seen_key) and (heard.get("text") or "").strip():
        st.session_state[seen_key] = heard["id"]
        st.session_state["goodbye"] = sid
        run_action(lambda s, u: ss.candidate_says(s, screening_id=sid, user=u, text=heard["text"], echo=echo), keep_voice=True)


def recorded_answer(scr: dict) -> None:
    """Works in any browser: record the answer, ElevenLabs turns it into text (needs the ElevenLabs key)."""
    if voice is None or not hasattr(st, "audio_input"):
        return
    with st.expander("🎤 Browser cannot listen? Record the answer instead"):
        clip = st.audio_input("Record the candidate's answer", key=f"rec_{scr['id']}_{len(scr['transcript'])}")
        if clip is not None and st.button("Send this recording", key=f"recsend_{scr['id']}"):
            try:
                text = voice.transcribe(clip.getvalue(), "answer.wav", "audio/wav")
            except VoiceError as exc:
                st.error(str(exc))
                return
            if not text:
                st.warning("I could not hear any words in that recording. Please try again.")
                return
            run_action(lambda s, u: ss.candidate_says(s, screening_id=scr["id"], user=u, text=text, echo=echo), keep_voice=True)


@st.fragment(run_every=3)
def phone_panel(scr_id: str, name: str) -> None:
    """A real call is running: show what is being said, refresh every few seconds, let HR hang up."""
    with session_scope() as s_:
        row = next((x for x in ss.screening_rows(s_, req_id) if x["screening"] and x["screening"]["id"] == scr_id), None)
    scr = row["screening"] if row else None
    if scr is None or scr["call_status"] != "in_progress":
        st.rerun()  # the call ended: redraw the whole page so the card shows the result
        return
    st.markdown(f"**{esc(name)} is on the call.** What is said appears here as it happens.", unsafe_allow_html=True)
    transcript_view(scr["transcript"])
    if st.button("Hang up", key=f"hang_{scr_id}"):
        run_action(lambda s, u: ss.end_call(s, screening_id=scr_id, user=u, echo=echo), "Call ended.")


def live_call(r: dict, scr: dict) -> None:
    if not scr["simulated"]:
        phone_panel(scr["id"], r["name"] or "the candidate")
        return
    st.markdown("**Call in progress.** You are playing the candidate.")
    how = st.radio("The candidate answers by", ["🎙 Speaking", "⌨️ Typing"], horizontal=True, key=f"how_{scr['id']}")
    if how.startswith("🎙"):
        voice_panel(scr, active=True)
        st.caption("Press Start, allow the microphone, and just talk. Echo speaks, then listens for your answer. "
                   "Use Chrome or Edge. You can still type below if the microphone is a problem.")
        recorded_answer(scr)
    transcript_view(scr["transcript"])
    with st.form(f"say_{scr['id']}", clear_on_submit=True):
        text = st.text_input("Candidate says (typed)", placeholder="Type the candidate's reply and press Enter")
        c1, c2, c3 = st.columns([1, 1, 1.6])
        send = c1.form_submit_button("Send", type="primary")
        hang = c2.form_submit_button("End call now")
        nopick = c3.form_submit_button("Candidate did not pick up", help="Practice the 'nobody answers' case.")
    if send and text.strip():
        run_action(lambda s, u: ss.candidate_says(s, screening_id=scr["id"], user=u, text=text, echo=echo), keep_voice=True)
    elif send:
        st.warning("Type something first.")
    if hang:
        run_action(lambda s, u: ss.end_call(s, screening_id=scr["id"], user=u, echo=echo), "Call ended.")
    if nopick:
        run_action(lambda s, u: ss.mark_no_answer(s, screening_id=scr["id"], user=u, echo=echo, mailer=mailer),
                   "The phone was not picked up. An email asking for their availability was sent automatically (if they have an address).")


def review_panel(r: dict, scr: dict, cid: str) -> None:
    for f in scr["flags"]:
        st.warning(f)
    if scr["next_step"]:
        st.markdown(f"**Suggested next step (HR decides):** {esc(scr['next_step'])}", unsafe_allow_html=True)
    left, right = st.columns(2)
    with left:
        st.markdown("**What the candidate said**")
        st.write(scr["summary"] or "-")
        if scr["availability"]:
            st.markdown(f"Interview availability: **{esc(scr['availability'].get('raw', ''))}**", unsafe_allow_html=True)
    with right:
        st.markdown("**Echo's reading** (not verified)")
        st.write(scr["interpretation"] or "-")
    if scr["unresolved"]:
        st.markdown("**For the recruiter to follow up**")
        for u in scr["unresolved"]:
            st.markdown(f"- {esc(u)}", unsafe_allow_html=True)
    with st.expander("Answers question by question"):
        st.dataframe(
            [{"Question": a["question"], "Answer": a["answer"] or "-", "Status": a["status"].replace("_", " ")} for a in scr["answers"]],
            hide_index=True)
    with st.expander("Full transcript", expanded=True):
        transcript_view(scr["transcript"])


def contact_panel(r: dict, reason: str, job_title: str) -> None:
    """Message + options when Echo cannot reach the candidate by phone: add a number, or email them."""
    cid = r["candidate_id"]
    if reason == "no_phone":
        st.warning("**Phone number missing.** Echo cannot call this candidate because the resume has no phone number.")
    else:
        st.warning("**The phone was not picked up.** Echo could not reach this candidate by phone.")
    sent = [e for e in r["emails"] if e["status"] == "sent"]
    if sent:
        e = sent[0]
        when = e["sent_at"].strftime("%d %b %H:%M") if e["sent_at"] else ""
        st.success(f"Email sent {when}" + (" (practice mode: nothing was really sent)." if e["simulated"] else ".")
                   + " Replies arrive in your own inbox; when the candidate answers, add their number or times here.")
    elif r["emails"] and r["emails"][0]["status"] == "failed":
        st.error("The last email could not be sent: " + (r["emails"][0]["error"] or "unknown problem"))

    left, right = st.columns(2)
    with left:
        st.markdown("**Email the candidate to ask when they are available**" if r["email"] else "**No email address on this profile either**")
        if not r["email"]:
            st.caption("Add an email address on the right to contact them.")
        else:
            subj0, body0 = osvc.draft_availability_email(candidate_name=r["name"], job_title=job_title, reason=reason,
                                                         sender_name=user.get("name", "") if isinstance(user, dict) else "")
            subject = st.text_input("Subject", value=subj0, key=f"es_{cid}_{reason}")
            body = st.text_area("Message (you can edit it)", value=body0, height=260, key=f"eb_{cid}_{reason}")
            again = True
            if sent:
                again = st.checkbox("I know an email was already sent. Send another.", key=f"ea_{cid}_{reason}")
            st.caption(f"To: {r['email']}." + (f" {mailer_note}" if mailer_note else ""))
            if st.button("Send this email", type="primary", key=f"esend_{cid}_{reason}", disabled=not again):
                try:
                    with session_scope() as s_:
                        out = osvc.send_availability_email(s_, candidate_id=cid, user=state.db_user(s_), provider=mailer, subject=subject,
                                                           body=body, reason=reason, confirm_resend=bool(sent))
                except (ValueError, TransitionError) as exc:
                    st.error(str(exc))
                else:
                    state.flash("Email sent." if out["status"] == "sent" and not out["simulated"] else
                                "Practice mode: the email was recorded but nothing was really sent." if out["status"] == "sent" else
                                f"The email could not be sent: {out['message']}", "success" if out["status"] == "sent" else "error")
                    st.rerun()
    with right:
        st.markdown("**Add or fix contact details**")
        new_phone = st.text_input("Phone number", value=r["phone"] or "", key=f"ph_{cid}_{reason}", placeholder="+92 300 1234567")
        new_email = st.text_input("Email address", value=r["email"] or "", key=f"em_{cid}_{reason}")
        if st.button("Save contact details", key=f"sc_{cid}_{reason}"):
            try:
                with session_scope() as s_:
                    u_ = state.db_user(s_)
                    changed = osvc.set_contact(s_, candidate_id=cid, user=u_, phone=new_phone, email=new_email)
                    if "phone" in changed and r["status"] == S.APPROVED_FOR_SCREENING.value:
                        ss.queue_waiting(s_, requisition_id=req_id, user=u_, echo=echo, mailer=mailer)
            except (ValueError, TransitionError) as exc:
                st.error(str(exc))
            else:
                state.flash("Contact details saved." + (" The call is now in the queue." if "phone" in changed and r["status"] == S.APPROVED_FOR_SCREENING.value else ""))
                st.rerun()


# ====================================================================== candidates
job_title = next(j[1] for j in jobs if j[0] == req_id)


def card_chips(r: dict) -> str:
    scr, status = r["screening"], r["status"]
    sent = [e for e in r["emails"] if e["status"] == "sent"]
    chips: list[tuple[str, str, str]] = []  # (text, background, colour)
    if scr and scr["call_status"] == "in_progress":
        chips.append(("Calling now" if scr["simulated"] else "On the call (browser)", "#DCEBE3", "#1F4D40"))
    elif scr and scr["call_status"] == "queued" and LINK:
        ok = any(e["status"] == "sent" for e in r["link_emails"])
        chips.append(("Link sent, waiting for candidate" if ok else "Link not emailed yet", "#F1E3C6" if ok else "#EFDDE0", "#33091B" if ok else "#6E3F48"))
    elif scr and scr["call_status"] == "queued":
        chips.append((f"In call queue, number {scr['queue_position']}", "#F1E3C6", "#33091B"))
    elif status == S.APPROVED_FOR_SCREENING.value and not r["phone"]:
        chips.append(("Phone number missing", "#EFDDE0", "#6E3F48"))
    elif status == S.APPROVED_FOR_SCREENING.value:
        chips.append(("Waiting for your questions", "#F1E3C6", "#33091B"))
    elif status == S.SCREENING_COMPLETED_HR_REVIEW.value:
        chips.append(("Called, ready to review", "#DCEBE3", "#1F4D40"))
    elif status == S.NEEDS_MANUAL_REVIEW.value and scr and scr["call_status"] == "no_answer":
        chips.append(("Phone not picked up", "#EFDDE0", "#6E3F48"))
    elif status == S.NEEDS_MANUAL_REVIEW.value:
        chips.append(("Needs follow-up", "#EFDDE0", "#6E3F48"))
    elif status == S.APPROVED_FOR_INTERVIEW.value:
        chips.append(("Approved for interview", "#DCEBE3", "#1F4D40"))
    if scr and scr["transcript"] and scr["call_status"] != "in_progress":
        chips.append(("Transcript available", "#E9E4D8", "#4A4338"))
    if sent:
        chips.append(("Email sent" + (" (practice)" if sent[0]["simulated"] else ""), "#E3E9F0", "#2D4256"))
    elif r["emails"]:
        chips.append(("Email failed", "#F4DCD6", "#B3412F"))
    elif not r["phone"] and not r["email"]:
        chips.append(("No email either", "#F4DCD6", "#B3412F"))
    return " ".join(f'<span class="hl-badge" style="background:{bg};color:{fg}">{esc(t)}</span>' for t, bg, fg in chips)


def decision_bar(r: dict) -> None:
    """HR's decision on this profile: approve for an onsite interview (a pop-up asks who interviews and when) or reject."""
    cid = r["candidate_id"]
    st.markdown("**Your decision**")
    a1, a2 = st.columns(2)
    with a1:
        st.caption("A pop-up asks who will interview and when. The invitations are emailed as soon as you confirm.")
        if st.button("Approve for interview", type="primary", key=f"appr_{cid}"):
            stated = ((r.get("screening") or {}).get("availability") or {}).get("raw")
            schedule_dialog(cid, r["name"] or "", job_title, req_id, bool((r.get("email") or "").strip()), stated)
    with a2:
        why = st.text_input("Reason for rejecting (required)", key=f"why_{cid}")
        if st.button("Reject candidate", key=f"rej_{cid}", disabled=not why.strip()):
            run_action(lambda s, u: cs.decline_candidate(s, candidate_id=cid, user=u, reason=why), "Candidate rejected. Your reason is recorded.")


def detail(r: dict) -> None:
    """The open card: the call, transcript and decision first. The goodbye voice (if one is due) goes LAST, so it can never
    hold back or hide the transcript while the voice player starts up."""
    detail_body(r)
    scr = r["screening"]
    if scr and st.session_state.get("goodbye") == scr["id"] and scr["call_status"] != "in_progress":
        st.divider()
        voice_panel(scr, active=False)  # lets Echo say goodbye out loud after the last answer
        st.session_state.pop("goodbye", None)  # once only: opening this card later must show the transcript, not the voice player


def detail_body(r: dict) -> None:
    cid, status, scr = r["candidate_id"], r["status"], r["screening"]

    if scr and scr["call_status"] == "queued" and LINK:
        sent = [e for e in r["link_emails"] if e["status"] == "sent"]
        exp = scr["link_expires"].strftime("%d %b %H:%M") if scr["link_expires"] else ""
        if sent:
            when = sent[0]["sent_at"].strftime("%d %b %H:%M") if sent[0]["sent_at"] else ""
            st.success(f"Link emailed to {r['email']} on {when}" + (" (practice mode: nothing was really sent)." if sent[0]["simulated"] else ".")
                       + f" Waiting for the candidate to open it. It works until {exp}.")
        elif not r["email"]:
            st.warning("This profile has no email address, so the link could not be sent. Add an email below, or copy the link and send it yourself.")
        elif r["link_emails"]:
            st.error("The link email could not be sent: " + (r["link_emails"][0]["error"] or "unknown problem"))
        else:
            st.info("The link has not been emailed yet.")
        st.caption("Link for this candidate (keep it private, it is only for them):")
        st.code(scr["link"], language=None)
        b1, b2, _ = st.columns([1.4, 1.4, 3])
        if r["email"] and b1.button("Email the link again" if r["link_emails"] else "Email the link", key=f"lk_{cid}", type="primary"):
            def _send(s_, u_):
                out = cls.send_call_link(s_, screening_id=scr["id"], user=u_, provider=mailer)
                state.flash("Link emailed." if out["status"] == "sent" and not out["simulated"] else
                            "Practice mode: the email was recorded but nothing was really sent." if out["status"] == "sent" else
                            f"The link email could not be sent: {out['message']}", "success" if out["status"] == "sent" else "error")
            run_action(_send)
        if b2.button("Practice call", key=f"prac_{cid}", help="You type the candidate's side. Nothing is emailed."):
            run_action(lambda s, u: ss.start_call(s, screening_id=scr["id"], user=u, echo=echo))
        if not r["email"]:
            new_email = st.text_input("Email address", key=f"lkem_{cid}")
            if st.button("Save email and send the link", key=f"lksv_{cid}"):
                def _save_send(s_, u_):
                    osvc.set_contact(s_, candidate_id=cid, user=u_, email=new_email)
                    out = cls.send_call_link(s_, screening_id=scr["id"], user=u_, provider=mailer)
                    state.flash("Link emailed." if out["status"] == "sent" else f"Not sent: {out['message']}",
                                "success" if out["status"] == "sent" else "error")
                run_action(_save_send)
    elif scr and scr["call_status"] == "queued":
        st.info(f"Queued: number {scr['queue_position']} in line. Echo calls this candidate when the call before it ends.")
    elif status == S.APPROVED_FOR_SCREENING.value and not r["phone"]:
        contact_panel(r, "no_phone", job_title)
        st.divider()
        decision_bar(r)
    elif status == S.APPROVED_FOR_SCREENING.value and not (scr and scr["call_status"] == "in_progress"):
        st.info("Approved, but not in the call queue yet (you chose to modify the questions first).")
        q1, q2 = st.columns(2)
        if q1.button("Edit this job's questions", key=f"eq_{cid}"):
            st.session_state["qs_job"] = req_id
            st.session_state["qs_pending"] = list(dict.fromkeys(st.session_state.get("qs_pending", []) + [cid]))
            st.switch_page("pages/3_Screening_Questions.py")
        if q2.button("Queue the call with the current questions", key=f"qc_{cid}", type="primary"):
            run_action(lambda s, u: ss.queue_waiting(s, requisition_id=req_id, user=u, echo=echo, mailer=mailer), "Added to the call queue.")
    elif scr and scr["call_status"] == "in_progress":
        live_call(r, scr)
    elif status == S.SCREENING_COMPLETED_HR_REVIEW.value and scr:
        review_panel(r, scr, cid)
        st.divider()
        decision_bar(r)
        if st.button("Repeat the call", key=f"rep_{cid}"):
            run_action(lambda s, u: ss.rescreen(s, candidate_id=cid, user=u, echo=echo, mailer=mailer), "A new call link was emailed." if LINK else "The call was added to the queue again.")
    elif status == S.NEEDS_MANUAL_REVIEW.value and scr:
        if scr["call_status"] == "no_answer":
            contact_panel(r, "no_answer", job_title)
        else:
            st.info(r["status_reason"] or "This call needs HR follow-up.")
            review_panel(r, scr, cid)
        st.divider()
        decision_bar(r)
        if r["phone"] and st.button("Repeat the call", key=f"rep2_{cid}"):
            run_action(lambda s, u: ss.rescreen(s, candidate_id=cid, user=u, echo=echo, mailer=mailer), "A new call link was emailed." if LINK else "The call was added to the queue again.")
    elif status == S.APPROVED_FOR_INTERVIEW.value:
        st.success("Approved for an onsite interview. This candidate is in the Scheduling list for Cal-agent3.")
        if scr:
            with st.expander("Screening summary"):
                review_panel(r, scr, cid)

# ====================================================================== candidates: one small card each
opened: set = st.session_state.setdefault("open_cards", set())
for r in rows:
    cid, scr = r["candidate_id"], r["screening"]
    live = bool(scr and scr["call_status"] == "in_progress")
    queued_real = LINK and bool(scr and scr["call_status"] == "queued")
    is_open = live or queued_real or cid in opened
    with st.container(key=f"glass_scr_{cid}"):
        c_name, c_phone, c_chips, c_btn = st.columns([2.6, 1.8, 4, 1.1], vertical_alignment="center")
        c_name.markdown(f'<b>{esc(r["name"] or r["filename"] or "Unnamed candidate")}</b>', unsafe_allow_html=True)
        c_phone.markdown(f'<small>{esc(r["phone"] or "no phone")}</small>', unsafe_allow_html=True)
        c_chips.markdown(card_chips(r), unsafe_allow_html=True)
        if not live and not queued_real and c_btn.button("Close" if is_open else "Open", key=f"tog_{cid}"):
            opened.symmetric_difference_update({cid})
            st.session_state.pop("goodbye", None)
            st.rerun()
        if is_open:
            st.divider()
            slot = st.empty()  # the whole open card lives in one slot, so an older version of it can never stay behind on screen
            with slot.container():
                detail(r)
