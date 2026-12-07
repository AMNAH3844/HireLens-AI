"""No voice: the call stays text-only. Used when VOICE_PROVIDER=mock or the key is missing."""
from integrations.voice.base import VoiceError


class MockVoice:
    name = "mock"

    def synthesize(self, text: str) -> bytes:
        raise VoiceError("Voice is switched off (VOICE_PROVIDER=mock).")

    def transcribe(self, audio: bytes, filename: str = "speech.wav", mime: str = "audio/wav") -> str:
        raise VoiceError("Voice is switched off (VOICE_PROVIDER=mock).")
