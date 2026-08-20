from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.services.conversations import ConversationRepository

router = APIRouter(prefix="/api/conversations", tags=["conversations"])


class ConversationCreate(BaseModel):
    title: str | None = None


class ConversationSummary(BaseModel):
    id: str
    title: str
    message_count: int
    last_message: str | None
    created_at: str
    updated_at: str


class MessageOut(BaseModel):
    id: str
    role: str
    content: str
    created_at: str


class ConversationDetail(BaseModel):
    id: str
    title: str
    created_at: str
    updated_at: str
    messages: list[MessageOut]


@router.post("", response_model=ConversationSummary)
async def create_conversation(
    req: ConversationCreate,
    session: AsyncSession = Depends(get_session),
) -> ConversationSummary:
    """Create a new conversation."""
    repo = ConversationRepository(session)
    conv = await repo.create(title=req.title)
    await session.commit()
    return _to_summary(conv, 0, None)


@router.get("", response_model=list[ConversationSummary])
async def list_conversations(
    session: AsyncSession = Depends(get_session),
) -> list[ConversationSummary]:
    """List all conversations, newest first."""
    repo = ConversationRepository(session)
    return [
        _to_summary(conv, count, last_message)
        for conv, count, last_message in await repo.list_all()
    ]


@router.get("/{conversation_id}", response_model=ConversationDetail)
async def get_conversation(
    conversation_id: str,
    session: AsyncSession = Depends(get_session),
) -> ConversationDetail:
    """Get a conversation with its full message history."""
    repo = ConversationRepository(session)
    conv = await repo.get(conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    messages = await repo.get_messages(conversation_id)
    return ConversationDetail(
        id=conv.id,
        title=conv.title,
        created_at=conv.created_at.isoformat(),
        updated_at=conv.updated_at.isoformat(),
        messages=[
            MessageOut(
                id=m.id,
                role=m.role,
                content=m.content,
                created_at=m.created_at.isoformat(),
            )
            for m in messages
        ],
    )


@router.delete("/{conversation_id}", status_code=204)
async def delete_conversation(
    conversation_id: str,
    session: AsyncSession = Depends(get_session),
) -> None:
    """Delete a conversation and its messages."""
    repo = ConversationRepository(session)
    if await repo.get(conversation_id) is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    await repo.delete(conversation_id)
    await session.commit()


def _to_summary(conv, count: int, last_message: str | None) -> ConversationSummary:
    return ConversationSummary(
        id=conv.id,
        title=conv.title,
        message_count=count,
        last_message=last_message,
        created_at=conv.created_at.isoformat(),
        updated_at=conv.updated_at.isoformat(),
    )
