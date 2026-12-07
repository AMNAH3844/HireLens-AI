"""Clean up the requirement list HR typed so scoring judges what the job really asks for.

* "Can Be A Fresher" / "Fresh Graduate" describe WHO may apply, not a skill -> removed, and the job is
  flagged entry-level (experience is then not counted and cannot cap the score).
* Typos and duplicates ("Web Developemnt", "Mysql Database" + "MySQL") are merged into one skill.
"""
import difflib
import re
from dataclasses import dataclass, field

from agents.scoring.skills import VOCAB

# Phrases that say "no experience needed" (a negation right before them, e.g. "no freshers", cancels them).
ENTRY_RE = re.compile(
    r"(?<![A-Za-z])(freshers?|fresh[\s-]*gradu\w*|fresh[\s-]*grads?|entry[\s-]*level|"
    r"no\s+(?:prior\s+|previous\s+)?experience(?:\s+(?:is\s+)?(?:required|needed|necessary))?|"
    r"experience\s+(?:is\s+)?not\s+(?:required|needed|necessary)|recent\s+gradu\w*|new\s+gradu\w*)(?![A-Za-z])",
    re.I)
_NEGATION_RE = re.compile(r"(?:\bno|\bnot|\bnon|\bnever|\bwithout|n't)(?:[\s-]+[\w']+){0,3}[\s-]*$", re.I)

_PREFIX_RE = re.compile(
    r"^(?:(?:can|could|may)\s+be\s+(?:an?\s+)?|(?:experience|knowledge|proficiency|expertise|familiarity|understanding)"
    r"\s+(?:with|in|of|on)\s+|(?:strong|good|solid|basic|hands[\s-]*on|working|practical)\s+)+", re.I)
_SUFFIX_RE = re.compile(
    r"\s+(?:databases?|db|skills?|knowledge|experience|programming(?:\s+language)?|framework|library)$", re.I)


@dataclass
class Requirements:
    skills: list[str] = field(default_factory=list)
    entry_level: bool = False
    notes: list[str] = field(default_factory=list)


def detect_entry_level(text: str) -> bool:
    for m in ENTRY_RE.finditer(text or ""):
        if not _NEGATION_RE.search(text[max(0, m.start() - 24): m.start()]):
            return True
    return False


def _lookup() -> tuple[dict[str, str], list[str]]:
    exact: dict[str, str] = {}
    for canon, aliases in VOCAB.items():
        exact[canon.lower()] = canon
        for a in aliases:
            exact.setdefault(a.lower(), canon)
    fuzzy_pool = [k for k in exact if len(k) >= 6]
    return exact, fuzzy_pool


_EXACT, _FUZZY_POOL = _lookup()


def canonical_skill(raw: str) -> tuple[str, str | None]:
    """Return (clean skill name, note or None)."""
    item = re.sub(r"\s+", " ", raw or "").strip(" -•*\t\"'.,;:")
    stripped = _PREFIX_RE.sub("", item).strip()
    stripped = _SUFFIX_RE.sub("", stripped).strip() or stripped or item
    key = stripped.lower()
    if key in _EXACT:
        canon = _EXACT[key]
        return canon, (f"“{raw.strip()}” read as “{canon}”" if canon.lower() != raw.strip().lower() else None)
    if len(key) >= 6:
        close = difflib.get_close_matches(key, _FUZZY_POOL, n=1, cutoff=0.85)
        if close:
            canon = _EXACT[close[0]]
            return canon, f"“{raw.strip()}” looks like a typo; read as “{canon}”"
    pretty = stripped if any(c.isupper() for c in stripped) else " ".join(w.capitalize() for w in stripped.split())
    return pretty, (f"“{raw.strip()}” cleaned to “{pretty}”" if pretty.lower() != raw.strip().lower() else None)


def normalise_requirements(items, jd_text: str = "") -> Requirements:
    out = Requirements()
    seen: dict[str, str] = {}
    for raw in items or []:
        raw = str(raw or "").strip()
        if not raw:
            continue
        if ENTRY_RE.search(raw) or re.fullmatch(r"(?:can be )?(?:an? )?(?:fresh\s+)?gradu\w*s?", raw.strip(), re.I):
            if detect_entry_level(raw) or ENTRY_RE.search(raw):
                out.entry_level = True
            out.notes.append(f"“{raw}” says who can apply, not a skill. It is not scored; the job is treated as open to freshers.")
            continue
        skill, note = canonical_skill(raw)
        key = skill.lower()
        if key in seen:
            out.notes.append(f"“{raw}” duplicates “{seen[key]}” and was merged.")
            continue
        seen[key] = skill
        out.skills.append(skill)
        if note:
            out.notes.append(note)
    if detect_entry_level(jd_text):
        out.entry_level = True
    return out
