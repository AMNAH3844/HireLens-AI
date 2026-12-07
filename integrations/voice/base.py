"""Voice providers: turn text into speech (Echo talking) and speech into text (the candidate answering)."""
from typing import Protocol


class VoiceError(Exception):
    """Voice failed (bad key, no credit, network ...). The message is safe to show: it never contains the key."""


class VoiceProvider(Protocol):
    name: str

    def synthesize(self, text: str) -> bytes:
        """MP3 audio of ``text``."""

    def transcribe(self, audio: bytes, filename: str = "speech.wav", mime: str = "audio/wav") -> str:
        """The words spoken in ``audio`` ('' if nothing was heard)."""
