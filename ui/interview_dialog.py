"""Pop-up used to approve a finished screening for an interview and book it in one step.

HR types who interviews (name + email), where (office or link), and the date and time with AM/PM. The pop-up checks the time
live: past dates, the date the candidate said they are free from, and clashes with other candidates of the same role or with
the interviewer's other interviews. Only a time that passes can be sent. The Scheduling page then just lists what was sent.
"""
from datetime import date, datetime, time, timedelta

import streamlit as st

from agents.scheduling.cal_agent import CalAgent
from agents.scheduling.slot_finder import earliest_stated_date, tz_for
from app.core.config import get_settings
from app.services import scheduling_service as sch
from db.session import session_scope
from integrations.email.factory import build_email
from ui import state
from ui.theme import esc
from workflow.transitions import TransitionError

MINUTES = ["00", "15", "30", "45"]
MAX_ROWS = 3


def _to_24h(hour12: int, ap: str) -> int:
    return hour12 % 12 + (12 if ap == "PM" else 0)


def _use_time(cid: str, when: datetime) -> None:
    """Button callback: put a suggested time into the form."""
    h = when.hour % 12 or 12
    minute = f"{(when.minute // 15) * 15:02d}"
    st.session_state[f"sd_{cid}"] = when.date()
    st.session_state[f"sh_{cid}"], st.session_state[f"sm_{cid}"] = h, minute
    st.session_state[f"sap_{cid}"] = "PM" if when.hour >= 12 else "AM"


def _pick_previous(cid: str, i: int, known: dict) -> None:
    person = known.get(st.session_state.get(f"ivpick_{cid}_{i}"))
    if person:
        st.session_state[f"ivn_{cid}_{i}"], st.session_state[f"ive_{cid}_{i}"] = person["name"], person["email"]


