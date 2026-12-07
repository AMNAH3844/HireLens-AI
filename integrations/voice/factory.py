from app.core.config import Settings
from integrations.voice.base import VoiceProvider
from integrations.voice.elevenlabs_voice import ElevenLabsVoice


def build_voice(settings: Settings) -> tuple[VoiceProvider | None, str]:
    """Return (voice or None, note for the UI). None means the call stays text-only."""
    provider = settings.voice_provider
    if provider in ("", "mock", "off", "none"):
        return None, "Voice is off (text only). Set VOICE_PROVIDER=elevenlabs in .env to turn it on."
    if provider == "elevenlabs":
        if not settings.elevenlabs_api_key:
            return None, "VOICE_PROVIDER=elevenlabs but ELEVENLABS_API_KEY is empty in .env."
        return (ElevenLabsVoice(settings.elevenlabs_api_key, settings.elevenlabs_voice_id, settings.elevenlabs_tts_model,
                                settings.elevenlabs_stt_model, settings.elevenlabs_language),
                "ElevenLabs voice")
    return None, f"Unknown VOICE_PROVIDER '{provider}'. Voice is off."
