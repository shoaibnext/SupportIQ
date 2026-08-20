"""Run the evaluation harness against a ground-truth QA dataset.

Usage:
    python scripts/evaluate.py [--top-k 5] [--cases JSON_FILE]

Prints a metrics summary plus per-case detail. Requires documents to be
ingested first (run the /api/documents/upload endpoint or seed the DB).
"""

import argparse
import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db import SessionLocal
from app.evaluation.dataset import DEFAULT_EVAL_CASES, EvalCase
from app.evaluation.runner import Evaluator


def _load_cases(path: str | None) -> list[EvalCase]:
    if not path:
        return DEFAULT_EVAL_CASES
    with open(path, encoding="utf-8") as fh:
        return [EvalCase(**item) for item in json.load(fh)]


def _print_report(report) -> None:
    m = report.metrics
    print(f"\nEvaluation over {m.cases} case(s)")
    print(f"  hit rate     : {m.hit_rate:.2%}")
    print(f"  MRR          : {m.mrr:.3f}")
    print(f"  answer F1    : {m.avg_answer_f1:.3f}")
    print(f"  top score    : {m.avg_top_score:.3f}")
    print(f"  latency (ms) : {m.avg_latency_ms:.0f}")
    print("\nPer case:")
    for d in m.detail:
        status = "HIT " if d.hit else "miss"
        print(f"  [{status}] rank={d.rank} f1={d.answer_f1:.2f} {d.question}")


async def main() -> None:
    parser = argparse.ArgumentParser(description="Run SupportIQ RAG evaluation")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--cases", type=str, default=None, help="JSON file of EvalCase objects")
    args = parser.parse_args()

    cases = _load_cases(args.cases)
    async with SessionLocal() as session:
        report = await Evaluator(session, top_k=args.top_k).run(cases)
    _print_report(report)


if __name__ == "__main__":
    asyncio.run(main())
