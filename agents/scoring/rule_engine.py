"""Deterministic, free, offline scoring engine.

It really reads the resume (no canned output): extracts a profile, finds evidence lines for each
required skill and judges *how* the skill appears. A skill only named in a comma-separated list counts
as partial; a skill used in a descriptive sentence counts as full. Repetition is never rewarded.
"""
import re
from datetime import date

from agents.scoring.skills import find_skills_in_text, skill_regex
from app.schemas.evaluation import CandidateProfile, CriterionResult, ScoutLLMOutput
from app.schemas.requisition import RequisitionSpec

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?<![\w])\+?\(?\d[\d\s().-]{7,}\d(?![\w])")
URL_RE = re.compile(r"https?://|www\.|linkedin\.com|github\.com", re.I)

SECTION_NAMES = {
    "experience": ["experience", "work experience", "professional experience", "employment", "employment history",
                   "work history", "career history"],
    "projects": ["projects", "personal projects", "academic projects", "key projects", "selected projects",
                 "client-based projects", "client based projects", "client projects", "freelance projects"],
    "education": ["education", "academic background", "qualifications", "academics"],
    "skills": ["skills", "technical skills", "core skills", "key skills", "skills & tools", "tools & technologies"],
    "certifications": ["certifications", "certificates", "licenses", "courses", "training"],
    "summary": ["summary", "profile", "professional summary", "objective", "about me", "about", "introduction"],
    "contact": ["contact", "contact details", "contact information"],
}
_HEADING_LOOKUP = {name: sec for sec, names in SECTION_NAMES.items() for name in names}

TITLE_WORDS = re.compile(
    r"\b(engineer|developer|analyst|manager|designer|scientist|consultant|intern|specialist|architect|lead|"
    r"administrator|officer|coordinator|executive|recruiter|accountant|programmer)\b", re.I)
DEGREE_RE = re.compile(
    r"\b(bachelors?|bachelor's|masters?|master's|b\.?sc|m\.?sc|b\.?tech|m\.?tech|bba|mba|bca|mca|b\.?com|m\.?com|"
    r"bs|b\.s\.|m\.s\.|bscs|mscs|bse|ph\.?d|doctorate|associate degree|diploma)\b", re.I)
CERT_RE = re.compile(r"\b(certified|certification|certificate)\b", re.I)
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}
RANGE_RE = re.compile(
    r"(?:(?P<sm>jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+)?(?P<sy>(?:19|20)\d{2})\s*"
    r"(?:-|–|—|to)\s*(?:(?P<em>jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+)?"
    r"(?P<ey>(?:19|20)\d{2}|present|current|now|ongoing)", re.I)
STATED_YEARS_RE = re.compile(
    r"(\d{1,2}(?:\.\d)?)\s*\+?\s*(?:years?|yrs?)\s+(?:of\s+)?(?:(?:professional|relevant|total|work|industry|hands-on)\s+)*experience",
    re.I)
EDU_CONTEXT_RE = re.compile(
    r"\b(universit\w*|college|school|bachelor\w*|master\w*|b\.?sc|bscs|intermediate|matric\w*|gpa|cgpa|degree|diploma)\b", re.I)
ADDRESS_RE = re.compile(
    r"((?:[A-Z][a-z]+\s+){1,3}(?:Road|Rd|Street|St|Avenue|Ave|Lane|Block|Town|Colony|Sector|Chowk|Society)\b"
    r"(?:\s*,\s*[A-Z][a-z]+){0,2})")
BASELINE_YEARS = 3.0  # used only when the requisition states no minimum experience


# ---------------------------------------------------------------- helpers
def _lines(text: str) -> list[str]:
    return [l.strip() for l in text.splitlines() if l.strip()]


def _squash(s: str) -> str:
    return re.sub(r"[^a-z]", "", s.lower())


