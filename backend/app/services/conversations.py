from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.conversation import Conversation, ConversationMessage


class ConversationRepository:
    """Persistence layer for conversations and their messages."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(self, title: str | None = None) -> Conversation:
        conversation = Conversation(title=title or "New conversation")
        self._session.add(conversation)
        await self._session.flush()
        return conversation

    async def get(self, conversation_id: str) -> Conversation | None:
        return await self._session.get(Conversation, conversation_id)

    async def list_all(self) -> list[tuple[Conversation, int, str | None]]:
        """Return (conversation, message_count, last_message) tuples, newest first."""
        last_msg = (
            select(
                ConversationMessage.conversation_id,
                ConversationMessage.content,
                ConversationMessage.created_at,
            )
            .order_by(ConversationMessage.conversation_id, ConversationMessage.created_at.desc())
            .distinct(ConversationMessage.conversation_id)
            .subquery()
        )
        stmt = (
            select(
                Conversation,
                func.count(ConversationMessage.id),
                last_msg.c.content,
            )
            .outerjoin(ConversationMessage, ConversationMessage.conversation_id == Conversation.id)
            .outerjoin(last_msg, last_msg.c.conversation_id == Conversation.id)
            .group_by(Conversation.id, last_msg.c.content)
            .order_by(Conversation.updated_at.desc())
        )
        rows = (await self._session.execute(stmt)).all()
        return [(conv, count, content) for conv, count, content in rows]

    async def get_messages(self, conversation_id: str) -> list[ConversationMessage]:
        result = await self._session.execute(
            select(ConversationMessage)
            .where(ConversationMessage.conversation_id == conversation_id)
            .order_by(ConversationMessage.created_at)
        )
        return list(result.scalars().all())

    async def add_message(
        self, conversation_id: str, role: str, content: str
    ) -> ConversationMessage:
        message = ConversationMessage(conversation_id=conversation_id, role=role, content=content)
        self._session.add(message)
        await self._session.flush()
        return message

    async def touch(self, conversation_id: str, title: str | None = None) -> None:
        conversation = await self.get(conversation_id)
        if conversation is None:
            return
        if title:
            conversation.title = title
        await self._session.flush()

    async def delete(self, conversation_id: str) -> None:
        await self._session.execute(delete(Conversation).where(Conversation.id == conversation_id))
        await self._session.flush()