@st.dialog("Approve for interview", width="large")
def schedule_dialog(cid: str, name: str, job_title: str, req_id: str, has_email: bool, stated_raw: str | None = None) -> None:
    cfg = get_settings()
    tz, tz_name = tz_for(cfg.interview_timezone)
    today = datetime.now(tz).date()
    with session_scope() as s_:
        previous = sch.list_interviewers(s_, req_id)
        setup = sch.get_setup(s_, req_id)
    known = {f"{p['name']} ({p['email']})": p for p in previous}

    st.markdown(f"**{esc(name or 'This candidate')}** is approved for the **{esc(job_title)}** role. "
                "Choose who interviews and when. The invitations are emailed right after you confirm.", unsafe_allow_html=True)
    if stated_raw:
        st.caption(f"What the candidate said about their availability: “{stated_raw}”")

    # ---- who interviews
    st.markdown(f"**Who will interview for the {esc(job_title)} role?**", unsafe_allow_html=True)
    count_key = f"ivcount_{cid}"
    st.session_state.setdefault(count_key, 1)
    people = []
    for i in range(st.session_state[count_key]):
        if known:
            st.selectbox("Pick someone you used before", ["Type a new interviewer"] + list(known), key=f"ivpick_{cid}_{i}",
                         on_change=_pick_previous, args=(cid, i, known), label_visibility="collapsed" if i else "visible")
        n1, n2 = st.columns(2)
        nm = n1.text_input("Interviewer name" if not i else f"Interviewer {i + 1} name", key=f"ivn_{cid}_{i}", placeholder="Sara Khan")
        em = n2.text_input("Interviewer email" if not i else f"Interviewer {i + 1} email", key=f"ive_{cid}_{i}", placeholder="sara@company.com")
        people.append({"name": nm, "email": em, "role": ""})
    if st.session_state[count_key] < MAX_ROWS and st.button("Add another interviewer", key=f"ivadd_{cid}"):
        st.session_state[count_key] += 1
        st.rerun(scope="fragment")

    # ---- where, when
    where = st.text_input("Where (office address or meeting link)", value=setup["location"], key=f"loc_{cid}",
                          placeholder="Office 4, Gulberg, Lahore  or  https://meet.google.com/...")
    earliest = earliest_stated_date(stated_raw, today)
    default_day = max(today + timedelta(days=1), earliest or today)
    while default_day.weekday() > 4:
        default_day += timedelta(days=1)
    st.session_state.setdefault(f"sd_{cid}", default_day)
    st.session_state.setdefault(f"sh_{cid}", 11)
    st.session_state.setdefault(f"sm_{cid}", "00")
    st.session_state.setdefault(f"sap_{cid}", "AM")
    d1, d2, d3, d4, d5 = st.columns([2.2, 1, 1, 1, 1.4], vertical_alignment="bottom")
    day: date = d1.date_input("Date", key=f"sd_{cid}", min_value=today, format="DD/MM/YYYY")
    hour = d2.selectbox("Hour", list(range(1, 13)), key=f"sh_{cid}")
    minute = d3.selectbox("Minute", MINUTES, key=f"sm_{cid}")
    ap = d4.selectbox("AM / PM", ["AM", "PM"], key=f"sap_{cid}")
    length = d5.number_input("Minutes", min_value=15, max_value=180, step=15, value=int(setup["duration_minutes"]), key=f"len_{cid}")
    start = datetime.combine(day, time(_to_24h(int(hour), ap), int(minute)), tzinfo=tz)
    st.caption(f"**{day:%A}**, {day:%d %B %Y} at {hour}:{minute} {ap}  ·  times are in {tz_name}")

    email_new = None
    if not has_email:
        email_new = st.text_input("Candidate's email (the resume has none)", key=f"cem_{cid}")

    # ---- live check
    typed = [p for p in people if p["email"].strip()]
    with session_scope() as s_:
        chk = sch.check_time(s_, requisition_id=req_id, start=start, duration=int(length), candidate_id=cid, enforce_hours=False,
                             panel=[{"name": p["name"] or p["email"], "email": p["email"].strip(), "availability": None} for p in typed])
    for msg in chk["problems"]:
        st.error(msg)
    for msg in chk["warnings"]:
        st.info(msg)
    sug = chk["suggestion"]
    if not chk["ok"] and sug is not None:
        shown = sug.start.astimezone(tz)
        st.button(f"Use the nearest free time: {shown:%a %d %b}, {shown.strftime('%I:%M %p').lstrip('0')}", key=f"sug_{cid}",
                  on_click=_use_time, args=(cid, shown))
    if chk["ok"]:
        st.success("This time is free. Nobody else is booked then.")

    ready = chk["ok"] and bool(where.strip()) and all(p["name"].strip() and p["email"].strip() for p in typed) and bool(typed) \
        and (has_email or bool((email_new or "").strip()))
    if st.button("Approve and send invitations", type="primary", key=f"book_{cid}", disabled=not ready, use_container_width=True):
        mailer, _ = build_email(cfg)
        try:
            with session_scope() as s_:
                made = sch.schedule_interview(s_, candidate_id=cid, user=state.db_user(s_), cal=CalAgent(None), provider=mailer,
                                              interviewers=people, location=where, start=start, duration=int(length),
                                              candidate_email=email_new)
                ok = made.send_status == "sent"
                simulated = mailer.simulated
        except (ValueError, TransitionError) as exc:
            st.error(str(exc))
            return
        if ok and simulated:
            state.flash(f"Interview booked for {day:%A %d %b}, {hour}:{minute} {ap}. Email is not connected, so nothing was really sent. "
                        "See the Scheduling page.", "warning")
        elif ok:
            state.flash(f"Interview booked for {day:%A %d %b}, {hour}:{minute} {ap}. Invitations were emailed to the candidate and the interviewer.")
        else:
            state.flash("The interview is booked but an email did not go out. Open the Scheduling page and press Send again.", "warning")
        st.rerun()
