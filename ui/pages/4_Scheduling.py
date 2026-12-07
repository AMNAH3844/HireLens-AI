"""Cal-agent3: set who interviews for each job, then move approved candidates to Cal-agent3, which picks a time and emails
the candidate and the interviewers. Everything on this page follows the job chosen in the dropdown."""
import sys
from datetime import datetime, time, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st

from ui.interview_dialog import schedule_dialog
from ui.theme import agent_banner, esc, note, setup_page

setup_page("Scheduling", "📅")

from agents.scheduling.slot_finder import tz_for
from app.core.config import get_settings
from app.services import scheduling_service as sch
from app.services.requisition_service import list_requisitions
from db.session import session_scope
from integrations.email.base import EmailError
from integrations.email.factory import build_email
from ui import state
from workflow.states import CandidateStatus as S
from workflow.transitions import TransitionError

user = state.require_login()
state.sidebar(user)
cfg = get_settings()
mailer, mailer_note = build_email(cfg)

st.title("Interview scheduling")
st.markdown(agent_banner("cal"), unsafe_allow_html=True)
state.show_flash()


def act(fn, ok: str | None = None) -> bool:
    try:
        with session_scope() as s:
            fn(s, state.db_user(s))
    except (ValueError, TransitionError) as exc:
        st.error(str(exc))
        return False
    if ok:
        state.flash(ok)
    st.rerun()
    return True


with session_scope() as s:
    jobs = [(r.requisition_id, r.title) for r in list_requisitions(s)]
if not jobs:
    st.info("Create a job first.")
    st.stop()
ids = [j[0] for j in jobs]
default = ids.index(st.session_state["active_req"]) if st.session_state.get("active_req") in ids else 0
req_id = st.selectbox("Job opening", ids, index=default, format_func=lambda i: next(j[1] for j in jobs if j[0] == i))
st.session_state["active_req"] = req_id
job_title = next(j[1] for j in jobs if j[0] == req_id)

with session_scope() as s:
    rows = sch.scheduling_rows(s, req_id)

if mailer_note:
    st.warning(mailer_note)

st.markdown(note("Interviews are booked from the Calling agent page: when you press Approve for interview you choose who interviews, "
                 "where, and when. This page lists the interviews that were set up and the emails sent for them."), unsafe_allow_html=True)
st.markdown(f"**Interviews for {esc(job_title)}**", unsafe_allow_html=True)
if not rows:
    st.info("No interviews for this job yet. Approve a candidate for interview on the Calling agent page.")


def chips(r: dict) -> str:
    iv = r["interview"]
    out = []
    if r["status"] == S.APPROVED_FOR_INTERVIEW.value:
        out.append(("Needs an interview time", "#F1E3C6", "#33091B"))
    elif iv and iv["send_status"] in ("sent", "partial"):
        out.append(("Invitation sent", "#DCEBE3", "#1F4D40"))
        if iv.get("match") in ("day", "time", "none"):
            out.append(("Not the candidate's preferred time", "#F1E3C6", "#33091B"))
        if iv["send_status"] == "partial":
            out.append(("An interviewer's email failed", "#F4DCD6", "#B3412F"))
    elif iv:
        out.append(("Sending failed", "#F4DCD6", "#B3412F"))
    return " ".join(f'<span class="hl-badge" style="background:{bg};color:{fg}">{esc(t)}</span>' for t, bg, fg in out)


