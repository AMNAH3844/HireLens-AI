"""Scout-agent1: scores a resume against a job description and extracts a candidate profile.

* Engine: Azure OpenAI when configured, otherwise (or if the model call fails) the offline rule engine.
* The overall score is ALWAYS computed here from criterion scores and the rubric weights.
* Evidence is verified against the resume text; unverifiable quotes are dropped and the criterion is
  downgraded to 'uncertain' instead of being trusted.
* Contact details the model returns must literally appear in the resume.
"""
import re

from agents.common.base_agent import BaseAgent
from agents.common.llm_client import LLMError
from agents.common.prompt_guard import scan_for_injection
from agents.scoring.prompts import SCORING_SYSTEM, build_scoring_user_prompt
from agents.scoring.rubric import CRITERIA, apply_gates, weighted_total
from agents.scoring.rule_engine import EMAIL_RE, PHONE_RE, score_with_rules
from app.core.config import get_settings
from app.schemas.evaluation import CriterionResult, ScoutLLMOutput, ScoutResult
from app.schemas.requisition import RequisitionSpec

OFFLINE_VERSION = "offline-rules-v1"


_PLACEHOLDER_RE = re.compile(
    r"\[[^\]\n]{0,40}(?:month|year|university|degree|graduation|url|company|your|insert|placeholder|name)[^\]\n]{0,40}\]",
    re.I)


def scan_placeholders(text: str) -> list[str]:
    """Flag template text that was never filled in (e.g. '[Month Year]'): details may be missing or unverified."""
    found = _PLACEHOLDER_RE.findall(text)
    instruction = re.search(r"replace all bracketed placeholders", text, re.I)
    if len(found) >= 2 or instruction:
        sample = ", ".join(dict.fromkeys(f.strip() for f in found[:3]))
        return [f"Resume contains unfilled template placeholders ({sample or 'template instructions'}). "
                "Dates and details may be missing or unverified."]
    return []


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9+#.@ ]+", " ", s.lower())).strip()


def verify_evidence(details: dict[str, CriterionResult], resume_text: str) -> tuple[dict[str, CriterionResult], list[str]]:
    """Keep only quotes that really occur in the resume. Return (details, warnings)."""
    haystack = _norm(resume_text)
    warnings: list[str] = []
    out: dict[str, CriterionResult] = {}
    for key, res in details.items():
        kept = [q for q in res.evidence if _norm(q) and _norm(q) in haystack]
        dropped = len(res.evidence) - len(kept)
        new = res.model_copy(update={"evidence": kept})
        if dropped:
            warnings.append(f"{CRITERIA.get(key, key)}: {dropped} evidence quote(s) could not be found in the resume and were removed.")
        if res.status in ("found", "partial") and res.evidence and not kept:
            new = new.model_copy(update={
                "status": "uncertain",
                "reasoning": (res.reasoning + " (Evidence could not be verified in the resume text.)").strip(),
            })
        out[key] = new
    return out, warnings


def reconcile_profile(profile, resume_text: str):
    """Contact details from the model must appear verbatim in the resume; otherwise fall back to regex."""
    digits_in_text = re.sub(r"\D", "", resume_text)
    updates = {}
    if profile.email and profile.email.lower() not in resume_text.lower():
        m = EMAIL_RE.search(resume_text)
        updates["email"] = m.group(0) if m else None
    if profile.phone:
        d = re.sub(r"\D", "", profile.phone)
        if len(d) < 7 or d not in digits_in_text:
            m = PHONE_RE.search(resume_text)
            updates["phone"] = re.sub(r"\s+", " ", m.group(0)).strip() if m else None
    if not profile.email and (m := EMAIL_RE.search(resume_text)):
        updates["email"] = m.group(0)
    return profile.model_copy(update=updates) if updates else profile


class ScoutAgent(BaseAgent):
    name = "scout-agent1"

    def score(
        self,
        *,
        candidate_id: str,
        spec: RequisitionSpec,
        resume_text: str,
        parse_warnings: list[str] | None = None,
    ) -> ScoutResult:
        warnings = list(parse_warnings or [])
        warnings += scan_for_injection(resume_text)
        warnings += scan_placeholders(resume_text)

        max_chars = get_settings().max_resume_chars
        text = resume_text
        if len(text) > max_chars:
            text = text[:max_chars]
            warnings.append(f"Resume is long; only the first {max_chars} characters were analysed.")

        output: ScoutLLMOutput | None = None
        model_version = OFFLINE_VERSION
        if self.llm is not None:
            try:
                output = self.llm.complete_json(
                    system=SCORING_SYSTEM, user=build_scoring_user_prompt(spec, text), schema=ScoutLLMOutput
                )
                model_version = self.llm.model_version
            except LLMError as exc:
                warnings.append(f"AI scoring was unavailable ({exc}); scored with the offline rule-based engine instead.")
        if output is None:
            output = score_with_rules(spec, text)

        # make sure every criterion exists
        details = dict(output.criteria)
        for key in CRITERIA:
            details.setdefault(key, CriterionResult(score=0, status="uncertain", reasoning="Not assessed."))
        details = {k: details[k] for k in CRITERIA}

        details, ev_warnings = verify_evidence(details, text)
        warnings += ev_warnings
        weights = dict(spec.weights)
        if spec.entry_level:  # open to freshers: experience must neither add to nor take from the score
            weights["experience"] = 0.0
            details["experience"] = details["experience"].model_copy(update={
                "score": 0.0, "status": "uncertain",
                "reasoning": details["experience"].reasoning if "not counted" in (details["experience"].reasoning or "")
                else "The job is open to freshers, so experience is not counted."})
        total, _excluded, total_warnings = weighted_total(details, weights)
        warnings += total_warnings
        total, gate_warnings = apply_gates(total, details, None if spec.entry_level else spec.min_experience_years)
        warnings += gate_warnings
        profile = reconcile_profile(output.profile, text)

        note = output.recommendation_note.strip() or "Recruiter review recommended."
        if "recruiter review" not in note.lower():
            note += " Recruiter review recommended."

        return ScoutResult(
            candidate_id=candidate_id,
            requisition_id=spec.requisition_id,
            overall_score=total,
            criterion_scores={k: round(v.score, 1) for k, v in details.items()},
            criterion_details=details,
            weights_used=weights,
            profile=profile,
            missing_or_unclear_items=output.missing_or_unclear,
            parsing_warnings=warnings,
            recommendation_for_human_review=note,
            model_version=model_version,
        )
