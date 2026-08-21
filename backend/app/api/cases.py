'''Case Workspace API.

Exposes seeded support cases and an assistant endpoint that runs the full
RAG loop: retrieval, optional safe tool call, grounded generation, confidence
scoring, escalation recommendation, and trace capture.
'''

from __future__ import annotations

import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.llm import Message, get_llm_provider
from app.ai.prompts import build_rag_messages
from app.db import get_session
from app.services.documents import DocumentRepository
from app.services.retrieval import Retriever
from app.tools.registry import maybe_call_tools
from app.tracing import Trace, new_trace_id, now_iso, save_trace

router = APIRouter(prefix='/api/cases', tags=['cases'])

CONFIDENCE_THRESHOLD = 0.6

SEED_CASES: dict[str, dict] = {
    '1042': {
        'id': '1042',
        'customer': 'Sarah Johnson',
        'product': 'Standard Plan',
        'issue': 'Refund request',
        'status': 'Open',
        'preview': 'Can I get a refund for my purchase?',
        'first_message': 'I purchased this 12 days ago and want a refund. Am I eligible?',
    },
    '1041': {
        'id': '1041',
        'customer': 'Marcus Lee',
        'product': 'Pro Plan',
        'issue': 'Ticket status',
        'status': 'Open',
        'preview': 'What is the status of ticket TCK-48291?',
        'first_message': 'What is the status of ticket TCK-48291?',
    },
    '1039': {
        'id': '1039',
        'customer': 'Elena Diaz',
        'product': 'Standard Plan',
        'issue': 'Billing question',
        'status': 'Pending',
        'preview': 'What is the maximum refund amount?',
        'first_message': 'What is the maximum refund amount I can be refunded?',
    },
}

_CASE_MESSAGES: dict[str, list[dict]] = {}


def _seed_messages(case_id: str) -> list[dict]:
    if case_id not in _CASE_MESSAGES:
        _CASE_MESSAGES[case_id] = [
            {'role': 'user', 'content': SEED_CASES[case_id]['first_message']}
        ]
    return _CASE_MESSAGES[case_id]


class CaseAssistantRequest(BaseModel):
    message: str
    history: list[dict] = []


class CaseSource(BaseModel):
    index: int
    document_id: str
    document_title: str
    page_number: int
    score: float
    content: str


class CaseAssistantResponse(BaseModel):
    reply: str
    sources: list[CaseSource]
    confidence: float
    escalate: bool
    trace_id: str
    tool: dict | None = None


def _to_summary(case: dict) -> dict:
    messages = _CASE_MESSAGES.get(case['id'], [])
    return {
        'id': case['id'],
        'customer': case['customer'],
        'product': case['product'],
        'issue': case['issue'],
        'status': case['status'],
        'preview': case['preview'],
        'message_count': len(messages),
    }


@router.get('')
async def list_cases() -> list[dict]:
    '''List seeded support cases, newest first.'''
    return [_to_summary(SEED_CASES[cid]) for cid in sorted(SEED_CASES, reverse=True)]


@router.get('/{case_id}')
async def get_case(case_id: str) -> dict:
    '''Get a case with its conversation thread.'''
    case = SEED_CASES.get(case_id)
    if case is None:
        raise HTTPException(status_code=404, detail='Case not found')
    return {
        'id': case['id'],
        'customer': case['customer'],
        'product': case['product'],
        'issue': case['issue'],
        'status': case['status'],
        'messages': _seed_messages(case_id),
    }