_SQUASHED_HEADINGS = {_squash(n): sec for n, sec in _HEADING_LOOKUP.items()}
_HEADING_TOKENS = sorted({_squash(n) for n in _HEADING_LOOKUP}, key=len, reverse=True)


def _heading_parts(line: str) -> list[str]:
    """Section keys when the WHOLE line is one heading ('Experience') or several run together by a
    two-column layout ('PROFESSIONAL EXPERIENCE EDUCATION'). Garbled spacing ('Cert i f i cat i ons') is tolerated."""
    if len(line) > 60:
        return []
    rest, out = _squash(line), []
    while rest:
        for tok in _HEADING_TOKENS:
            if rest.startswith(tok):
                out.append(_SQUASHED_HEADINGS[tok])
                rest = rest[len(tok):]
                break
        else:
            return []
    return out


def _leading_caps_heading(line: str) -> tuple[list[str], str]:
    """'CLIENT-BASED PROJECTS WordPress And Freelancing' -> (['projects'], 'WordPress And Freelancing')."""
    words = line.split()
    for n in range(min(4, len(words) - 1), 0, -1):
        head = " ".join(words[:n])
        if head.isupper() and len(head) >= 5:
            parts = _heading_parts(head)
            if parts:
                return parts, " ".join(words[n:])
    return [], line


def split_sections(text: str) -> dict[str, list[str]]:
    """Group lines by heading. When a two-column layout runs headings together the lines that follow are
    filed under each of those sections (the layout makes it impossible to tell them apart)."""
    sections: dict[str, list[str]] = {"_top": []}
    current = ["_top"]
    for line in _lines(text):
        parts = _heading_parts(line.strip(":-_*#• "))
        remainder = None
        if not parts:
            parts, rest = _leading_caps_heading(line)
            remainder = rest if parts else None
        if parts:
            if remainder:
                for key in current:
                    sections.setdefault(key, []).append(remainder)
            current = list(dict.fromkeys(parts))
            for key in current:
                sections.setdefault(key, [])
            continue
        for key in current:
            sections.setdefault(key, []).append(line)
    return sections


FUNCTION_WORDS = frozenset(
    "a an the and or for with using in on of to by from as at into across through during while that this its their "
    "our was were is are be been has have had".split())


def _is_list_line(line: str) -> bool:
    """A keyword list: very short, or many separators with (almost) no sentence glue words.
    'Collected, cleaned, processed, and analyzed datasets for models' is prose even though it has 3 commas."""
    words = re.findall(r"[A-Za-z']+", line.lower())
    if len(line.split()) < 5:
        return True
    separators = len(re.findall(r"[,|;•/]", line))
    glue = sum(1 for w in words if w in FUNCTION_WORDS)
    return separators >= 3 and glue <= 1


def _is_descriptive(line: str) -> bool:
    """Prose describing work: enough words, not a keyword dump, not a comma list, not one word repeated."""
    words = re.findall(r"[A-Za-z0-9+#.]+", line)
    if len(words) < 6 or _is_list_line(line):
        return False
    if len({w.lower() for w in words}) / len(words) < 0.7:
        return False
    return sum(1 for w in words if w[0].islower()) >= 2


def _trim(line: str, n: int = 220) -> str:
    line = re.sub(r"\s+", " ", line).strip(" -•*•")
    return line if len(line) <= n else line[: n - 1].rstrip() + "…"


def _months_between(sy, sm, ey, em) -> int:
    return max(0, (ey * 12 + em) - (sy * 12 + sm))


