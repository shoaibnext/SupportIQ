"""Offline evaluation of the SupportIQ RAG pipeline.

Measures retrieval quality (hit rate, MRR) and answer quality (token-overlap
F1) against a ground-truth dataset. Works with any provider; answer metrics
are most meaningful with a real LLM.
"""

from app.evaluation.dataset import EvalCase
from app.evaluation.metrics import compute_metrics
from app.evaluation.runner import EvaluationReport, Evaluator

__all__ = ["EvalCase", "EvaluationReport", "Evaluator", "compute_metrics"]