@router.post('/{case_id}/assistant', response_model=CaseAssistantResponse)
async def case_assistant(
    case_id: str,
    req: CaseAssistantRequest,
    session: AsyncSession = Depends(get_session),
) -> CaseAssistantResponse:
    '''Run the grounded assistant for a case and return a traced response.'''
    case = SEED_CASES.get(case_id)
    if case is None:
        raise HTTPException(status_code=404, detail='Case not found')

    provider = get_llm_provider()
    trace_id = new_trace_id()
    t0 = time.perf_counter()

    tr_start = time.perf_counter()
    chunks = await Retriever(session).retrieve(req.message, top_k=5)
    retrieval_ms = int((time.perf_counter() - tr_start) * 1000)

    tool = maybe_call_tools(req.message)
    tool_dict = None
    if tool is not None:
        tool_dict = {
            'name': tool.name,
            'arguments': tool.arguments,
            'result': tool.result,
            'execution_ms': tool.execution_ms,
        }

    history = [Message(role=m['role'], content=m['content']) for m in req.history]
    if tool is not None:
        system_extra = f'\n\nOperational tool result:\n{tool.result}'
        messages = [
            Message(
                role='system',
                content=_rag_system(req.message, chunks) + system_extra,
            )
        ]
        messages.extend(history)
        messages.append(Message(role='user', content=req.message))
    else:
        messages = build_rag_messages(req.message, history, chunks)

    llm_start = time.perf_counter()
    try:
        reply = await provider.generate(messages)
    except Exception as exc:  # surface as an error trace
        total_ms = int((time.perf_counter() - t0) * 1000)
        save_trace(
            Trace(
                id=trace_id,
                created_at=now_iso(),
                provider=type(provider).__name__,
                model=provider.name(),
                request_ms=0,
                retrieval_ms=retrieval_ms,
                llm_ms=int((time.perf_counter() - llm_start) * 1000),
                response_ms=0,
                total_ms=total_ms,
                chunks=[],
                tool=tool_dict,
                result='error',
                question=req.message,
                answer='',
            )
        )
        raise HTTPException(status_code=502, detail=f'LLM provider error: {exc}') from exc
    llm_ms = int((time.perf_counter() - llm_start) * 1000)

    sources = await _to_sources(session, chunks)
    confidence = max((s.score for s in sources), default=0.0)
    escalate = (len(sources) == 0 or confidence < CONFIDENCE_THRESHOLD) and tool is None

    resp_start = time.perf_counter()
    _seed_messages(case_id).append({'role': 'user', 'content': req.message})
    _seed_messages(case_id).append({'role': 'assistant', 'content': reply})
    response_ms = int((time.perf_counter() - resp_start) * 1000)
    total_ms = int((time.perf_counter() - t0) * 1000)

    chunk_dicts = [
        {
            'document_id': s.document_id,
            'document_title': s.document_title,
            'page_number': s.page_number,
            'score': s.score,
            'content': s.content,
        }
        for s in sources
    ]
    save_trace(
        Trace(
            id=trace_id,
            created_at=now_iso(),
            provider=type(provider).__name__,
            model=provider.name(),
            request_ms=0,
            retrieval_ms=retrieval_ms,
            llm_ms=llm_ms,
            response_ms=response_ms,
            total_ms=total_ms,
            chunks=chunk_dicts,
            tool=tool_dict,
            result='escalated' if escalate else 'success',
            question=req.message,
            answer=reply,
        )
    )

    return CaseAssistantResponse(
        reply=reply,
        sources=sources,
        confidence=confidence,
        escalate=escalate,
        trace_id=trace_id,
        tool=tool_dict,
    )


def _rag_system(query: str, chunks) -> str:
    context = '\n\n'.join(
        f'[{i}] (p.{c.page_number}) {c.content}' for i, c in enumerate(chunks, start=1)
    )
    return (
        'You are SupportIQ, a helpful customer support assistant.\n\n'
        'Answer the user\'s question using ONLY the information in the context below.\n'
        'If the answer is not in the context, say you don\'t have that information and '
        'suggest the user contact support.\n\n'
        f'Context:\n{context}'
    )


async def _to_sources(session: AsyncSession, chunks) -> list[CaseSource]:
    titles: dict[str, str] = {}
    repo = DocumentRepository(session)
    for c in chunks:
        if c.document_id not in titles:
            doc = await repo.get_document(c.document_id)
            titles[c.document_id] = doc.title if doc else c.document_id
    return [
        CaseSource(
            index=i,
            document_id=c.document_id,
            document_title=titles.get(c.document_id, c.document_id),
            page_number=c.page_number,
            score=c.score,
            content=c.content,
        )
        for i, c in enumerate(chunks, start=1)
    ]
