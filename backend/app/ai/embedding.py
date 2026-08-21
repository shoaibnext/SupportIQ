from __future__ import annotations

import hashlib
import math
import random
from abc import ABC, abstractmethod

from app.config import get_settings
from app.runtime import get_active_provider


class EmbeddingProvider(ABC):
    """Abstraction over any embedding backend (Gemini, Ollama, ...).

    Mirrors the LLMProvider design: the rest of the application only depends
    on this interface, so swapping embedding backends is a configuration
    change rather than a code change.
    """

    @abstractmethod
    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of texts, returning one vector per input text."""

    @abstractmethod
    def dimensions(self) -> int:
        """Number of dimensions each returned vector has."""

    @abstractmethod
    def name(self) -> str:
        """Human-readable provider/model identifier for logs and evals."""


class GeminiEmbeddingProvider(EmbeddingProvider):
    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        dimensions: int | None = None,
    ) -> None:
        from google import genai

        settings = get_settings()
        self._client = genai.Client(api_key=api_key or settings.gemini_api_key)
        self._model = model or settings.gemini_embedding_model
        self._dimensions = dimensions or settings.embedding_dimensions

    async def embed(self, texts: list[str]) -> list[list[float]]:
        response = await self._client.aio.models.embed_content(
            model=self._model,
            contents=[t for t in texts if t],
            config={"outputDimensionality": self._dimensions},
        )
        return [list(e.values) for e in response.embeddings]

    def dimensions(self) -> int:
        return self._dimensions

    def name(self) -> str:
        return f"gemini:{self._model}"


class MockEmbeddingProvider(EmbeddingProvider):
    """Deterministic provider for tests and offline development.

    Produces a bag-of-token embedding: each word token contributes a hashed
    pseudo-random vector and the sum is L2-normalized. Documents that share
    vocabulary end up with higher cosine similarity, so retrieval and
    evaluation can be exercised meaningfully without any network or API key.
    """

    def __init__(self, dimensions: int | None = None) -> None:
        settings = get_settings()
        self._dimensions = dimensions or settings.embedding_dimensions

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(t) for t in texts]

    def _embed_one(self, text: str) -> list[float]:
        vector = [0.0] * self._dimensions
        for token in text.lower().split():
            seed = int.from_bytes(hashlib.sha256(token.encode("utf-8")).digest()[:8], "big")
            rng = random.Random(seed)
            for i in range(self._dimensions):
                vector[i] += rng.uniform(-1.0, 1.0)
        norm = math.sqrt(sum(v * v for v in vector)) or 1.0
        return [v / norm for v in vector]

    def dimensions(self) -> int:
        return self._dimensions

    def name(self) -> str:
        return "mock:local"


def get_embedding_provider() -> EmbeddingProvider:
    """Factory: return the embedding provider selected by settings.

    Uses the same LLM_PROVIDER setting as chat generation so a single
    environment variable controls the whole stack.
    """
    provider_name = (get_active_provider() or get_settings().llm_provider).lower()

    if provider_name == "gemini":
        return GeminiEmbeddingProvider()
    if provider_name == "ollama":
        from app.ai.ollama import OllamaEmbeddingProvider

        return OllamaEmbeddingProvider()
    return MockEmbeddingProvider()
