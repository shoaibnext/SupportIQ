'''Provider API: inspect and switch the active LLM/embedding provider at runtime.

Switching providers does not change any API route or business logic - it only
reselects the backend behind the LLMProvider abstraction, exactly as the spec
requires.
'''

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.embedding import get_embedding_provider
from app.ai.llm import get_llm_provider
from app.db import get_session
from app.runtime import get_active_provider, set_active_provider

router = APIRouter(prefix='/api/provider', tags=['provider'])

AVAILABLE = ['mock', 'ollama', 'gemini']


class ProviderRequest(BaseModel):
    provider: str


@router.get('')
async def get_provider(
    session: AsyncSession = Depends(get_session),
) -> dict:
    '''Report the active provider and which backends are available.'''
    active = get_active_provider()
    llm = get_llm_provider()
    embedder = get_embedding_provider()
    return {
        'provider': active or 'mock',
        'available': AVAILABLE,
        'llm': llm.name(),
        'embedding': embedder.name(),
    }


@router.post('')
async def set_provider(
    req: ProviderRequest,
    session: AsyncSession = Depends(get_session),
) -> dict:
    '''Switch the active provider (mock | ollama | gemini).'''
    name = req.provider.lower()
    if name not in AVAILABLE:
        raise HTTPException(status_code=400, detail=f'Unknown provider: {req.provider}')
    set_active_provider(name)
    llm = get_llm_provider()
    embedder = get_embedding_provider()
    return {
        'provider': name,
        'available': AVAILABLE,
        'llm': llm.name(),
        'embedding': embedder.name(),
    }
