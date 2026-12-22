import json
from types import SimpleNamespace

import pytest

from app.services.embeddings import HashingEmbedder
from app.services.llm import FALLBACK_BETA, LLMClient, LLMError, LLMRefusal
from app.services.rag import RetrievedChunk, chunk_text, format_context


def test_chunk_text_respects_size_and_keeps_all_text():
    text = "\n\n".join(f"Paragraph {i} " + "word " * 60 for i in range(10))
    chunks = chunk_text(text, max_chars=500, overlap=50)
    assert len(chunks) > 1
    assert all(len(c) <= 600 for c in chunks)
    for i in range(10):
        assert any(f"Paragraph {i} " in c for c in chunks)


def test_chunk_text_splits_huge_paragraph():
    chunks = chunk_text("x" * 3000, max_chars=1000, overlap=100)
    assert all(len(c) <= 1000 for c in chunks)


async def test_hashing_embedder_similarity():
    e = HashingEmbedder(256)
    a, b, c = await e.embed_documents(["reset my password", "how to reset password", "shipping to france"])
    dot = lambda x, y: sum(i * j for i, j in zip(x, y))
    assert abs(dot(a, a) - 1.0) < 1e-6
    assert dot(a, b) > dot(a, c)


def test_format_context():
    assert "No relevant" in format_context([])
    ctx = format_context([RetrievedChunk(1, 2, "Refunds", "30 days", 0.9)])
    assert 'id="0"' in ctx and "30 days" in ctx


class FakeMessages:
    def __init__(self, response):
        self.response, self.kwargs = response, None

    async def create(self, **kwargs):
        self.kwargs = kwargs
        return self.response


def fake_client(response):
    msgs = FakeMessages(response)
    return SimpleNamespace(messages=msgs, beta=SimpleNamespace(messages=msgs)), msgs


def resp(stop_reason="end_turn", text=None):
    content = [SimpleNamespace(type="thinking", thinking="")]
    if text is not None:
        content.append(SimpleNamespace(type="text", text=text))
    return SimpleNamespace(stop_reason=stop_reason, stop_details=None, content=content)


async def test_llm_parses_json_and_sends_fallback():
    client, msgs = fake_client(resp(text=json.dumps({"ok": True})))
    llm = LLMClient(client=client, model="claude-opus-5-5", enable_fallback=True)
    out = await llm.json_completion(system="s", messages=[{"role": "user", "content": "hi"}], schema={}, effort="low")
    assert out == {"ok": True}
    assert msgs.kwargs["betas"] == [FALLBACK_BETA]
    assert msgs.kwargs["fallbacks"] == "default"
    assert msgs.kwargs["output_config"]["effort"] == "low"


async def test_llm_raises_on_refusal_and_truncation():
    client, _ = fake_client(resp(stop_reason="refusal"))
    with pytest.raises(LLMRefusal):
        await LLMClient(client=client, model="m", enable_fallback=False).json_completion(
            system="s", messages=[], schema={}
        )
    client, _ = fake_client(resp(stop_reason="max_tokens", text="{"))
    with pytest.raises(LLMError):
        await LLMClient(client=client, model="m", enable_fallback=False).json_completion(
            system="s", messages=[], schema={}
        )