for r in rows:
    cid, iv = r["candidate_id"], r["interview"]
    with st.container(key=f"glass_sched_{cid}"):
        a, b, c, d = st.columns([2.6, 2.6, 3.2, 1.7], vertical_alignment="center")
        a.markdown(f"<b>{esc(r['name'] or 'Unnamed candidate')}</b><br><small>{esc(job_title)}</small>", unsafe_allow_html=True)
        b.markdown(f"<small>{esc(r['phone'] or 'no phone')}<br>{esc(r['email'] or 'no email')}</small>", unsafe_allow_html=True)
        c.markdown(chips(r) + (f"<br><small>{esc(iv['when'])}</small>" if iv and iv["when"] and iv.get("status") != "cancelled" else ""),
                   unsafe_allow_html=True)
        if r["status"] == S.APPROVED_FOR_INTERVIEW.value:
            if r["availability"]:
                st.markdown(f"<small>Candidate said they are free: {esc(r['availability'])}</small>", unsafe_allow_html=True)
            if d.button("Schedule interview", key=f"mv_{cid}", type="primary"):
                schedule_dialog(cid, r["name"] or "", job_title, req_id, bool((r["email"] or "").strip()), r["availability"])
        elif iv:
            with st.expander("Interview details"):
                st.markdown(f"**When:** {esc(iv['when'])} · {iv['duration']} minutes", unsafe_allow_html=True)
                st.markdown(f"**Where:** {esc(iv['location'] or 'not set')}", unsafe_allow_html=True)
                ok = lambda d: "sent" if d.get("status") == "sent" else f"not sent ({d.get('error') or 'unknown problem'})"  # noqa: E731
                st.markdown(f"- Candidate: {esc(ok(iv['candidate_delivery']))}", unsafe_allow_html=True)
                for p in iv["interviewers"]:
                    st.markdown(f"- {esc(p['name'])}" + (f" ({esc(p['role'])})" if p["role"] else "") + f": {esc(ok(iv['interviewer_delivery'].get(p['id'], {})))}",
                                unsafe_allow_html=True)
                if iv["send_status"] != "sent" and st.button("Send the failed emails again", key=f"rt_{cid}", type="primary"):
                    act(lambda s, u: sch.retry_send(s, interview_id=iv["id"], user=u, provider=mailer), "Tried sending again.")
                if iv.get("status") in ("scheduled", "proposed"):
                    st.divider()
                    change = st.radio("Change this interview", ["No change", "Reschedule", "Cancel the interview"], horizontal=True,
                                      key=f"chg_{cid}")
                    if change == "Reschedule":
                        mode = st.radio("New time", ["Cal-agent3 picks the next free time", "I will choose the time"], key=f"rmode_{cid}")
                        why = st.text_input("Reason (optional, included in the email)", key=f"rwhy_{cid}")
                        picked = None
                        if mode.startswith("I will"):
                            tz_, _ = tz_for(cfg.interview_timezone)
                            d1, d2 = st.columns(2)
                            day = d1.date_input("Date", value=(datetime.now(tz_) + timedelta(days=2)).date(), key=f"rd_{cid}")
                            at = d2.time_input("Time", value=time(11, 0), step=900, key=f"rt2_{cid}")
                            picked = datetime.combine(day, at, tzinfo=tz_)
                            with session_scope() as s_chk:
                                chk = sch.check_time(s_chk, requisition_id=req_id, start=picked, duration=iv["duration"],
                                                     exclude_start=datetime.fromisoformat(iv["when_iso"]) if iv.get("when_iso") else None,
                                                     panel=iv["interviewers"], candidate_id=cid, enforce_hours=False)
                            if chk["ok"]:
                                st.success("Everyone is free at that time. You can approve it below.")
                            else:
                                for why_ in chk["problems"]:
                                    st.warning(why_)
                                sug = chk["suggestion"]
                                if sug is not None:
                                    st.info(f"Nearest time that works for everyone: {sug.start:%a %d %b, %H:%M}")
                                    if st.button("Use that time instead", key=f"rsug_{cid}"):
                                        act(lambda s, u, st_=sug.start: sch.reschedule(s, interview_id=iv["id"], user=u, provider=mailer,
                                                                                      new_start=st_, reason=why),
                                            "Interview rescheduled to the nearest free time. Everyone was emailed.")
                        if st.button("Reschedule and email everyone", type="primary", key=f"rgo_{cid}",
                                     disabled=bool(picked and not chk["ok"])):
                            act(lambda s, u: sch.reschedule(s, interview_id=iv["id"], user=u, provider=mailer, new_start=picked, reason=why),
                                "Interview rescheduled. Everyone was emailed the new time.")
                    elif change == "Cancel the interview":
                        why = st.text_input("Reason", key=f"cwhy_{cid}", help="Required only if you close the candidate.")
                        tell = st.checkbox("Email the candidate and interviewers", value=True, key=f"ctell_{cid}")
                        after = st.radio("Afterwards", ["Keep the candidate approved to schedule again", "Close this candidate"], key=f"cafter_{cid}")
                        if st.button("Cancel interview", type="primary", key=f"cgo_{cid}"):
                            act(lambda s, u: sch.cancel_interview(s, interview_id=iv["id"], user=u, provider=mailer, reason=why, notify=tell,
                                                                  close_candidate=after.startswith("Close")),
                                "Interview cancelled.")

with st.expander("Email check"):
    st.markdown(
        f"Sending mode: **{'not connected (nothing is sent)' if mailer.simulated else 'real, through SMTP'}** · "
        f"`EMAIL_PROVIDER={cfg.email_provider or '(empty)'}` · `SMTP_USER={cfg.smtp_user or '(empty)'}` · "
        f"password {'set' if cfg.smtp_password else '(empty)'}")
    if st.button("Send a test email to myself", key="test_mail"):
        target = cfg.smtp_user or cfg.email_from
        try:
            res = mailer.send(to=target, subject="HireLens test email", body="If you can read this, HireLens can send email.")
            st.success("Nothing was sent: email is not connected." if res.simulated else f"Sent to {target}. Check your inbox and spam.")
        except (EmailError, ValueError) as exc:
            st.error(str(exc))
