import json
from types import SimpleNamespace

import pytest
from google.genai import errors

from app.services.llm import LLMError, LLMRefusal
from app.services.llm_gemini import GeminiLLMClient, _strip_additional_properties, to_gemini_contents


class FakeModels:
    def __init__(self, responses):
        self.responses, self.calls = list(responses), []

    async def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def client(*responses):
    models = FakeModels(responses)
    return SimpleNamespace(aio=SimpleNamespace(models=models)), models


def resp(text=None, finish="STOP", block=None):
    return SimpleNamespace(
        text=text,
        prompt_feedback=SimpleNamespace(block_reason=block) if block else None,
        candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name=finish))],
    )


def test_contents_mapping():
    out = to_gemini_contents([{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello"}])
    assert [c["role"] for c in out] == ["user", "model"]
    assert out[1]["parts"][0]["text"] == "hello"


def test_strip_additional_properties():
    schema = {"type": "object", "additionalProperties": False,
              "properties": {"a": {"type": "object", "additionalProperties": False}}}
    assert "additionalProperties" not in json.dumps(_strip_additional_properties(schema))


async def test_json_completion_parses_and_sends_schema():
    c, models = client(resp(text='{"ok": true}'))
    llm = GeminiLLMClient(client=c, model="gemini-test")
    out = await llm.json_completion(system="sys", messages=[{"role": "user", "content": "hi"}],
                                    schema={"type": "object", "additionalProperties": False})
    assert out == {"ok": True}
    cfg = models.calls[0]["config"]
    assert cfg["system_instruction"] == "sys"
    assert cfg["response_mime_type"] == "application/json"
    assert "additionalProperties" not in cfg["response_json_schema"]


async def test_safety_block_is_refusal():
    c, _ = client(resp(finish="SAFETY"))
    with pytest.raises(LLMRefusal):
        await GeminiLLMClient(client=c, model="m").json_completion(system="s", messages=[], schema={})


async def test_rate_limit_retries_then_succeeds(monkeypatch):
    async def no_sleep(_):
        return None
    monkeypatch.setattr("app.services.llm_gemini.asyncio.sleep", no_sleep)
    rate_limited = errors.ClientError(429, {"error": {"code": 429, "message": "quota", "status": "RESOURCE_EXHAUSTED"}})
    c, models = client(rate_limited, resp(text='{"x": 1}'))
    out = await GeminiLLMClient(client=c, model="m").json_completion(system="s", messages=[], schema={})
    assert out == {"x": 1} and len(models.calls) == 2


async def test_overloaded_503_is_retried(monkeypatch):
    async def no_sleep(_):
        return None
    monkeypatch.setattr("app.services.llm_gemini.asyncio.sleep", no_sleep)
    overloaded = errors.ServerError(503, {"error": {"code": 503, "message": "high demand", "status": "UNAVAILABLE"}})
    c, models = client(overloaded, resp(text='{"x": 2}'))
    assert await GeminiLLMClient(client=c, model="m").json_completion(system="s", messages=[], schema={}) == {"x": 2}
    assert len(models.calls) == 2


async def test_other_client_error_raises_llm_error():
    bad = errors.ClientError(400, {"error": {"code": 400, "message": "bad request", "status": "INVALID_ARGUMENT"}})
    c, _ = client(bad)
    with pytest.raises(LLMError):
        await GeminiLLMClient(client=c, model="m").json_completion(system="s", messages=[], schema={})
