import pytest
from app.db import SessionLocal
from app.evaluation.dataset import DEFAULT_EVAL_CASES
from app.evaluation.metrics import _token_f1, compute_metrics
from app.evaluation.runner import Evaluator
from app.ingestion.pipeline import IngestionPipeline

from tests.pdf_utils import make_minimal_pdf

DOC_TEXT = [
    "Customers may request a refund within 30 days of purchase.",
    "Standard shipping takes 3 to 5 business days.",
    "Keep the warranty card with your receipt to file a claim.",
]


def test_token_f1_matches_overlap():
    assert _token_f1("refund within 30 days", "refund within 30 days") == 1.0
    assert _token_f1("hello world", "something else") == 0.0
    assert 0.0 < _token_f1("a b c", "a b d") < 1.0


def test_compute_metrics_hit_rank_and_averages():
    from app.services.retrieval import RetrievedChunk

    chunk_a = RetrievedChunk("c1", "d1", "refund within 30 days of purchase", 1, 0.9)
    chunk_b = RetrievedChunk("c2", "d1", "unrelated shipping info", 2, 0.7)

    results = [
        (
            "q1",
            [chunk_a, chunk_b],
            "refund within 30 days of purchase",
            "refund within 30 days",
            "refund within 30 days",
            100,
        ),
        (
            "q2",
            [chunk_b, chunk_a],
            "refund within 30 days of purchase",
            "refund within 30 days",
            "refund within 30 days",
            200,
        ),
    ]
    summary = compute_metrics(results)

    assert summary.cases == 2
    assert summary.hit_rate == 1.0
    assert summary.mrr == (1.0 + 0.5) / 2
    assert summary.detail[0].rank == 1
    assert summary.detail[1].rank == 2


@pytest.mark.asyncio
async def test_evaluator_full_run_hits_dataset():
    from app.models.document import Document
    from sqlalchemy import delete

    async with SessionLocal() as session:
        ingested = []
        for title, sentence in [
            ("Refund Policy", DOC_TEXT[0]),
            ("Shipping Policy", DOC_TEXT[1]),
            ("Warranty Policy", DOC_TEXT[2]),
        ]:
            result = await IngestionPipeline(session).ingest_pdf(
                data=make_minimal_pdf([sentence] * 40),
                filename=f"{title.lower().replace(' ', '-')}.pdf",
                title=title,
            )
            ingested.append(result.document_id)

        try:
            report = await Evaluator(session, top_k=5).run(DEFAULT_EVAL_CASES)
            assert report.metrics.cases == len(DEFAULT_EVAL_CASES)
            assert report.metrics.hit_rate >= 0.66, f"hit rate too low: {report.metrics.hit_rate}"
            assert report.metrics.mrr >= 0.3
            assert report.metrics.avg_latency_ms >= 0
        finally:
            for doc_id in ingested:
                await session.execute(delete(Document).where(Document.id == doc_id))
            await session.commit()
