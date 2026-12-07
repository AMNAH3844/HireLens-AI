"""Voice (ElevenLabs optional) and the browser component, tested without network or a real microphone."""
from pathlib import Path

import pytest
import requests

from integrations.voice.base import VoiceError
from integrations.voice.elevenlabs_voice import ElevenLabsVoice
from integrations.voice.factory import build_voice


class R:
    def __init__(self, status=200, content=b"MP3DATA", payload=None):
        self.status_code, self.content, self._payload = status, content, payload

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


def make(**kw):
    return ElevenLabsVoice("secret-key", "voice123", **kw)


def test_voice_is_off_without_a_key_or_when_mock():
    from app.core.config import Settings, get_settings
    import dataclasses
    base = get_settings()
    off = dataclasses.replace(base, voice_provider="mock")
    assert build_voice(off)[0] is None
    no_key = dataclasses.replace(base, voice_provider="elevenlabs", elevenlabs_api_key="")
    v, note = build_voice(no_key)
    assert v is None and "empty" in note
    on = dataclasses.replace(base, voice_provider="elevenlabs", elevenlabs_api_key="k")
    assert isinstance(build_voice(on)[0], ElevenLabsVoice) and isinstance(on, Settings)


def test_text_to_speech_request_shape(monkeypatch):
    seen = {}
    monkeypatch.setattr(requests, "post", lambda url, **k: (seen.update(url=url, **k), R())[1])
    assert make().synthesize("Hello   there") == b"MP3DATA"
    assert seen["url"].endswith("/v1/text-to-speech/voice123")
    assert seen["headers"]["xi-api-key"] == "secret-key" and seen["json"]["text"] == "Hello there"


def test_long_text_is_capped(monkeypatch):
    seen = {}
    monkeypatch.setattr(requests, "post", lambda url, **k: (seen.update(k), R())[1])
    make().synthesize("word " * 500)
    assert len(seen["json"]["text"]) <= 600


def test_speech_to_text_returns_the_words(monkeypatch):
    seen = {}
    monkeypatch.setattr(requests, "post", lambda url, **k: (seen.update(url=url, **k), R(payload={"text": " I have two years "}))[1])
    assert make(language="eng").transcribe(b"RIFF....") == "I have two years"
    assert seen["url"].endswith("/v1/speech-to-text") and seen["data"]["language_code"] == "eng" and "file" in seen["files"]


def test_failures_are_explained_and_never_leak_the_key(monkeypatch):
    monkeypatch.setattr("integrations.voice.elevenlabs_voice.time.sleep", lambda s: None)
    monkeypatch.setattr(requests, "post", lambda *a, **k: R(401, content=b"bad secret-key"))
    with pytest.raises(VoiceError) as e:
        make().synthesize("Hello")
    assert "API key" in str(e.value) and "secret-key" not in str(e.value)
    monkeypatch.setattr(requests, "post", lambda *a, **k: (_ for _ in ()).throw(requests.ConnectionError("secret-key")))
    with pytest.raises(VoiceError) as e:
        make().synthesize("Hello")
    assert "secret-key" not in str(e.value) and "could not be reached" in str(e.value)


def test_a_rate_limit_is_retried_once(monkeypatch):
    monkeypatch.setattr("integrations.voice.elevenlabs_voice.time.sleep", lambda s: None)
    replies = iter([R(429), R(200)])
    monkeypatch.setattr(requests, "post", lambda *a, **k: next(replies))
    assert make().synthesize("Hello") == b"MP3DATA"


def test_empty_recordings_are_rejected_without_a_network_call(monkeypatch):
    monkeypatch.setattr(requests, "post", lambda *a, **k: pytest.fail("no network expected"))
    with pytest.raises(VoiceError):
        make().transcribe(b"")


# ------------------------------------------------------------------ the browser component
HTML = Path(__file__).resolve().parents[2] / "ui" / "components" / "echo_voice_frontend" / "index.html"

