import json
import time

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.llm import Message, get_llm_provider
from app.ai.prompts import build_rag_messages
from app.db import get_session
from app.services.conversations import ConversationRepository
from app.services.retrieval import Retriever

router = APIRouter(prefix="/api", tags=["chat"])


class ChatRequest(BaseModel):
    message: str
    history: list[Message] = []
    top_k: int = 5
    conversation_id: str | None = None
    document_ids: list[str] | None = None


class ChatSource(BaseModel):
    document_id: str
    page_number: int
    score: float
    content: str


class ChatResponse(BaseModel):
    reply: str
    model: str
    provider: str
    latency_ms: int
    sources: list[ChatSource] = []


async def _persist(
    session: AsyncSession,
    conversation_id: str | None,
    user_message: str,
    reply: str,
) -> None:
    """Append the user turn and assistant reply to a conversation."""
    if not conversation_id:
        return
    repo = ConversationRepository(session)
    if await repo.get(conversation_id) is None:
        return
    await repo.add_message(conversation_id, "user", user_message)
    await repo.add_message(conversation_id, "assistant", reply)
    await repo.touch(conversation_id)
    await session.commit()


@router.post("/chat", response_model=ChatResponse)
async def chat(
    req: ChatRequest,
    session: AsyncSession = Depends(get_session),
) -> ChatResponse:
    provider = get_llm_provider()

    chunks = await Retriever(session).retrieve(
        req.message, top_k=req.top_k, document_ids=req.document_ids
    )
    messages = build_rag_messages(req.message, req.history, chunks)

    start = time.perf_counter()
    try:
        reply = await provider.generate(messages)
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"LLM provider error: {exc}",
        ) from exc
    latency_ms = int((time.perf_counter() - start) * 1000)

    await _persist(session, req.conversation_id, req.message, reply)

    return ChatResponse(
        reply=reply,
        model=provider.name(),
        provider=type(provider).__name__,
        latency_ms=latency_ms,
        sources=[
            ChatSource(
                document_id=c.document_id,
                page_number=c.page_number,
                score=c.score,
                content=c.content,
            )
            for c in chunks
        ],
    )


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


@router.post("/chat/stream")
async def chat_stream(
    req: ChatRequest,
    session: AsyncSession = Depends(get_session),
) -> StreamingResponse:
    """Stream chat replies over SSE.

    Emits `sources` first (retrieved context), then `token` events with text
    deltas as the LLM generates, and finally a `done` event with metadata.
    """
    provider = get_llm_provider()

    async def event_stream():
        chunks = await Retriever(session).retrieve(
            req.message, top_k=req.top_k, document_ids=req.document_ids
        )
        yield _sse(
            "sources",
            {
                "sources": [
                    ChatSource(
                        document_id=c.document_id,
                        page_number=c.page_number,
                        score=c.score,
                        content=c.content,
                    ).model_dump()
                    for c in chunks
                ]
            },
        )

        messages = build_rag_messages(req.message, req.history, chunks)
        start = time.perf_counter()
        pieces: list[str] = []
        try:
            async for piece in provider.generate_stream(messages):
                pieces.append(piece)
                yield _sse("token", {"text": piece})
        except Exception as exc:  # noqa: BLE001 - emit a friendly error event for any provider failure
            yield _sse("error", {"message": str(exc)})
        latency_ms = int((time.perf_counter() - start) * 1000)
        reply = "".join(pieces)

        await _persist(session, req.conversation_id, req.message, reply)

        yield _sse(
            "done",
            {
                "model": provider.name(),
                "provider": type(provider).__name__,
                "latency_ms": latency_ms,
            },
        )

    return StreamingResponse(event_stream(), media_type="text/event-stream")
