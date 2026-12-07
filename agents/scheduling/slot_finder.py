"""Pick an interview time. Pure code, no database and no model, so the result is predictable and easy to test.

Rules: Monday to Friday, inside working hours, at least `notice_hours` from now, never overlapping another interview of the
same interviewers (plus a short buffer). The candidate's stated days and times are preferred; if nothing fits them, the
earliest free slot is used and the result says so.
"""
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone, tzinfo

try:  # Windows needs the 'tzdata' package for named zones; without it we fall back to a fixed offset
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None  # type: ignore[assignment]

DAY_INDEX = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6}
KNOWN_FIXED = {"Asia/Karachi": 5, "Asia/Kolkata": 5.5, "Asia/Dubai": 4, "Europe/London": 0, "UTC": 0}


def tz_for(name: str) -> tuple[tzinfo, str]:
    """(tzinfo, name to show). Falls back to a fixed offset for a few common zones, else UTC."""
    if ZoneInfo is not None:
        try:
            return ZoneInfo(name), name
        except Exception:  # noqa: BLE001 - missing tz database or unknown name
            pass
    if name in KNOWN_FIXED:
        return timezone(timedelta(hours=KNOWN_FIXED[name])), name
    return timezone.utc, "UTC"


DAY_SHORT = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _minutes(text: str, default: int) -> int:
    try:
        h, m = str(text).split(":")[:2]
        return int(h) * 60 + int(m)
    except (ValueError, TypeError):
        return default


def describe_availability(a: dict | None) -> str:
    """'Mon, Wed · 10:00-13:00' (or 'any working time' when nothing is restricted)."""
    if not a:
        return "any working time"
    days = sorted(d for d in a.get("days", []) if 0 <= d <= 6)
    if days == [0, 1, 2, 3, 4]:
        day_text = "Mon-Fri"
    elif days:
        day_text = ", ".join(DAY_SHORT[d] for d in days)
    else:
        day_text = "any day"
    return f"{day_text} · {a.get('start', '00:00')}-{a.get('end', '23:59')}"


def window_problem(a: dict | None, start: datetime, end: datetime) -> str | None:
    """Why this interviewer cannot take [start, end), or None when it fits their stated availability."""
    if not a:
        return None
    days = a.get("days") or []
    if days and start.weekday() not in days:
        return f"is only free {describe_availability(a)}, not on {DAY_SHORT[start.weekday()]}"
    lo, hi = _minutes(a.get("start", "00:00"), 0), _minutes(a.get("end", "23:59"), 24 * 60)
    s_min, e_min = start.hour * 60 + start.minute, end.hour * 60 + end.minute
    if end.date() != start.date() or s_min < lo or e_min > hi:
        return f"is only free {describe_availability(a)}, so {start:%H:%M}-{end:%H:%M} does not fit"
    return None


@dataclass
class Slot:
    start: datetime
    end: datetime
    match: str  # any | day_and_time | day | time | none  (how well it fits what the candidate said)


def _prefs(availability: dict | None) -> tuple[set[int], set[int], bool]:
    """(preferred weekdays, preferred hours of day, candidate said any time works)."""
    a = availability or {}
    days = {DAY_INDEX[d] for d in a.get("days", []) if d in DAY_INDEX}
    hours: set[int] = set()
    for t in a.get("times", []):
        digits = "".join(ch if ch.isdigit() or ch == ":" else " " for ch in t).split()
        if not digits:
            continue
        h = int(digits[0].split(":")[0]) % 12
        hours.add(h + 12 if "pm" in t.lower() else h)
    for w in a.get("when", []):
        if w == "morning":
            hours |= set(range(9, 12))
        elif w == "afternoon":
            hours |= set(range(12, 17))
    return days, hours, bool(a.get("flexible"))


