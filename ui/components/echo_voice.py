"""Streamlit wrapper for the Echo voice component (frontend in ui/components/echo_voice_frontend/index.html, no build step)."""
from pathlib import Path

import streamlit.components.v1 as components

_FRONTEND = Path(__file__).parent / "echo_voice_frontend"
_component = components.declare_component("echo_voice", path=str(_FRONTEND))

ACCENTS = {"English (US)": "en-US", "English (UK)": "en-GB", "English (India)": "en-IN", "English (Pakistan)": "en-PK"}


def echo_voice(*, key: str, session: str, echo_text: str, turn: int, active: bool, lang: str = "en-US",
               audio_b64: str | None = None) -> dict | None:
    """Speaks Echo's latest message, listens to the candidate, and returns {'id', 'text'} for each thing they said.

    The same value is returned on every rerun until the candidate says something new, so callers must remember the
    last ``id`` they handled."""
    return _component(session=session, echo_text=echo_text, turn=turn, active=active, lang=lang,
                      audio_b64=audio_b64, default=None, key=key)
