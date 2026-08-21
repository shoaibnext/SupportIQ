'''Trace API: replay the AI support loop for any request.'''

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.tracing import get_trace, list_traces

router = APIRouter(prefix='/api/traces', tags=['traces'])


@router.get('')
async def list_traces_endpoint(
    session: AsyncSession = Depends(get_session),
) -> list[dict]:
    '''List recent traces (newest first).'''
    return [
        {
            'id': t.id,
            'created_at': t.created_at,
            'provider': t.provider,
            'model': t.model,
            'total_ms': t.total_ms,
            'result': t.result,
            'question': t.question,
        }
        for t in list_traces()
    ]


@router.get('/{trace_id}')
async def get_trace_endpoint(
    trace_id: str,
    session: AsyncSession = Depends(get_session),
) -> dict:
    '''Get the full detail of a single trace.'''
    trace = get_trace(trace_id)
    if trace is None:
        raise HTTPException(status_code=404, detail='Trace not found')
    return trace.to_dict()
