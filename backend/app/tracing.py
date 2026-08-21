"""In-memory trace store for the AI support loop.

Every assistant request produces a trace capturing request metadata, retrieval
timing, LLM timing, optional tool calls, response timing, retrieved chunks, and
the final outcome. Traces are kept in memory only (last-N) which is sufficient
for the demo dashboard; a production build would persist these to a store.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any


@dataclass
class Trace:
    id: str
    created_at: str
    provider: str
    model: str
    request_ms: int
    retrieval_ms: int
    llm_ms: int
    response_ms: int
    total_ms: int
    chunks: list[dict] = field(default_factory=list)
    tool: dict | None = None
    result: str = "success"  # success | escalated | error
    question: str = ""
    answer: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "created_at": self.created_at,
            "provider": self.provider,
            "model": self.model,
            "request_ms": self.request_ms,
            "retrieval_ms": self.retrieval_ms,
            "llm_ms": self.llm_ms,
            "response_ms": self.response_ms,
            "total_ms": self.total_ms,
            "chunks": self.chunks,
            "tool": self.tool,
            "result": self.result,
            "question": self.question,
            "answer": self.answer,
        }


_MAX_TRACES = 200
_STORE: dict[str, Trace] = {}


def new_trace_id() -> str:
    return "req_" + uuid.uuid4().hex[:8]


def save_trace(trace: Trace) -> None:
    _STORE[trace.id] = trace
    if len(_STORE) > _MAX_TRACES:
        oldest = sorted(_STORE.values(), key=lambda t: t.created_at)[:50]
        for old in oldest:
            _STORE.pop(old.id, None)


def get_trace(trace_id: str) -> Trace | None:
    return _STORE.get(trace_id)


def list_traces() -> list[Trace]:
    return sorted(_STORE.values(), key=lambda t: t.created_at, reverse=True)


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
