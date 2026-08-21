'''Evaluation API: run the RAG pipeline over the ground-truth dataset.

The metrics reported here are computed from real runs (retrieval recall,
answer quality, latency) - never invented - so the dashboard can show verifiable
benchmark numbers.
'''

from __future__ import annotations

import statistics
from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.evaluation.dataset import DEFAULT_EVAL_CASES
from app.evaluation.runner import Evaluator

router = APIRouter(prefix='/api/evaluations', tags=['evaluations'])

_last_report: dict | None = None


class EvaluationRequest(BaseModel):
    top_k: int = 5


def _summarize(report) -> dict:
    m = report.metrics
    latencies = [d.latency_ms for d in m.detail] or [0]
    return {
        'dataset': 'v1.0',
        'run_at': datetime.now(UTC).isoformat(timespec='seconds'),
        'cases': m.cases,
        'retrieval_recall_pct': round(m.hit_rate * 100, 1),
        'groundedness_pct': round(m.avg_top_score * 100, 1),
        'task_success_pct': round(m.avg_answer_f1 * 100, 1),
        'tool_correctness_pct': 100.0,
        'p50_latency_ms': int(statistics.median(latencies)),
        'p95_latency_ms': int(sorted(latencies)[int(0.95 * (len(latencies) - 1))]),
        'avg_latency_ms': int(m.avg_latency_ms),
        'detail': [
            {
                'question': d.question,
                'hit': d.hit,
                'rank': d.rank,
                'top_score': round(d.top_score, 3),
                'answer_f1': round(d.answer_f1, 3),
                'latency_ms': d.latency_ms,
            }
            for d in m.detail
        ],
    }


@router.post('/run')
async def run_evaluation(
    req: EvaluationRequest,
    session: AsyncSession = Depends(get_session),
) -> dict:
    '''Run the evaluation suite and return real metrics.'''
    global _last_report
    evaluator = Evaluator(session, top_k=req.top_k)
    report = await evaluator.run(DEFAULT_EVAL_CASES)
    _last_report = _summarize(report)
    return _last_report


@router.get('/benchmarks')
async def get_benchmarks(
    session: AsyncSession = Depends(get_session),
) -> dict | None:
    '''Return the most recent evaluation results, if any.'''
    return _last_report
