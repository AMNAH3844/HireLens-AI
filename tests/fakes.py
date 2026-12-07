"""Test doubles."""


class ScriptedLLM:
    """Returns a canned response (dict) or raises a canned exception. Records calls."""

    model_version = "fake-llm"

    def __init__(self, response):
        self.response = response
        self.calls: list[tuple[str, str]] = []

    def complete_json(self, *, system, user, schema, max_retries=2):
        self.calls.append((system, user))
        if isinstance(self.response, Exception):
            raise self.response
        return schema.model_validate(self.response)


class FakeResponse:
    def __init__(self, status=200, payload=None, text=""):
        self.status_code = status
        self._payload = payload
        self.text = text

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


def chat_payload(content: str, finish="stop"):
    return {"choices": [{"finish_reason": finish, "message": {"content": content}}]}