STUBS = """
window.__log = []; window.__sent = []; window.__ready = false;
window.addEventListener('message', function (e) {
  if (e.data && e.data.isStreamlitMessage) {
    if (e.data.type === 'streamlit:setComponentValue') window.__sent.push(e.data.value);
    if (e.data.type === 'streamlit:componentReady') window.__ready = true;
  }
});
window.__utterances = [];
window.SpeechSynthesisUtterance = function (t) { this.text = t; };
Object.defineProperty(window, 'speechSynthesis', { configurable: true, value: { speak: function (u) { window.__utterances.push(u); }, cancel: function () {}, getVoices: function () { return []; } } });
window.__recogs = [];
var FakeSR = function () {
  var self = this; window.__recogs.push(self);
  this.start = function () { self.started = true; }; this.abort = function () { self.aborted = true; };
};
Object.defineProperty(window, 'webkitSpeechRecognition', { configurable: true, writable: true, value: window.__NO_SR ? undefined : FakeSR });
Object.defineProperty(window, 'SpeechRecognition', { configurable: true, writable: true, value: undefined });
window.Audio = function (src) { window.__audio = src; this.play = function () { return Promise.resolve(); }; };
"""


def _page(play, withspeech=True):
    pw = pytest.importorskip("playwright.sync_api")
    ctx = pw.sync_playwright().start()
    browser = ctx.chromium.launch()
    page = browser.new_page()
    if withspeech:
        page.add_init_script(STUBS)
    else:
        page.add_init_script("window.__NO_SR = true;" + STUBS)
    page.goto(HTML.as_uri())
    try:
        play(page)
    finally:
        browser.close()
        ctx.stop()


def render(page, **kw):
    args = {"session": "s1", "echo_text": "Hello, am I speaking with Sana?", "turn": 1, "active": True, "lang": "en-US", "audio_b64": None}
    args.update(kw)
    page.evaluate("a => window.postMessage({type: 'streamlit:render', args: a}, '*')", args)
    page.wait_for_timeout(60)


def test_component_speaks_then_listens_then_sends_what_was_said():
    def play(page):
        assert page.evaluate("window.__ready")
        render(page)
        assert page.evaluate("window.__utterances.length") == 0          # nothing before the user presses start
        page.click("#main")
        assert page.evaluate("window.__utterances[0].text") == "Hello, am I speaking with Sana?"
        page.evaluate("window.__utterances[0].onend()")                  # Echo finished speaking
        assert page.evaluate("window.__recogs[0].started")               # now it listens
        page.evaluate("""() => { var r = window.__recogs[0];
            r.onresult({resultIndex: 0, results: [Object.assign([{transcript: 'yes this is Sana'}], {isFinal: true})]}); r.onend(); }""")
        sent = page.evaluate("window.__sent")
        assert len(sent) == 1 and sent[0]["text"] == "yes this is Sana" and sent[0]["id"]
        render(page, turn=3, echo_text="Great, thank you. Could you tell me about your experience?")  # Streamlit reran
        assert page.evaluate("window.__utterances[1].text").startswith("Great, thank you")
        render(page, turn=3, echo_text="Great, thank you. Could you tell me about your experience?")  # same turn: not repeated
        assert page.evaluate("window.__utterances.length") == 2
    _page(play)


def test_component_stops_listening_when_the_call_has_ended():
    def play(page):
        render(page, turn=7, active=False, echo_text="Thank you, goodbye!")
        page.click("#main")
        page.evaluate("window.__utterances[0].onend()")
        assert page.evaluate("window.__recogs.length") == 0
        assert "Call ended" in page.inner_text("#status")
    _page(play)


def test_component_uses_elevenlabs_audio_when_given():
    def play(page):
        render(page, audio_b64="QUJD")
        page.click("#main")
        assert page.evaluate("window.__audio") == "data:audio/mpeg;base64,QUJD"
        assert page.evaluate("window.__utterances.length") == 0
    _page(play)


def test_component_explains_when_the_browser_cannot_listen():
    def play(page):
        render(page)
        assert "cannot listen" in page.inner_text("#warn")
        page.click("#main")
        page.evaluate("window.__utterances[0].onend()")
        assert "Type your reply" in page.inner_text("#status")
    _page(play, withspeech=False)
