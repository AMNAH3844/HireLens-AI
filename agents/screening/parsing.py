"""Small, deterministic readers for the answers a candidate gives. They never guess: no match -> None."""
import re

_NUM_WORDS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
              "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "a": 1, "an": 1}
_NUM = r"(\d+(?:\.\d+)?|zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|an?)"
_DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_NO_EXPERIENCE = re.compile(r"\b(no experience|fresher|fresh graduate|just graduated|recent graduate|no professional|"
                            r"none|zero experience|not yet|never worked)\b", re.I)


def _num(tok: str) -> float:
    return float(tok) if tok[0].isdigit() else float(_NUM_WORDS[tok.lower()])


def parse_experience(text: str) -> dict | None:
    t = text.lower()
    total = 0.0
    found = False
    for m in re.finditer(rf"{_NUM}\s*(?:\+\s*)?(years?|yrs?|months?|mos?)\b", t):
        n = _num(m[1])
        total += n if m[2].startswith("y") else n / 12
        found = True
    if "and a half" in t or "half year" in t:
        total += 0.5
        found = True
    if found:
        return {"years": round(total, 2)}
    if _NO_EXPERIENCE.search(t):
        return {"years": 0.0, "fresher": True}
    return None


_CURRENCY = {"pkr": "PKR", "rs": "PKR", "rupees": "PKR", "rupee": "PKR", "usd": "USD", "$": "USD", "dollars": "USD",
             "dollar": "USD", "eur": "EUR", "euro": "EUR", "euros": "EUR", "aed": "AED", "dirham": "AED", "gbp": "GBP", "£": "GBP"}
_MULT = {"k": 1_000, "thousand": 1_000, "lakh": 100_000, "lac": 100_000, "lacs": 100_000, "lakhs": 100_000,
         "m": 1_000_000, "million": 1_000_000}


def parse_salary(text: str) -> dict | None:
    t = text.lower()
    cur = next((v for k, v in _CURRENCY.items() if re.search(rf"(?<![a-z]){re.escape(k)}(?![a-z])", t)), None)
    m = re.search(r"(\d[\d,]*(?:\.\d+)?)\s*(k|thousand|lakhs?|lacs?|m|million)?(?![a-z])", t)
    if m:
        amount = float(m[1].replace(",", "")) * _MULT.get((m[2] or "").lower(), 1)
        if amount >= 100:  # '2 years' or 'room 5' is not a salary
            out = {"amount": amount}
            if cur:
                out["currency"] = cur
            return out
    if re.search(r"\b(negotiable|depends|open to|flexible|market rate|as per company|competitive)\b", t):
        return {"negotiable": True}
    return None


def parse_availability(text: str) -> dict | None:
    t = text.lower()
    days = [d for d in _DAYS if d in t or d[:3] + " " in t + " "]
    words = [w for w in ("tomorrow", "today", "next week", "this week", "weekend", "morning", "afternoon", "evening") if w in t]
    times = re.findall(r"\b\d{1,2}(?::\d{2})?\s*(?:am|pm)\b", t)
    flexible = bool(re.search(r"\b(any ?time|any day|flexible|whenever|all days|any day)\b", t))
    if days or words or times or flexible:
        return {"days": days, "when": words, "times": times, "flexible": flexible}
    return None


def parse_start(text: str) -> dict | None:
    t = text.lower()
    if re.search(r"\b(immediate(ly)?|right away|asap|straight away|any ?time|now)\b", t):
        return {"immediate": True}
    m = re.search(rf"{_NUM}\s*(day|week|month)s?\b", t)
    if m:
        n = _num(m[1])
        return {"days": int(n * {"day": 1, "week": 7, "month": 30}[m[2]])}
    if re.search(r"\b(next|this)\s+(week|month)\b|\bafter\b|\bnotice\b", t):
        return {"described": True}
    return None


def parse_name(text: str) -> str | None:
    t = re.sub(r"^(?:my name is|my name's|i am|i'm|im|this is|it is|it's|name is)\s+", "", text.strip(), flags=re.I)
    t = t.strip(" .,!")
    words = t.split()
    if 1 <= len(words) <= 5 and all(re.fullmatch(r"[A-Za-z][A-Za-z'.-]*", w) for w in words):
        return " ".join(w.capitalize() if w.islower() else w for w in words)
    return None


def parse_city(text: str) -> str | None:
    t = re.sub(r"^(?:i(?:'m| am)?\s+)?(?:currently\s+)?(?:live|living|based|located|staying|residing)?\s*(?:in|at|from)?\s+", "",
               text.strip(), flags=re.I).strip(" .,!")
    words = t.split()
    if 1 <= len(words) <= 4 and not re.search(r"\d", t) and not re.search(
            r"\b(like|love|hate|want|think|know|am|is|are|was|do|don't|can|will|my|your|the)\b", t, re.I):
        return t.title() if t.islower() else t
    return None


def word_count(text: str) -> int:
    return len(re.findall(r"[A-Za-z0-9+#.']+", text))
