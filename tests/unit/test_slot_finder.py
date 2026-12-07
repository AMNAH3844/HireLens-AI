"""Cal-agent3's slot picking and email drafting (no database)."""
from datetime import datetime, timedelta, timezone

from agents.scheduling.cal_agent import CalAgent
from agents.scheduling.email_drafter import draft_candidate_email, draft_interviewer_email, format_when
from agents.scheduling.slot_finder import find_slot, tz_for

TZ, _ = tz_for("Asia/Karachi")
SUNDAY = datetime(2026, 11, 8, 10, 0, tzinfo=timezone.utc)  # 15:00 in Karachi


def at(day, hour, minute=0):
    return datetime(2026, 11, day, hour, minute, tzinfo=TZ)


def test_first_slot_respects_notice_weekdays_and_working_hours():
    s = find_slot(now=SUNDAY, tz=TZ, availability=None, busy=[])
    assert s.start == at(9, 15) and s.end == at(9, 15, 45)  # 24h notice from Sunday 15:00 -> Monday 15:00
    far_friday = datetime(2026, 11, 13, 12, 0, tzinfo=timezone.utc)  # Fri 17:00 Karachi
    s = find_slot(now=far_friday, tz=TZ, availability=None, busy=[])
    assert s.start.weekday() == 0 and s.start.hour == 10  # weekend skipped, Monday opening


def test_candidates_days_and_times_are_preferred():
    av = {"days": ["wednesday"], "times": ["3pm"], "when": [], "flexible": False}
    s = find_slot(now=SUNDAY, tz=TZ, availability=av, busy=[])
    assert s.start == at(11, 15) and s.match == "day_and_time"
    s = find_slot(now=SUNDAY, tz=TZ, availability={"days": [], "times": [], "when": ["morning"], "flexible": False}, busy=[])
    assert s.start.hour in (10, 11) and s.start.day == 10  # first morning slot after the notice period


def test_busy_interviewers_are_not_double_booked_and_a_buffer_is_kept():
    busy = [(at(9, 15), at(9, 15, 45))]
    s = find_slot(now=SUNDAY, tz=TZ, availability=None, busy=busy)
    assert s.start >= at(9, 16)  # 15 minutes after the other interview ends, on a 30 minute grid
    assert s.start == at(9, 16, 0) or s.start == at(9, 16, 30)


def test_falls_back_to_the_earliest_free_slot_and_says_so():
    av = {"days": ["saturday"], "times": [], "when": [], "flexible": False}
    s = find_slot(now=SUNDAY, tz=TZ, availability=av, busy=[])
    assert s.match == "none" and s.start == at(9, 15)


def test_no_slot_when_everything_is_booked():
    busy = [(at(d, 0), at(d, 23, 59)) for d in range(8, 30)]
    assert find_slot(now=SUNDAY, tz=TZ, availability=None, busy=busy) is None


def test_unknown_timezone_falls_back_instead_of_crashing():
    tz, name = tz_for("Not/AZone")
    assert name == "UTC" and tz.utcoffset(None) == timedelta(0)


def test_emails_contain_the_time_place_and_people_and_no_placeholders():
    when = format_when(at(11, 15), "Asia/Karachi")
    assert when == "Wednesday, 11 November 2026 at 3:00 PM (Asia/Karachi)"
    panel = [{"id": "i1", "name": "Sara Khan", "role": "Engineering Manager", "email": "sara@x.com"},
             {"id": "i2", "name": "Omar Ali", "role": "", "email": "omar@x.com"}]
    subj, body = draft_candidate_email(candidate_name="Ayesha Khan", job_title="Backend Developer", when=when, duration=45,
                                       location="Office 4, Lahore", interviewers=panel, hr_name="Amna")
    assert "Hello Ayesha," in body and when in body and "Office 4, Lahore" in body and "Sara Khan, Engineering Manager" in body
    assert "Backend Developer" in subj and "{" not in body
    subj2, body2 = draft_interviewer_email(interviewer_name="Sara Khan", candidate_name="Ayesha Khan", candidate_email="a@x.com",
                                           candidate_phone="0300", job_title="Backend Developer", when=when, duration=45,
                                           location="", panel=panel, hr_name="Amna")
    assert "Hello Sara," in body2 and "a@x.com" in body2 and "Omar Ali" in body2 and "to be confirmed" in body2
    assert "Ayesha Khan" in subj2


def test_cal_agent_plans_slot_and_one_email_per_interviewer():
    panel = [{"id": "i1", "name": "Sara Khan", "role": "EM", "email": "sara@x.com"}]
    plan = CalAgent(None).plan(candidate_name="Ayesha Khan", candidate_email="a@x.com", candidate_phone=None, job_title="Dev",
                               availability={"days": ["tuesday"], "times": [], "when": [], "flexible": False}, busy=[], duration=45,
                               location="HQ", interviewers=panel, hr_name="Amna", now=SUNDAY, tz_name="Asia/Karachi",
                               day_start=10, day_end=17, notice_hours=24, days_ahead=14)
    assert plan.slot.start.weekday() == 1 and set(plan.interviewer_emails) == {"i1"} and plan.when in plan.candidate_email[1]


# ---- interviewers' own free times
def test_slot_is_only_inside_every_interviewers_free_window():
    from agents.scheduling.slot_finder import describe_availability
    windows = [{"name": "A", "availability": {"days": [0, 1, 2, 3, 4], "start": "10:00", "end": "17:00"}},
               {"name": "B", "availability": {"days": [2], "start": "14:00", "end": "16:00"}}]   # B: Wednesday 14:00-16:00 only
    s = find_slot(now=SUNDAY, tz=TZ, availability=None, busy=[], windows=windows)
    assert s.start.weekday() == 2 and 14 <= s.start.hour and s.end.hour * 60 + s.end.minute <= 16 * 60
    assert describe_availability(windows[1]["availability"]) == "Wed · 14:00-16:00"
    assert describe_availability(None) == "any working time"


def test_no_slot_when_free_times_never_overlap():
    windows = [{"name": "A", "availability": {"days": [0], "start": "10:00", "end": "12:00"}},
               {"name": "B", "availability": {"days": [1], "start": "10:00", "end": "12:00"}}]
    assert find_slot(now=SUNDAY, tz=TZ, availability=None, busy=[], windows=windows) is None


def test_window_problem_explains_the_reason():
    from agents.scheduling.slot_finder import window_problem
    from datetime import datetime, timedelta
    mon_9 = datetime(2026, 11, 16, 9, 0, tzinfo=TZ)
    a = {"days": [0, 1], "start": "10:00", "end": "13:00"}
    assert "does not fit" in window_problem(a, mon_9, mon_9 + timedelta(minutes=45))
    assert "not on Wed" in window_problem(a, mon_9 + timedelta(days=2, hours=1), mon_9 + timedelta(days=2, hours=2))
    assert window_problem(a, mon_9 + timedelta(hours=1), mon_9 + timedelta(hours=2)) is None
    assert window_problem(None, mon_9, mon_9) is None


def test_earliest_date_the_candidate_named():
    from datetime import date
    from agents.scheduling.slot_finder import earliest_stated_date as e
    ref = date(2026, 11, 9)
    assert e("I am free from 10 Nov", ref) == date(2026, 11, 10)
    assert e("November 12th or the 14th of Nov", ref) == date(2026, 11, 12)
    assert e("tomorrow afternoon", ref) == date(2026, 11, 10)
    assert e("any monday", ref) is None and e("", ref) is None and e(None, ref) is None
    assert e("Jan 5", date(2026, 12, 20)) == date(2027, 1, 5)
