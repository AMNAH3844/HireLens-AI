"""Turn HR's rough notes into a polished job description draft. HR always edits and finalises it."""
import re

from agents.common.llm_client import LLMClient, LLMError
from agents.common.prompt_guard import scan_for_injection
from agents.scoring.prompts import JD_SYSTEM, build_jd_user_prompt
from agents.scoring.requirements import normalise_requirements
from agents.scoring.skills import find_skills_in_text
from app.schemas.requisition import JDDraft

VERBS = re.compile(
    r"\b(build|builds|develop|develops|design|designs|maintain|maintains|collaborate|collaborates|manage|manages|"
    r"lead|leads|write|writes|test|tests|deploy|deploys|analy[sz]e|analy[sz]es|create|creates|implement|implements|"
    r"support|supports|review|reviews|optimi[sz]e|optimi[sz]es|work|works|own|owns|ship|ships)\b", re.I)
PREF_CUES = re.compile(r"\b(nice to have|preferred|bonus|plus|good to have|an advantage|would be a plus)\b", re.I)
NOT_A_TITLE = {"someone", "somebody", "anyone", "person", "people", "candidate", "candidates", "a", "an", "the", "team"}
YEARS = re.compile(r"(\d{1,2}(?:\.\d)?)\s*\+?\s*(?:years?|yrs?)", re.I)


LEAD_IN = re.compile(r"^(?:we are looking for\s+|we need\s+|looking for\s+|someone who can\s+|someone who\s+|someone to\s+|needs? to\s+|must\s+|you will\s+)", re.I)


def _sentences(text: str) -> list[str]:
    # bullets start a new item; a plain line wrap does NOT end a sentence
    text = re.sub(r"\n\s*(?=[-•*]\s)", "\n\n", text)
    text = re.sub(r"(?<!\n)\n(?!\n)", " ", text)
    parts = re.split(r"(?<=[.!?])\s+|\n{2,}|;\s+", text)
    return [p.strip(" -•*\t,") for p in parts if len(p.strip(" -•*\t,")) > 3]


# phrases that introduce a list of skills in everyday wording
SKILL_CUES = re.compile(
    r"(?:should|must|needs? to|has to|will need to)?\s*\b(?:know|knows|knowledge of|experience (?:with|in|of)|"
    r"proficien(?:t|cy) (?:in|with)|familiar(?:ity)? with|skilled in|expertise in|understanding of|good at|strong in|"
    r"hands-on (?:with|experience (?:with|in))|working knowledge of|comfortable with|should have|must have|"
    r"nice to have|preferred|bonus|good to have|requires?|needs?|work(?:s|ing)? with|using)\b[:\s]+", re.I)
FILLER = re.compile(
    r"^(?:the|a|an|some|good|strong|solid|basic|deep|hands-on|working|practical|any|of|in|with|and|also|"
    r"knowledge of|experience (?:with|in|of)|understanding of|familiarity with)\s+", re.I)
TRAIL = re.compile(r"\s+(?:skills?|experience|knowledge|expertise|proficiency|etc\.?)$", re.I)
NON_SKILL = re.compile(r"\d|\b(?:years?|yrs?|team|person|someone|candidate|company|role|job|position)\b", re.I)


def _skills_from_sentence(sentence: str) -> list[str]:
    """'a person should know python, datasets, pipelines' -> ['Python', 'Datasets', 'Pipelines']."""
    m = SKILL_CUES.search(sentence)
    if not m:
        return []
    tail = re.split(r"[.;:!?]|\bso that\b|\bwho\b|\bwhen\b", sentence[m.end():])[0]
    out: list[str] = []
    for part in re.split(r",|\band\b|&|\bas well as\b|\bplus\b|\bor\b", tail, flags=re.I):
        item = part.strip(" -•*\t\"'()")
        if "/" in item and all(len(x) > 3 for x in item.split("/")):  # 'Python/Java' -> two skills; 'CI/CD' stays whole
            pieces = [x.strip() for x in item.split("/")]
        else:
            pieces = [item]
        for item in pieces:
            _add_skill_item(item, out)
    return out


def _add_skill_item(item: str, out: list[str]) -> None:
    for _ in range(3):  # peel leading filler words
        item = FILLER.sub("", item).strip()
    item = TRAIL.sub("", item).strip()
    if not item or len(item) > 32 or len(item.split()) > 4 or NON_SKILL.search(item):
        return
    if VERBS.search(item) or re.search(r"\bwith\b", item, re.I):  # an action, not a skill ('ship with docker')
        return
    out.append(item)


