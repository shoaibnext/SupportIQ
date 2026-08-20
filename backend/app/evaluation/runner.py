"""Runs ground-truth cases through the RAG pipeline and reports metrics."""

import time
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.embedding import EmbeddingProvider, get_embedding_provider
from app.ai.llm import LLMProvider, get_llm_provider
from app.ai.prompts import build_rag_messages
from app.evaluation.dataset import EvalCase
from app.evaluation.metrics import MetricsSummary, compute_metrics
from app.services.retrieval import RetrievedChunk, Retriever


@dataclass
class EvaluationReport:
    metrics: MetricsSummary


class Evaluator:
    """Evaluates retrieval and answer quality over a QA dataset."""

    def __init__(
        self,
        session: AsyncSession,
        llm: LLMProvider | None = None,
        embedder: EmbeddingProvider | None = None,
        top_k: int = 5,
    ) -> None:
        self._session = session
        self._llm = llm or get_llm_provider()
        self._embedder = embedder or get_embedding_provider()
        self._top_k = top_k

    async def run(self, cases: list[EvalCase]) -> EvaluationReport:
        retriever = Retriever(self._session, embedder=self._embedder, default_top_k=self._top_k)
        results: list[tuple[str, list[RetrievedChunk], str, str, str, int]] = []

        for case in cases:
            chunks = await retriever.retrieve(case.question, top_k=self._top_k)
            messages = build_rag_messages(case.question, [], chunks)

            start = time.perf_counter()
            answer = await self._llm.generate(messages)
            latency_ms = int((time.perf_counter() - start) * 1000)

            results.append(
                (case.question, chunks, case.gold_source, case.gold_answer, answer, latency_ms)
            )

        return EvaluationReport(metrics=compute_metrics(results))
