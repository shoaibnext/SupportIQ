"""Vector retrieval over document chunks for RAG."""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.embedding import EmbeddingProvider, get_embedding_provider
from app.models.document import DocumentChunk


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: str
    document_id: str
    content: str
    page_number: int
    score: float


class Retriever:
    """Finds the most relevant document chunks for a query via cosine similarity."""

    def __init__(
        self,
        session: AsyncSession,
        embedder: EmbeddingProvider | None = None,
        default_top_k: int = 5,
    ) -> None:
        self._session = session
        self._embedder = embedder or get_embedding_provider()
        self.default_top_k = default_top_k

    async def retrieve(
        self,
        query: str,
        top_k: int | None = None,
        document_ids: list[str] | None = None,
    ) -> list[RetrievedChunk]:
        """Embed the query and return the top-k most similar chunks.

        When `document_ids` is given, only chunks from those documents are
        considered (per-document chat scoping).
        """
        top_k = self.default_top_k if top_k is None else top_k
        if top_k <= 0:
            return []

        query_vector = (await self._embedder.embed([query]))[0]
        distance = DocumentChunk.embedding.cosine_distance(query_vector)
        stmt = select(DocumentChunk, distance.label("distance")).order_by(distance).limit(top_k)
        if document_ids:
            stmt = stmt.where(DocumentChunk.document_id.in_(document_ids))
        rows = (await self._session.execute(stmt)).all()

        return [
            RetrievedChunk(
                chunk_id=row[0].id,
                document_id=row[0].document_id,
                content=row[0].content,
                page_number=row[0].page_number,
                score=float(1.0 - (row[1] or 0.0)),
            )
            for row in rows
        ]
