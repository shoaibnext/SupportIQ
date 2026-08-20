"""Retrieval and answer-quality metrics for evaluation runs."""

import re
from dataclasses import dataclass

from app.services.retrieval import RetrievedChunk

_TOKEN_RE = re.compile(r"[a-z0-9']+")


@dataclass(frozen=True)
class CaseMetrics:
    question: str
    hit: bool
    rank: int
    top_score: float
    answer_f1: float
    latency_ms: int


@dataclass(frozen=True)
class MetricsSummary:
    cases: int
    hit_rate: float
    mrr: float
    avg_answer_f1: float
    avg_top_score: float
    avg_latency_ms: float
    detail: list[CaseMetrics]


def _tokenize(text: str) -> set[str]:
    return set(_TOKEN_RE.findall(text.lower()))


def _token_f1(generated: str, gold: str) -> float:
    gen, ref = _tokenize(generated), _tokenize(gold)
    if not gen or not ref:
        return 0.0
    overlap = gen & ref
    if not overlap:
        return 0.0
    precision = len(overlap) / len(gen)
    recall = len(overlap) / len(ref)
    return 2 * precision * recall / (precision + recall)


def compute_metrics(
    cases: list[tuple[str, list[RetrievedChunk], str, str, str, int]],
) -> MetricsSummary:
    """Summarize per-case results.

    Each tuple is (question, retrieved_chunks, gold_source, gold_answer,
    answer, latency_ms). Retrieval scoring uses gold_source; answer quality
    compares the generated answer to gold_answer.
    """
    detailed: list[CaseMetrics] = []
    for question, chunks, gold_source, gold_answer, answer, latency_ms in cases:
        hit_rank = _hit_rank(chunks, gold_source)
        detailed.append(
            CaseMetrics(
                question=question,
                hit=hit_rank is not None,
                rank=hit_rank or 0,
                top_score=chunks[0].score if chunks else 0.0,
                answer_f1=_token_f1(answer, gold_answer),
                latency_ms=latency_ms,
            )
        )

    n = len(detailed) or 1
    return MetricsSummary(
        cases=len(detailed),
        hit_rate=sum(1 for d in detailed if d.hit) / n,
        mrr=sum(1.0 / d.rank for d in detailed if d.hit and d.rank > 0) / n,
        avg_answer_f1=sum(d.answer_f1 for d in detailed) / n,
        avg_top_score=sum(d.top_score for d in detailed) / n,
        avg_latency_ms=sum(d.latency_ms for d in detailed) / n,
        detail=detailed,
    )


def _hit_rank(chunks: list[RetrievedChunk], gold_source: str) -> int | None:
    """Rank (1-based) of the first retrieved chunk containing the gold source."""
    gold_tokens = _tokenize(gold_source)
    for i, chunk in enumerate(chunks, start=1):
        chunk_tokens = _tokenize(chunk.content)
        if gold_tokens <= chunk_tokens:
            return i
    return None
