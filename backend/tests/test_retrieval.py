import pytest
from app.ai.llm import Message
from app.ai.prompts import build_rag_messages
from app.db import SessionLocal
from app.ingestion.pipeline import IngestionPipeline
from app.services.retrieval import Retriever

from tests.pdf_utils import make_minimal_pdf

REFUND_TEXT = "Customers may request a full refund within 30 days of purchase."
SHIPPING_TEXT = "Standard shipping takes 3 to 5 business days."


def test_build_rag_messages_injects_context_and_history():
    chunks = [
        type("C", (), {"page_number": 2, "content": "refund within 30 days"})(),
    ]
    messages = build_rag_messages(
        "What is the refund policy?",
        [Message(role="assistant", content="previous answer")],
        chunks,
    )

    assert messages[0].role == "system"
    assert "[1]" in messages[0].content
    assert "refund within 30 days" in messages[0].content
    assert messages[1] == Message(role="assistant", content="previous answer")
    assert messages[-1] == Message(role="user", content="What is the refund policy?")


@pytest.mark.asyncio
async def test_retriever_returns_relevant_chunks():
    async with SessionLocal() as session:
        result = await IngestionPipeline(session).ingest_pdf(
            data=make_minimal_pdf([REFUND_TEXT, SHIPPING_TEXT]),
            filename="policies.pdf",
            title="Policies",
        )

        try:
            hits = await Retriever(session).retrieve("refund", top_k=3)
            assert hits
            top = max(hits, key=lambda h: h.score)
            assert "refund" in top.content.lower()

            hits_shipping = await Retriever(session).retrieve("shipping time", top_k=3)
            top_ship = max(hits_shipping, key=lambda h: h.score)
            assert "shipping" in top_ship.content.lower()
        finally:
            from app.models.document import Document
            from sqlalchemy import delete

            await session.execute(delete(Document).where(Document.id == result.document_id))
            await session.commit()


@pytest.mark.asyncio
async def test_retriever_rejects_non_positive_top_k():
    from app.ai.embedding import MockEmbeddingProvider

    class FakeSession:
        async def execute(self, stmt):
            raise AssertionError("should not execute SQL")

    retriever = Retriever(FakeSession(), embedder=MockEmbeddingProvider(), default_top_k=5)
    assert await retriever.retrieve("anything", top_k=0) == []
