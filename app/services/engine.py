"""Builds the scoring engine from settings (Azure when configured, otherwise offline)."""
from agents.common.llm_client import build_llm
from agents.scoring.agent import ScoutAgent
from app.core.config import get_settings


def get_scout() -> tuple[ScoutAgent, str]:
    llm, note = build_llm(get_settings())
    return ScoutAgent(llm), note


def get_echo():
    from agents.screening.agent import EchoAgent

    llm, note = build_llm(get_settings())
    return EchoAgent(llm), note
