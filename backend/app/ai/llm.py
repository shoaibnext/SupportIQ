from __future__ import annotations

import asyncio
import re
from abc import ABC, abstractmethod

from pydantic import BaseModel

from app.config import get_settings
from app.runtime import get_active_provider


class Message(BaseModel):
    """A single turn in a chat conversation."""

    role: str  # "system" | "user" | "assistant"
    content: str


# Gemini's free tier is rate-limited per rolling window. On a 429 the API
# includes a `retryDelay`, so we wait it out instead of surfacing an error.
_MAX_RETRY_ATTEMPTS = 5


def _retry_delay_seconds(exc: Exception) -> float:
    """Extract Gemini's suggested retry delay from a 429 response."""
    match = re.search(r"retryDelay':\s*'(\d+(?:\.\d+)?)s'", str(exc))
    return min(float(match.group(1)), 60.0) if match else 2.0


async def _maybe_retry(exc: Exception, attempt: int) -> None:
    """Sleep before retrying a rate-limited call; re-raise when exhausted."""
    if getattr(exc, "code", None) == 429 and attempt < _MAX_RETRY_ATTEMPTS - 1:
        await asyncio.sleep(_retry_delay_seconds(exc))
        return
    raise exc


class LLMProvider(ABC):
    """Abstraction over any LLM backend (Gemini, Ollama, Azure, ...).

    The rest of the application only depends on this interface, so swapping
    providers later requires zero changes to services, APIs, or prompts.
    """

    @abstractmethod
    async def generate(self, messages: list[Message]) -> str:
        """Send a message list, return the assistant's text reply."""

    async def generate_stream(self, messages: list[Message]):
        """Yield the assistant reply as a stream of text pieces.

        Default implementation degrades to a single chunk; providers that
        support token streaming override this for lower latency.
        """
        yield await self.generate(messages)

    @abstractmethod
    def name(self) -> str:
        """Human-readable provider/model identifier for logs and evals."""


class GeminiProvider(LLMProvider):
    def __init__(self, api_key: str | None = None, model: str | None = None) -> None:
        from google import genai

        settings = get_settings()
        self._client = genai.Client(api_key=api_key or settings.gemini_api_key)
        self._model = model or settings.gemini_model

    async def generate(self, messages: list[Message]) -> str:
        for attempt in range(_MAX_RETRY_ATTEMPTS):
            try:
                response = await self._client.aio.models.generate_content(
                    model=self._model,
                    contents=self._contents(messages),
                    config=self._config(messages),
                )
                return response.text or ""
            except Exception as exc:  # noqa: BLE001 - SDK raises a mix of types; retry wrapper decides
                await _maybe_retry(exc, attempt)

    async def generate_stream(self, messages: list[Message]):
        for attempt in range(_MAX_RETRY_ATTEMPTS):
            try:
                stream = await self._client.aio.models.generate_content_stream(
                    model=self._model,
                    contents=self._contents(messages),
                    config=self._config(messages),
                )
                async for chunk in stream:
                    if chunk.text:
                        yield chunk.text
                return
            except Exception as exc:  # noqa: BLE001 - SDK raises a mix of types; retry wrapper decides
                await _maybe_retry(exc, attempt)

    def _contents(self, messages: list[Message]) -> list[dict]:
        return [
            {
                "role": "model" if m.role == "assistant" else "user",
                "parts": [{"text": m.content}],
            }
            for m in messages
            if m.role != "system"
        ]

    def _config(self, messages: list[Message]) -> dict:
        system_parts = [m.content for m in messages if m.role == "system"]
        return {"system_instruction": "\n\n".join(system_parts) or None}

    def name(self) -> str:
        return f"gemini:{self._model}"


class MockProvider(LLMProvider):
    """Deterministic provider for tests and offline development.

    Never calls a network; lets you run the whole stack without a key.
    """

    async def generate(self, messages: list[Message]) -> str:
        last_user = [m for m in messages if m.role == "user"]
        prompt = last_user[-1].content if last_user else ""
        return f"[mock] Received: {prompt}"

    def name(self) -> str:
        return "mock:local"


def get_llm_provider() -> LLMProvider:
    """Factory: return the provider selected by settings.LLM_PROVIDER.

    Providers are interchangeable through the LLMProvider interface, so the
    rest of the app never needs to know which backend is in use.
    """
    provider_name = (get_active_provider() or get_settings().llm_provider).lower()

    if provider_name == "gemini":
        return GeminiProvider()
    if provider_name == "ollama":
        from app.ai.ollama import OllamaProvider

        return OllamaProvider()
    return MockProvider()
