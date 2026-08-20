import pytest
from app.ai.llm import Message, MockProvider
from app.ai.prompts import build_rag_messages


@pytest.mark.asyncio
async def test_mock_provider_streams_full_text():
    provider = MockProvider()
    pieces = [p async for p in provider.generate_stream([Message(role="user", content="hi")])]
    assert pieces == ["[mock] Received: hi"]


@pytest.mark.asyncio
async def test_mock_stream_with_rag_messages_uses_system_prompt():
    chunks = [type("C", (), {"page_number": 1, "content": "refund within 30 days"})()]
    messages = build_rag_messages("What is the refund policy?", [], chunks)
    assert messages[0].role == "system"
    pieces = [p async for p in MockProvider().generate_stream(messages)]
    assert pieces[0] == "[mock] Received: What is the refund policy?"