def find_slot(*, now: datetime, tz: tzinfo, availability: dict | None, busy: list[tuple[datetime, datetime]], duration: int = 45,
              day_start: int = 10, day_end: int = 17, notice_hours: int = 24, days_ahead: int = 14, step: int = 30,
              buffer: int = 15, windows: list[dict] | None = None) -> Slot | None:
    """`windows` = [{"name":..., "availability": {...}}] one per interviewer; a slot must fit inside every one of them."""
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    pref_days, pref_hours, flexible = _prefs(availability)
    earliest = now.astimezone(tz) + timedelta(hours=notice_hours)
    earliest = earliest.replace(second=0, microsecond=0)
    earliest += timedelta(minutes=(-earliest.minute) % step)
    pad = timedelta(minutes=buffer)
    best: tuple[tuple[int, int, datetime], Slot] | None = None
    for offset in range(days_ahead + 1):
        day = (earliest + timedelta(days=offset)).date()
        if day.weekday() > 4:
            continue
        cursor = datetime(day.year, day.month, day.day, day_start, 0, tzinfo=tz)
        limit = datetime(day.year, day.month, day.day, day_end, 0, tzinfo=tz)
        while cursor + timedelta(minutes=duration) <= limit:
            start, end = cursor, cursor + timedelta(minutes=duration)
            cursor += timedelta(minutes=step)
            if start < earliest or any(start < b_end + pad and end + pad > b_start for b_start, b_end in busy):
                continue
            if windows and any(window_problem(w.get("availability"), start, end) for w in windows):
                continue
            day_ok = flexible or not pref_days or start.weekday() in pref_days
            time_ok = flexible or not pref_hours or start.hour in pref_hours
            score = (0 if day_ok else 1, 0 if time_ok else 1, start)
            stated = bool(pref_days or pref_hours) and not flexible
            match = ("any" if not stated else "day_and_time" if day_ok and time_ok else "day" if day_ok and pref_days
                     else "time" if time_ok and pref_hours else "none")
            if best is None or score < best[0]:
                best = (score, Slot(start, end, match))
    return best[1] if best else None


# ---------------------------------------------------------------- what the candidate said about dates
_MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12}
_MONTH_RE = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
_DAY_FIRST = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s*(?:of\s+)?{_MONTH_RE}\b")
_MONTH_FIRST = re.compile(rf"\b{_MONTH_RE}\s+(\d{{1,2}})(?:st|nd|rd|th)?\b")


def earliest_stated_date(raw: str | None, ref: date) -> date | None:
    """The earliest calendar date the candidate named ('10 Nov', 'November 12th', 'tomorrow'), or None if they named none.
    `ref` is the day the call took place, so 'tomorrow' means the day after the call."""
    t = (raw or "").lower()
    found: list[date] = []

    def add(day: int, month_word: str) -> None:
        month = _MONTHS.get(month_word[:4] if month_word.startswith("sept") else month_word[:3])
        try:
            d = date(ref.year, month, day)
        except (TypeError, ValueError):
            return
        if d < ref - timedelta(days=60):  # 'January' said in December means next year
            d = date(ref.year + 1, month, day)
        found.append(d)

    for m in _DAY_FIRST.finditer(t):
        add(int(m[1]), m[2])
    for m in _MONTH_FIRST.finditer(t):
        add(int(m[2]), m[1])
    if re.search(r"\btomorrow\b", t):
        found.append(ref + timedelta(days=1))
    if re.search(r"\btoday\b", t):
        found.append(ref)
    return min(found) if found else None


def stated_mismatch(availability: dict | None, start: datetime) -> str | None:
    """A gentle note when the chosen time is not on a weekday / hour the candidate said they are free (not a blocker)."""
    a = availability or {}
    if a.get("flexible"):
        return None
    days = [DAY_INDEX[d] for d in a.get("days", []) if d in DAY_INDEX]
    if days and start.weekday() not in days:
        return "They said they are free on " + ", ".join(DAY_SHORT[d] for d in sorted(days)) + f", and this is a {DAY_SHORT[start.weekday()]}."
    return None