def _canonical(skill: str) -> str:
    from agents.scoring.skills import VOCAB

    key = skill.lower()
    for canon, al in VOCAB.items():
        if canon.lower() == key or key in al:
            return canon
    return " ".join(w if w.isupper() else w.capitalize() for w in skill.split())


def _merge_skills(*groups: list[str]) -> list[str]:
    seen, out = set(), []
    for g in groups:
        for sk in g:
            k = sk.lower()
            if k not in seen:
                seen.add(k)
                out.append(sk)
    return out


def _cap(s: str) -> str:
    s = s.strip().rstrip(".")
    return s[:1].upper() + s[1:]


def polish_offline(rough: str, title_hint: str | None = None) -> JDDraft:
    """Template-based polish (no AI). Honest and predictable; use Azure for real rewriting."""
    sents = _sentences(rough)
    title = (title_hint or "").strip()
    if not title:
        m = re.search(r"(?:looking for|hiring|need|seeking)\s+(?:an?\s+|the\s+)?([A-Za-z][A-Za-z /+#.-]{2,50}?)(?:\s+(?:with|who|to|for|in|at)\b|[.,\n]|$)", rough, re.I)
        title = " ".join(w if w.isupper() else w.capitalize() for w in m.group(1).split()) if m else ""
        if title.split()[:1] and title.split()[0].lower() in NOT_A_TITLE:
            title = ""

    pref_sents = [s for s in sents if PREF_CUES.search(s)]
    pref_skills = _merge_skills(
        find_skills_in_text(" ".join(pref_sents)) if pref_sents else [],
        [_canonical(x) for s in pref_sents for x in _skills_from_sentence(s)],
    )
    plain = [s for s in sents if not PREF_CUES.search(s)]
    required = _merge_skills(
        [x for x in find_skills_in_text(rough) if x not in pref_skills],
        [_canonical(x) for s in plain for x in _skills_from_sentence(s)],
    )
    required = [x for x in required if x.lower() not in {p.lower() for p in pref_skills}]

    reqs = normalise_requirements(required, rough)
    required = reqs.skills
    pref_skills = normalise_requirements(pref_skills).skills
    ym = YEARS.search(rough)
    min_exp = None if (reqs.entry_level and not ym) else (float(ym.group(1)) if ym else None)
    arrangement = next((a for a, rx in (("Remote", r"\bremote\b"), ("Hybrid", r"\bhybrid\b"), ("On-site", r"\bon-?site\b")) if re.search(rx, rough, re.I)), None)
    lm = re.search(r"\b(?:location\s*[:\-]|based in|office in|located in)\s*([A-Za-z]+(?:,?\s[A-Z][A-Za-z]+)?)", rough, re.I)
    location = lm.group(1).strip().title() if lm else None

    resp = [_cap(LEAD_IN.sub("", s)) for s in sents if VERBS.search(s) and not PREF_CUES.search(s) and not YEARS.search(s)][:8]
    summary = f"We are looking for a {title} to join our team." if title else "We are looking for a candidate to join our team."

    md = ([f"# {title}", ""] if title else []) + ["## About the role", summary, ""]
    if resp:
        md += ["## Responsibilities"] + [f"- {r}" for r in resp] + [""]
    req_lines = ([f"{min_exp:g}+ years of relevant experience"] if min_exp else []) + [f"Experience with {s}" for s in required]
    if reqs.entry_level:
        req_lines.append("Freshers and recent graduates are welcome to apply")
    if req_lines:
        md += ["## Requirements"] + [f"- {r}" for r in req_lines] + [""]
    if pref_skills:
        md += ["## Nice to have"] + [f"- {s}" for s in pref_skills] + [""]
    wa = ", ".join(x for x in (arrangement, location) if x)
    if wa:
        md += ["## Work arrangement", wa, ""]

    return JDDraft(
        title=title, summary=summary, responsibilities=resp, required_skills=required, preferred_skills=pref_skills,
        min_experience_years=min_exp, work_arrangement=arrangement, location=location,
        job_description="\n".join(md).strip(),
    )


def generate_jd(rough: str, title_hint: str | None, llm: LLMClient | None) -> tuple[JDDraft, str, list[str]]:
    """Return (draft, engine_used, warnings)."""
    warnings = scan_for_injection(rough)
    if llm is not None:
        try:
            draft = llm.complete_json(system=JD_SYSTEM, user=build_jd_user_prompt(rough, title_hint), schema=JDDraft)
            return draft, llm.model_version, warnings
        except LLMError as exc:
            warnings.append(f"AI polish unavailable ({exc}); used the offline template instead.")
    draft = polish_offline(rough, title_hint)
    if not draft.title:
        warnings.append("A job title could not be worked out from your notes. Please type one in the title box before finalising.")
    return draft, "offline-template", warnings
