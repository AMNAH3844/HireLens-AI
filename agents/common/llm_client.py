"""LLM access for the agents.

Providers
- ``azure``   : Azure OpenAI chat completions over REST (no extra SDK needed).
- ``offline`` : no LLM. Agents use their deterministic rule-based engines.

``build_llm`` never raises for a configuration problem: it returns ``(None, note)``
so the app keeps working in offline mode and can tell the user why.
"""
import json
import re
import time
from typing import Protocol, TypeVar

import requests
from pydantic import BaseModel, ValidationError

from app.core.config import Settings

T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    """The model call failed (network, quota, invalid output ...)."""


class LLMConfigError(LLMError):
    """Credentials / endpoint / deployment are wrong."""


class LLMClient(Protocol):
    model_version: str

    def complete_json(self, *, system: str, user: str, schema: type[T], max_retries: int = 2) -> T: ...


def _extract_json(raw: str) -> dict:
    raw = raw.strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw)
    return json.loads(raw)


def _short_errors(exc: Exception) -> str:
    """Summarise a validation problem WITHOUT echoing any input values (they may contain PII)."""
    if isinstance(exc, ValidationError):
        parts = [f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:4]]
        return "; ".join(parts)
    return "not valid JSON"


class AzureOpenAIClient:
    def __init__(self, endpoint: str, api_key: str, api_version: str, deployment: str, timeout: int = 90):
        self.endpoint = endpoint.rstrip("/")
        self._api_key = api_key
        self.api_version = api_version
        self.deployment = deployment
        self.timeout = timeout
        self.model_version = f"azure-openai:{deployment}"

    def _chat(self, messages: list[dict]) -> str:
        url = f"{self.endpoint}/openai/deployments/{self.deployment}/chat/completions"
        body = {
            "messages": messages,
            "temperature": 0,
            "max_tokens": 3000,
            "response_format": {"type": "json_object"},
        }
        headers = {"api-key": self._api_key, "Content-Type": "application/json"}
        resp = None
        for attempt in range(3):
            try:
                resp = requests.post(
                    url, params={"api-version": self.api_version}, headers=headers, json=body, timeout=self.timeout
                )
            except requests.RequestException as exc:
                raise LLMError(f"Could not reach Azure OpenAI ({type(exc).__name__}). Check your network/endpoint.")
            if resp.status_code == 429 and attempt < 2:  # rate limited: back off and retry
                time.sleep(2 * (attempt + 1))
                continue
            break

        if resp.status_code in (401, 403):
            raise LLMConfigError("Azure OpenAI rejected the API key (HTTP %d). Check AZURE_OPENAI_API_KEY." % resp.status_code)
        if resp.status_code == 404:
            raise LLMConfigError(
                "Azure OpenAI returned 404. Check AZURE_OPENAI_ENDPOINT and CHAT_DEPLOYMENT (it must be the "
                "deployment name, not just the model name)."
            )
        if resp.status_code >= 400:
            raise LLMError(f"Azure OpenAI error HTTP {resp.status_code}: {resp.text[:200]}")

        try:
            choice = resp.json()["choices"][0]
            if choice.get("finish_reason") == "content_filter":
                raise LLMError("Azure content filter blocked this request.")
            return choice["message"]["content"] or ""
        except (KeyError, IndexError, ValueError) as exc:
            raise LLMError(f"Unexpected Azure OpenAI response format ({type(exc).__name__}).")

    def complete_json(self, *, system: str, user: str, schema: type[T], max_retries: int = 2) -> T:
        schema_text = json.dumps(schema.model_json_schema())
        messages = [
            {
                "role": "system",
                "content": system + "\n\nRespond with ONE JSON object matching this JSON Schema exactly:\n" + schema_text,
            },
            {"role": "user", "content": user},
        ]
        for _ in range(max_retries + 1):
            raw = self._chat(messages)
            try:
                return schema.model_validate(_extract_json(raw))
            except (json.JSONDecodeError, ValidationError) as exc:
                messages += [
                    {"role": "assistant", "content": raw},
                    {"role": "user", "content": f"That output was invalid ({_short_errors(exc)}). Return ONLY a corrected JSON object."},
                ]
        raise LLMError("The model did not return valid structured output after retries.")


def build_llm(settings: Settings) -> tuple[LLMClient | None, str]:
    """Return (client or None, human-readable engine note for the UI)."""
    provider = settings.llm_provider
    if provider == "offline":
        return None, "Offline rule-based engine (no AI model)"
    if provider == "azure":
        missing = [
            name
            for name, val in (
                ("AZURE_OPENAI_ENDPOINT", settings.azure_endpoint),
                ("AZURE_OPENAI_API_KEY", settings.azure_api_key),
                ("CHAT_DEPLOYMENT", settings.azure_deployment),
            )
            if not val
        ]
        if missing:
            return None, f"Azure selected but {', '.join(missing)} missing in .env - using offline engine"
        client = AzureOpenAIClient(
            settings.azure_endpoint, settings.azure_api_key, settings.azure_api_version, settings.azure_deployment
        )
        return client, f"Azure OpenAI ({settings.azure_deployment})"
    return None, f"Unknown LLM_PROVIDER '{provider}' - using offline engine"
