from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document import Document, DocumentChunk


class DocumentRepository:
    """Persistence layer for documents and their chunks."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_document(
        self, filename: str, title: str, status: str = "processing"
    ) -> Document:
        document = Document(filename=filename, title=title, status=status)
        self._session.add(document)
        await self._session.flush()
        return document

    async def update_status(self, document_id: str, status: str, error: str | None = None) -> None:
        document = await self.get_document(document_id)
        if document is None:
            return
        document.status = status
        document.error_message = error
        await self._session.flush()

    async def get_document(self, document_id: str) -> Document | None:
        return await self._session.get(Document, document_id)

    async def list_documents(self) -> list[Document]:
        result = await self._session.execute(select(Document).order_by(Document.created_at.desc()))
        return list(result.scalars().all())

    async def count_chunks(self, document_id: str) -> int:
        result = await self._session.execute(
            select(DocumentChunk)
            .where(DocumentChunk.document_id == document_id)
            .with_only_columns(DocumentChunk.id)
        )
        return len(result.all())

    async def get_chunks(self, document_id: str) -> list[DocumentChunk]:
        result = await self._session.execute(
            select(DocumentChunk)
            .where(DocumentChunk.document_id == document_id)
            .order_by(DocumentChunk.page_number, DocumentChunk.id)
        )
        return list(result.scalars().all())

    async def add_chunks(self, document_id: str, chunks: list[tuple[str, int, list[float]]]) -> int:
        """Insert (content, page_number, embedding) tuples for a document.

        Returns the number of chunks inserted.
        """
        rows = [
            DocumentChunk(
                document_id=document_id,
                content=content,
                page_number=page_number,
                embedding=embedding,
            )
            for content, page_number, embedding in chunks
        ]
        self._session.add_all(rows)
        await self._session.flush()
        return len(rows)

    async def delete_document(self, document_id: str) -> None:
        await self._session.execute(delete(Document).where(Document.id == document_id))
        await self._session.flush()