def estimate_years(sections: dict[str, list[str]], full_text: str) -> tuple[float | None, list[str]]:
    """Stated 'N years of experience' wins; otherwise merge dated ranges inside experience sections."""
    stated = [float(m.group(1)) for m in STATED_YEARS_RE.finditer(full_text)]
    if stated:
        line = next((l for l in _lines(full_text) if STATED_YEARS_RE.search(l)), "")
        return max(stated), ([_trim(line)] if line else [])

    scope = sections.get("experience")
    if not scope:  # no heading found: use all lines that don't look like education
        scope = [l for l in _lines(full_text) if not DEGREE_RE.search(l) and "universit" not in l.lower() and "college" not in l.lower()]
    today = date.today()
    spans, evidence = [], []
    for i, line in enumerate(scope):
        # a date range next to a school/degree is study, not work (two-column PDFs put them on separate lines)
        context = " ".join(scope[max(0, i - 1): i + 2])
        if EDU_CONTEXT_RE.search(context):
            continue
        for m in RANGE_RE.finditer(line):
            sy = int(m["sy"])
            sm = MONTHS.get((m["sm"] or "").lower()[:3], 6)
            end = m["ey"].lower()
            if end.isdigit():
                ey, em = int(end), MONTHS.get((m["em"] or "").lower()[:3], 6)
            else:
                ey, em = today.year, today.month
            if ey < sy or sy < 1970 or ey > today.year:
                continue
            spans.append((sy * 12 + sm, ey * 12 + em))
            evidence.append(_trim(line))
    if not spans:
        return None, []
    spans.sort()
    merged = [list(spans[0])]
    for s, e in spans[1:]:
        if s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    months = sum(e - s for s, e in merged)
    return round(months / 12, 1), evidence[:3]


# ---------------------------------------------------------------- profile
def extract_profile(text: str) -> CandidateProfile:
    lines = _lines(text)
    sections = split_sections(text)

    m_email = EMAIL_RE.search(text)
    email = m_email.group(0) if m_email else None
    phone = None
    for m in PHONE_RE.finditer(text):
        digits = re.sub(r"\D", "", m[0])
        if 9 <= len(digits) <= 15 and not re.fullmatch(r"(?:19|20)\d{2}\D*(?:19|20)\d{2}", m[0].strip()):
            phone = re.sub(r"\s+", " ", m[0]).strip()
            break

    name = None
    for line in lines[:6]:
        if EMAIL_RE.search(line) or PHONE_RE.search(line) or URL_RE.search(line) or re.search(r"\d", line):
            continue
        # 'AMNA ARIF, Full-stack web developer | UI/UX Designer': the name is the part before the first separator
        first = re.split(r"\s*[,|•–—]\s*|\s+-\s+", line)[0].strip()
        if _heading_parts(first) or first.lower() in ("resume", "curriculum vitae", "cv"):
            continue
        words = first.split()
        if 2 <= len(words) <= 4 and len(first) <= 40 and all(w[0].isalpha() for w in words) and not TITLE_WORDS.search(first):
            name = first.title() if first.isupper() else first
            break

    address = None
    for line in lines[:25]:
        m = re.match(r"(?:address|location|city)\s*[:\-]\s*(.+)", line, re.I)
        if m:
            address = _trim(m.group(1), 120)
            break
    if not address:  # 'I Iqbal Airport Road, Lahore' sitting inside a merged line
        for line in lines[:25]:
            m = ADDRESS_RE.search(line)
            if m:
                address = _trim(m.group(1), 120)
                break

    title = None
    for line in lines[:8]:
        if line == name or EMAIL_RE.search(line) or PHONE_RE.search(line):
            continue
        if TITLE_WORDS.search(line) and len(line) <= 60 and len(line.split()) <= 7:
            title = line
            break

    years, _ = estimate_years(sections, text)
    skills = find_skills_in_text(text)

    def _edu_ok(l: str) -> bool:  # a degree line, not a sentence from the summary
        return bool(DEGREE_RE.search(l)) and len(l) < 100 and not re.match(r"I\s", l)

    edu = [_trim(l, 120) for l in sections.get("education", []) if _edu_ok(l)][:3]
    if not edu:
        edu = [_trim(l, 120) for l in lines if _edu_ok(l)][:3]
    certs = [_trim(l, 120) for l in lines if CERT_RE.search(l)][:5]
    certs = list(dict.fromkeys(certs + [_trim(l, 120) for l in sections.get("certifications", [])][:5]))[:5]

    return CandidateProfile(
        full_name=name, email=email, phone=phone, address=address, current_title=title,
        total_years_experience=years, skills=skills, education=edu, certifications=certs,
    )


