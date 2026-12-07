"""ElevenLabs text-to-speech and speech-to-text over plain HTTPS (no SDK needed).

The API key is sent only in the ``xi-api-key`` header and never appears in errors, logs or the UI.
"""
import time

import requests

from integrations.voice.base import VoiceError

BASE_URL = "https://api.elevenlabs.io"
MAX_TTS_CHARS = 600           # Echo's lines are short; this also caps spend
MAX_AUDIO_BYTES = 8 * 1024 * 1024
RETRY_STATUS = {429, 500, 502, 503, 504}


class ElevenLabsVoice:
    name = "elevenlabs"

    def __init__(self, api_key: str, voice_id: str, tts_model: str = "eleven_flash_v2_5",
                 stt_model: str = "scribe_v1", language: str = "", timeout: float = 30.0):
        self._key, self.voice_id = api_key, voice_id
        self.tts_model, self.stt_model, self.language, self.timeout = tts_model, stt_model, language, timeout

    # ---------------------------------------------------------------- plumbing
    def _headers(self, accept: str | None = None) -> dict:
        h = {"xi-api-key": self._key}
        if accept:
            h["Accept"] = accept
        return h

    def _explain(self, status: int) -> str:
        return {
            401: "ElevenLabs did not accept the API key. Check ELEVENLABS_API_KEY in .env.",
            402: "ElevenLabs says this account has no credit or the plan does not allow this.",
            403: "ElevenLabs refused the request. The key may lack permission for this feature or voice.",
            404: "ElevenLabs could not find that voice. Check ELEVENLABS_VOICE_ID in .env.",
            422: "ElevenLabs could not process the request (check the voice id and model names in .env).",
            429: "ElevenLabs is rate-limiting this account. Wait a moment and try again.",
        }.get(status, f"ElevenLabs returned an error (HTTP {status}).")

    def _call(self, fn):
        last = "ElevenLabs could not be reached."
        for attempt in range(2):
            try:
                resp = fn()
            except requests.Timeout:
                last = "ElevenLabs took too long to answer."
            except requests.RequestException:
                last = "ElevenLabs could not be reached. Check your internet connection."
            else:
                if resp.status_code < 400:
                    return resp
                last = self._explain(resp.status_code)
                if resp.status_code not in RETRY_STATUS:
                    break
            if attempt == 0:
                time.sleep(0.8)
        raise VoiceError(last)

    # ---------------------------------------------------------------- Echo speaks
    def synthesize(self, text: str) -> bytes:
        text = " ".join((text or "").split())[:MAX_TTS_CHARS]
        if not text:
            raise VoiceError("There is nothing to say.")
        resp = self._call(lambda: requests.post(
            f"{BASE_URL}/v1/text-to-speech/{self.voice_id}", params={"output_format": "mp3_44100_64"},
            headers=self._headers("audio/mpeg"), json={"text": text, "model_id": self.tts_model}, timeout=self.timeout))
        if not resp.content:
            raise VoiceError("ElevenLabs returned no audio.")
        return resp.content

    # ---------------------------------------------------------------- the candidate speaks
    def transcribe(self, audio: bytes, filename: str = "speech.wav", mime: str = "audio/wav") -> str:
        if not audio:
            raise VoiceError("No audio was recorded.")
        if len(audio) > MAX_AUDIO_BYTES:
            raise VoiceError("That recording is too long. Please answer in a shorter clip.")
        data = {"model_id": self.stt_model}
        if self.language:
            data["language_code"] = self.language
        resp = self._call(lambda: requests.post(
            f"{BASE_URL}/v1/speech-to-text", headers=self._headers(), data=data,
            files={"file": (filename, audio, mime)}, timeout=max(self.timeout, 60.0)))
        try:
            return str(resp.json().get("text", "")).strip()
        except (ValueError, AttributeError):
            raise VoiceError("ElevenLabs returned an answer I could not read.") from None
