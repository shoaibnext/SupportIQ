import pytest
from app.ai.embedding import MockEmbeddingProvider
from app.db import SessionLocal
from app.ingestion.chunker import chunk_text
from app.ingestion.parser import PDFParseError, parse_pdf
from app.ingestion.pipeline import IngestionPipeline
from app.models.document import Document, DocumentChunk
from app.services.documents import DocumentRepository
from sqlalchemy import delete, select

from tests.pdf_utils import make_minimal_pdf


def test_parse_pdf_extracts_page_text():
    data = make_minimal_pdf(["Hello World", "from SupportIQ"])
    pages = parse_pdf(data)
    assert len(pages) == 1
    text, page_number = pages[0]
    assert text == "Hello World from SupportIQ"
    assert page_number == 1


def test_parse_pdf_rejects_invalid_bytes():
    with pytest.raises(PDFParseError):
        parse_pdf(b"not a pdf at all")


def test_chunk_text_keeps_page_numbers():
    chunks = chunk_text([("one two three", 1), ("four five", 2)], max_tokens=2, overlap_tokens=0)
    assert [(c.content, c.page_number) for c in chunks] == [
        ("one two", 1),
        ("three", 1),
        ("four five", 2),
    ]


def test_chunk_text_enforces_overlap_rules():
    with pytest.raises(ValueError):
        chunk_text([("x", 1)], max_tokens=0)
    with pytest.raises(ValueError):
        chunk_text([("x", 1)], max_tokens=10, overlap_tokens=10)


@pytest.mark.asyncio
async def test_mock_embedding_is_deterministic_and_normalized():
    provider = MockEmbeddingProvider()
    a = await provider.embed(["refund policy"])
    b = await provider.embed(["refund policy"])
    c = await provider.embed(["shipping policy"])

    assert a == b
    assert a != c
    assert len(a[0]) == provider.dimensions()
    assert abs(sum(v * v for v in a[0]) - 1.0) < 1e-6


@pytest.mark.asyncio
async def test_pipeline_ingests_pdf_end_to_end():
    async with SessionLocal() as session:
        repo = DocumentRepository(session)
        result = await IngestionPipeline(session).ingest_pdf(
            data=make_minimal_pdf(["This is the refund policy for SupportIQ."] * 40),
            filename="refund-policy-test.pdf",
            title="Refund Policy Test",
        )

        assert result.pages == 1
        assert result.chunks >= 1

        stored = await repo.get_document(result.document_id)
        assert stored is not None
        assert stored.title == "Refund Policy Test"

        rows = (
            (
                await session.execute(
                    select(DocumentChunk)
                    .where(DocumentChunk.document_id == result.document_id)
                    .order_by(DocumentChunk.page_number)
                )
            )
            .scalars()
            .all()
        )
        assert len(rows) == result.chunks
        assert all(r.embedding is not None for r in rows)

        await session.execute(delete(Document).where(Document.id == result.document_id))
        await session.commit()
