import asyncio

import pytest
from app.ai.llm import _MAX_RETRY_ATTEMPTS, _maybe_retry, _retry_delay_seconds


class QuotaError(Exception):
    code = 429


def test_retry_delay_parses_gemini_429():
    exc = QuotaError("Quota exceeded ... 'retryDelay': '44.800750666s' ... RESOURCE_EXHAUSTED")
    assert _retry_delay_seconds(exc) == 44.800750666


def test_retry_delay_defaults_on_missing_info():
    assert _retry_delay_seconds(Exception("boom")) == 2.0


@pytest.mark.asyncio
async def test_retry_waits_then_allows_continuation(monkeypatch):
    sleeps = []

    async def fake_sleep(delay):
        sleeps.append(delay)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    await _maybe_retry(QuotaError("rate"), 0)
    assert sleeps, "should have slept before retrying"


@pytest.mark.asyncio
async def test_retry_reraises_after_attempts():
    with pytest.raises(QuotaError):
        await _maybe_retry(QuotaError("rate"), _MAX_RETRY_ATTEMPTS - 1)


@pytest.mark.asyncio
async def test_retry_reraises_non_quota_errors():
    with pytest.raises(ValueError):
        await _maybe_retry(ValueError("bad"), 0)
