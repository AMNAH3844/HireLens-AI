import json

import pytest
from pydantic import BaseModel

import agents.common.llm_client as mod
from agents.common.llm_client import AzureOpenAIClient, LLMConfigError, LLMError, build_llm
from app.core.config import Settings
from tests.fakes import FakeResponse, chat_payload


class Out(BaseModel):
    score: int


def client():
    return AzureOpenAIClient("https://x.openai.azure.com/", "KEY123", "2025-04-01-preview", "gpt-4o")


def patch_post(monkeypatch, responses):
    calls = []
    seq = iter(responses)

    def fake_post(url, params=None, headers=None, json=None, timeout=None):
        calls.append({"url": url, "params": params, "headers": headers, "body": json})
        return next(seq)

    monkeypatch.setattr(mod.requests, "post", fake_post)
    monkeypatch.setattr(mod.time, "sleep", lambda s: None)
    return calls


def test_success_builds_correct_request(monkeypatch):
    calls = patch_post(monkeypatch, [FakeResponse(200, chat_payload('{"score": 7}'))])
    assert client().complete_json(system="s", user="u", schema=Out).score == 7
    c = calls[0]
    assert c["url"] == "https://x.openai.azure.com/openai/deployments/gpt-4o/chat/completions"
    assert c["params"] == {"api-version": "2025-04-01-preview"} and c["headers"]["api-key"] == "KEY123"
    assert c["body"]["response_format"] == {"type": "json_object"} and c["body"]["temperature"] == 0


def test_invalid_output_is_retried_with_feedback_without_echoing_values(monkeypatch):
    calls = patch_post(monkeypatch, [FakeResponse(200, chat_payload('{"score": "SECRET-PII"}')),
                                      FakeResponse(200, chat_payload('{"score": 3}'))])
    assert client().complete_json(system="s", user="u", schema=Out).score == 3
    feedback = calls[1]["body"]["messages"][-1]["content"]
    assert "invalid" in feedback and "SECRET-PII" not in feedback


def test_gives_up_after_retries(monkeypatch):
    patch_post(monkeypatch, [FakeResponse(200, chat_payload("nope"))] * 3)
    with pytest.raises(LLMError, match="valid structured output"):
        client().complete_json(system="s", user="u", schema=Out)


def test_code_fenced_json_is_accepted(monkeypatch):
    patch_post(monkeypatch, [FakeResponse(200, chat_payload('```json\n{"score": 9}\n```'))])
    assert client().complete_json(system="s", user="u", schema=Out).score == 9


@pytest.mark.parametrize("status,needle", [(401, "API key"), (403, "API key"), (404, "CHAT_DEPLOYMENT")])
def test_config_errors_are_explained(monkeypatch, status, needle):
    patch_post(monkeypatch, [FakeResponse(status, text="denied")])
    with pytest.raises(LLMConfigError, match=needle):
        client().complete_json(system="s", user="u", schema=Out)


def test_rate_limit_is_retried(monkeypatch):
    calls = patch_post(monkeypatch, [FakeResponse(429), FakeResponse(200, chat_payload('{"score": 1}'))])
    assert client().complete_json(system="s", user="u", schema=Out).score == 1 and len(calls) == 2


def test_api_key_never_appears_in_errors(monkeypatch):
    patch_post(monkeypatch, [FakeResponse(500, text="server broke")])
    with pytest.raises(LLMError) as e:
        client().complete_json(system="s", user="u", schema=Out)
    assert "KEY123" not in str(e.value)


def _settings(**kw):
    base = dict(llm_provider="offline", azure_endpoint="", azure_api_key="", azure_api_version="v",
                azure_deployment="gpt-4o", database_url="x", upload_dir=None, max_upload_mb=5,
                max_resume_chars=1000, demo_hr_email="a", demo_hr_password="b")
    base.update(kw)
    return Settings(**base)


def test_build_llm_modes():
    assert build_llm(_settings())[0] is None
    llm, note = build_llm(_settings(llm_provider="azure", azure_endpoint="https://e", azure_api_key="k"))
    assert llm.model_version == "azure-openai:gpt-4o" and "Azure OpenAI" in note
    llm, note = build_llm(_settings(llm_provider="azure"))
    assert llm is None and "AZURE_OPENAI_ENDPOINT" in note and "AZURE_OPENAI_API_KEY" in note
    assert build_llm(_settings(llm_provider="weird"))[0] is None
