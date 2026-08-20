"""Ingestion pipeline: PDF bytes -> chunks -> embeddings -> database."""

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.embedding import EmbeddingProvider, get_embedding_provider
from app.ingestion.chunker import chunk_text
from app.ingestion.parser import parse_pdf
from app.services.documents import DocumentRepository

EMBED_BATCH_SIZE = 100


@dataclass
class IngestionResult:
    document_id: str
    filename: str
    title: str
    pages: int
    chunks: int


class IngestionPipeline:
    def __init__(
        self,
        session: AsyncSession,
        embedder: EmbeddingProvider | None = None,
        repo: DocumentRepository | None = None,
    ) -> None:
        self._session = session
        self._embedder = embedder or get_embedding_provider()
        self._repo = repo or DocumentRepository(session)

    async def ingest_pdf(self, data: bytes, filename: str, title: str) -> IngestionResult:
        """Synchronous full ingest: create a ready document and store its chunks."""
        pages = parse_pdf(data)
        chunks = chunk_text(pages)
        vectors = await self._embed_all([c.content for c in chunks]) if chunks else []

        document = await self._repo.create_document(filename=filename, title=title, status="ready")
        stored = await self._repo.add_chunks(
            document.id,
            [(c.content, c.page_number, vec) for c, vec in zip(chunks, vectors, strict=False)],
        )

        await self._session.commit()
        return IngestionResult(
            document_id=document.id,
            filename=filename,
            title=title,
            pages=len(pages),
            chunks=stored,
        )

    async def ingest_document(self, document_id: str, data: bytes) -> IngestionResult:
        """Ingest into an existing (processing) document; used by the async worker."""
        pages = parse_pdf(data)
        chunks = chunk_text(pages)
        vectors = await self._embed_all([c.content for c in chunks]) if chunks else []

        stored = await self._repo.add_chunks(
            document_id,
            [(c.content, c.page_number, vec) for c, vec in zip(chunks, vectors, strict=False)],
        )
        await self._repo.update_status(document_id, "ready")
        await self._session.commit()

        document = await self._repo.get_document(document_id)
        return IngestionResult(
            document_id=document_id,
            filename=document.filename if document else "",
            title=document.title if document else "",
            pages=len(pages),
            chunks=stored,
        )

    async def _embed_all(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), EMBED_BATCH_SIZE):
            batch = texts[start : start + EMBED_BATCH_SIZE]
            vectors.extend(await self._embedder.embed(batch))
        return vectors