# ---------------------------------------------------------------- scoring
def _stack_lines(sections: dict[str, list[str]]) -> set[str]:
    """'Developed using React, Node.js, Express.js, MySQL, and REST APIs.' - a tech-stack sentence inside a
    work/project section is real use of those skills, even though it looks like a short list."""
    out = set()
    for l in sections.get("experience", []) + sections.get("projects", []):
        if l.rstrip().endswith(".") and 3 <= len(find_skills_in_text(l)) <= 8:
            out.add(l)
    return out


def _skill_evidence(skill: str, lines: list[str], sections: dict[str, list[str]]):
    rx = skill_regex(skill)
    hits = [l for l in lines if rx.search(l)]
    if not hits:
        return 0.0, "not_found", []
    stack = _stack_lines(sections)
    strong = [l for l in hits if _is_descriptive(l) or l in stack]
    if strong:
        return 1.0, "found", [_trim(strong[0])]
    return 0.5, "partial", [_trim(hits[0])]


def score_with_rules(spec: RequisitionSpec, text: str) -> ScoutLLMOutput:
    lines = _lines(text)
    sections = split_sections(text)
    profile = extract_profile(text)
    missing: list[str] = []
    criteria: dict[str, CriterionResult] = {}

    # --- required skills
    if spec.required_skills:
        per, evid, notes = [], [], []
        for sk in spec.required_skills:
            val, status, ev = _skill_evidence(sk, lines, sections)
            per.append(val)
            evid += ev
            if status == "not_found":
                missing.append(f"No evidence found for required skill: {sk}")
            elif status == "partial":
                notes.append(f"{sk} only appears in a list (depth unclear)")
                missing.append(f"{sk} is listed but its depth of use is unclear")
        mean = sum(per) / len(per)
        status = "found" if mean >= 0.85 else "partial" if mean > 0 else "not_found"
        found_n = sum(1 for v in per if v > 0)
        reasoning = f"Evidence found for {found_n} of {len(per)} required skills." + (f" Note: {'; '.join(notes)}." if notes else "")
        criteria["required_skills"] = CriterionResult(score=round(mean * 100, 1), status=status, reasoning=reasoning, evidence=evid[:6])
    else:
        criteria["required_skills"] = CriterionResult(score=0, status="uncertain", reasoning="The requisition lists no required skills.")

    # --- experience
    yrs = profile.total_years_experience
    _, ev_lines = estimate_years(sections, text)
    recognised = [k for k in sections if k != "_top"]
    if spec.entry_level:
        criteria["experience"] = CriterionResult(
            score=0, status="uncertain",
            reasoning="The job is open to freshers, so experience is not counted."
                      + (f" (About {yrs:g} years found.)" if yrs else ""))
    elif yrs is None and "experience" not in sections and len(recognised) >= 2:
        # A structured resume (summary / skills / education ...) with no work-experience section at all:
        # the area is covered and nothing is there, so this is "not found", not "unknown".
        criteria["experience"] = CriterionResult(
            score=0, status="not_found",
            reasoning="No work-experience section or dated roles were found (projects and skills only).")
        missing.append("No professional work experience listed (projects/skills only)")
    elif yrs is None:
        criteria["experience"] = CriterionResult(score=0, status="uncertain", reasoning="Years of experience could not be determined from the resume.")
        missing.append("Years of experience unclear (no stated total or dated roles found)")
    else:
        target = spec.min_experience_years or BASELINE_YEARS
        sc = min(100.0, yrs / target * 100)
        basis = f"minimum of {target:g} years" if spec.min_experience_years else f"a {BASELINE_YEARS:g}-year baseline (no minimum set)"
        criteria["experience"] = CriterionResult(
            score=round(sc, 1), status="found" if yrs >= target else "partial",
            reasoning=f"About {yrs:g} years of experience found, compared with {basis}.", evidence=ev_lines)

    # --- projects / work evidence
    wanted = spec.required_skills + spec.preferred_skills
    pool = (sections.get("experience", []) + sections.get("projects", [])) or lines
    stack = _stack_lines(sections)
    descr = [l for l in pool if _is_descriptive(l) or l in stack]
    rels = [l for l in descr if any(skill_regex(s).search(l) for s in wanted)]
    exp_lines = set(sections.get("experience", []))
    if rels:
        n = len(rels)
        n_work = sum(1 for l in rels if l in exp_lines)
        points = n_work * 30.0 + (n - n_work) * 20.0  # paid work counts more than projects
        criteria["projects"] = CriterionResult(
            score=min(100.0, points), status="found" if points >= 80 else "partial",
            reasoning=f"{n} line(s) describe work using job-relevant skills ({n_work} from work experience, {n - n_work} from projects).",
            evidence=[_trim(l) for l in rels[:3]])
    elif len(descr) >= 2:
        criteria["projects"] = CriterionResult(
            score=0, status="not_found",
            reasoning=f"{len(descr)} work/project description line(s) were read; none use the job's skills.")
        missing.append("Work descriptions do not clearly use the job's skills")
    else:
        criteria["projects"] = CriterionResult(score=0, status="uncertain", reasoning="Too little work or project description to judge.")
        missing.append("Work/project descriptions too brief to assess")

    # --- education / certifications (only counted when the job description asks for it)
    edu_lines = profile.education
    if not spec.education_required:
        criteria["education"] = CriterionResult(
            score=0, status="uncertain",
            reasoning="The job description does not ask for a degree, so education is not counted (shown for information only).")
    elif edu_lines:
        criteria["education"] = CriterionResult(score=100, status="found", reasoning="A degree or diploma is listed.", evidence=edu_lines[:2])
    elif profile.certifications:
        criteria["education"] = CriterionResult(score=60, status="partial", reasoning="Certifications found but no degree listed.", evidence=profile.certifications[:2])
    else:
        criteria["education"] = CriterionResult(score=0, status="not_found", reasoning="The job asks for a degree but none was found.")
        missing.append("Education required by the job was not found")

    # --- other: preferred skills
    if spec.preferred_skills:
        vals, ev = [], []
        for sk in spec.preferred_skills:
            val, _st, e = _skill_evidence(sk, lines, sections)
            vals.append(val)
            ev += e
        mean = sum(vals) / len(vals)
        got = sum(1 for v in vals if v > 0)
        criteria["other"] = CriterionResult(
            score=round(mean * 100, 1), status="found" if mean >= 0.85 else "partial" if mean > 0 else "not_found",
            reasoning=f"{got} of {len(spec.preferred_skills)} preferred skills have evidence (listed-only counts half).", evidence=ev[:4])
    else:
        criteria["other"] = CriterionResult(score=0, status="uncertain", reasoning="The requisition lists no preferred skills.")

    # --- repetition warning (never rewarded)
    for sk in wanted:
        n = len(skill_regex(sk).findall(text))
        if n > 10:
            missing.append(f"'{sk}' is repeated {n} times; repetition was not counted as extra evidence")

    strong = [sk for sk in spec.required_skills if _skill_evidence(sk, lines, sections)[1] == "found"]
    gaps = [sk for sk in spec.required_skills if _skill_evidence(sk, lines, sections)[1] == "not_found"]
    bits = []
    if strong:
        bits.append("Strong evidence of " + ", ".join(strong[:4]))
    if gaps:
        bits.append("no evidence found for " + ", ".join(gaps[:4]))
    note = ("; ".join(bits) + ". " if bits else "") + "Recruiter review recommended."
    return ScoutLLMOutput(profile=profile, criteria=criteria, missing_or_unclear=missing, recommendation_note=note[0].upper() + note[1:])
