"""Embedding providers.

Claude has no embeddings endpoint, so embeddings come from a separate provider:
- "voyage":  Voyage AI (recommended for production; needs VOYAGE_API_KEY)
- "hashing": deterministic local feature-hashing embedder (no key; for dev and tests)
"""

import hashlib
import math
import re
from typing import Protocol

from app.config import get_settings

_TOKEN_RE = re.compile(r"[a-z0-9]+")


class Embedder(Protocol):
    dim: int

    async def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    async def embed_query(self, text: str) -> list[float]: ...


class HashingEmbedder:
    """Bag-of-words + bigrams hashed into a fixed-size, L2-normalised vector."""

    def __init__(self, dim: int) -> None:
        self.dim = dim

    def _embed(self, text: str) -> list[float]:
        tokens = _TOKEN_RE.findall(text.lower())
        features = tokens + [f"{a}_{b}" for a, b in zip(tokens, tokens[1:])]
        vec = [0.0] * self.dim
        for feat in features:
            digest = hashlib.md5(feat.encode()).digest()
            idx = int.from_bytes(digest[:4], "little") % self.dim
            vec[idx] += 1.0 if digest[4] & 1 else -1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(t) for t in texts]

    async def embed_query(self, text: str) -> list[float]:
        return self._embed(text)


class VoyageEmbedder:
    def __init__(self, model: str, dim: int) -> None:
        import voyageai  # optional dependency: pip install .[voyage]

        self.client = voyageai.AsyncClient()  # reads VOYAGE_API_KEY
        self.model = model
        self.dim = dim

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        result = await self.client.embed(texts, model=self.model, input_type="document")
        return result.embeddings

    async def embed_query(self, text: str) -> list[float]:
        result = await self.client.embed([text], model=self.model, input_type="query")
        return result.embeddings[0]


class GeminiEmbedder:
    BATCH = 100  # max texts per embed request

    def __init__(self, model: str, dim: int) -> None:
        from google import genai  # optional dependency: pip install .[gemini]

        self.client = genai.Client()  # reads GEMINI_API_KEY
        self.model = model
        self.dim = dim

    async def _embed(self, texts: list[str], task_type: str) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), self.BATCH):
            result = await self.client.aio.models.embed_content(
                model=self.model,
                contents=texts[i : i + self.BATCH],
                config={"task_type": task_type, "output_dimensionality": self.dim},
            )
            out.extend(e.values for e in result.embeddings)
        return out

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return await self._embed(texts, "RETRIEVAL_DOCUMENT")

    async def embed_query(self, text: str) -> list[float]:
        return (await self._embed([text], "RETRIEVAL_QUERY"))[0]


def build_embedder() -> Embedder:
    settings = get_settings()
    if settings.embedding_provider == "gemini":
        return GeminiEmbedder(settings.gemini_embedding_model, settings.embedding_dim)
    if settings.embedding_provider == "voyage":
        return VoyageEmbedder(settings.voyage_model, settings.embedding_dim)
    return HashingEmbedder(settings.embedding_dim)
