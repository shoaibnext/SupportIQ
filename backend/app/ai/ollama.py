import json

import httpx

from app.ai.embedding import EmbeddingProvider
from app.ai.llm import LLMProvider, Message
from app.config import get_settings


class OllamaProvider(LLMProvider):
    """Local provider backed by Ollama (https://ollama.com).

    Speaks to the Ollama HTTP API at http://localhost:11434. No cloud
    dependency, no API key — ideal for offline development.
    """

    def __init__(self, base_url: str | None = None, model: str | None = None) -> None:
        settings = get_settings()
        self._base_url = base_url or settings.ollama_base_url
        self._model = model or settings.ollama_model

    async def generate(self, messages: list[Message]) -> str:
        payload = self._payload(messages, stream=False)
        async with httpx.AsyncClient(timeout=120) as client:
            resp = await client.post(f"{self._base_url}/api/chat", json=payload)
            resp.raise_for_status()
            return resp.json().get("message", {}).get("content", "")

    async def generate_stream(self, messages: list[Message]):
        payload = self._payload(messages, stream=True)
        async with (
            httpx.AsyncClient(timeout=120) as client,
            client.stream("POST", f"{self._base_url}/api/chat", json=payload) as resp,
        ):
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if not line:
                    continue
                data = json.loads(line)
                piece = data.get("message", {}).get("content")
                if piece:
                    yield piece

    def _payload(self, messages: list[Message], stream: bool) -> dict:
        return {
            "model": self._model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": stream,
        }

    def name(self) -> str:
        return f"ollama:{self._model}"


class OllamaEmbeddingProvider(EmbeddingProvider):
    """Local embedding provider backed by Ollama.

    Uses the /api/embed endpoint. Falls back to LLM_PROVIDER-independent
    settings; dimension is detected from the first response.
    """

    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        dimensions: int | None = None,
    ) -> None:
        settings = get_settings()
        self._base_url = base_url or settings.ollama_base_url
        self._model = model or settings.ollama_model
        self._dimensions = dimensions or settings.embedding_dimensions

    async def embed(self, texts: list[str]) -> list[list[float]]:
        async with httpx.AsyncClient(timeout=120) as client:
            resp = await client.post(
                f"{self._base_url}/api/embed",
                json={"model": self._model, "input": [t for t in texts if t]},
            )
            resp.raise_for_status()
            return [list(v) for v in resp.json().get("embeddings", [])]

    def dimensions(self) -> int:
        return self._dimensions

    def name(self) -> str:
        return f"ollama:{self._model}"
