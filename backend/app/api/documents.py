from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    UploadFile,
)
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import SessionLocal, get_session
from app.ingestion.pipeline import IngestionPipeline
from app.services.documents import DocumentRepository

router = APIRouter(prefix="/api", tags=["documents"])


class UploadAccepted(BaseModel):
    document_id: str
    filename: str
    title: str
    status: str


class DocumentOut(BaseModel):
    id: str
    filename: str
    title: str
    status: str
    error_message: str | None = None
    created_at: str
    chunk_count: int


class DocumentListOut(BaseModel):
    documents: list[DocumentOut]
    total: int


class ChunkOut(BaseModel):
    id: str
    document_id: str
    content: str
    page_number: int
    embedding: list[float] | None = None


@router.post("/documents/upload", response_model=UploadAccepted, status_code=202)
async def upload_document(
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    session: AsyncSession = Depends(get_session),
    background_tasks: BackgroundTasks = BackgroundTasks(),
) -> UploadAccepted:
    """Upload a PDF for ingestion and return immediately.

    The document is created with status `processing`; parsing, chunking, and
    embedding run in a background task. Poll `GET /api/documents/{id}` to wait
    for status `ready`.
    """
    data = await file.read()
    filename = file.filename or "document.pdf"
    repo = DocumentRepository(session)
    doc = await repo.create_document(filename=filename, title=title or filename)
    await session.commit()

    background_tasks.add_task(_run_ingestion, doc.id, data)
    return UploadAccepted(
        document_id=doc.id,
        filename=doc.filename,
        title=doc.title,
        status=doc.status,
    )


async def _run_ingestion(document_id: str, data: bytes) -> None:
    async with SessionLocal() as session:
        repo = DocumentRepository(session)
        try:
            await IngestionPipeline(session).ingest_document(document_id, data)
        except Exception as exc:  # noqa: BLE001 - record any ingestion failure on the document
            await repo.update_status(document_id, "failed", error=str(exc)[:500])
            await session.commit()


@router.get("/documents", response_model=DocumentListOut)
async def list_documents(
    session: AsyncSession = Depends(get_session),
) -> DocumentListOut:
    """List all ingested documents with their chunk counts."""
    repo = DocumentRepository(session)
    documents = await repo.list_documents()
    items = []
    for doc in documents:
        items.append(
            DocumentOut(
                id=doc.id,
                filename=doc.filename,
                title=doc.title,
                status=doc.status,
                error_message=doc.error_message,
                created_at=doc.created_at.isoformat(),
                chunk_count=await repo.count_chunks(doc.id),
            )
        )
    return DocumentListOut(documents=items, total=len(items))


@router.get("/documents/{document_id}", response_model=DocumentOut)
async def get_document(
    document_id: str,
    session: AsyncSession = Depends(get_session),
) -> DocumentOut:
    """Get metadata for a single document, including ingestion status."""
    repo = DocumentRepository(session)
    doc = await repo.get_document(document_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return DocumentOut(
        id=doc.id,
        filename=doc.filename,
        title=doc.title,
        status=doc.status,
        error_message=doc.error_message,
        created_at=doc.created_at.isoformat(),
        chunk_count=await repo.count_chunks(doc.id),
    )


@router.get("/documents/{document_id}/chunks", response_model=list[ChunkOut])
async def list_chunks(
    document_id: str,
    session: AsyncSession = Depends(get_session),
) -> list[ChunkOut]:
    """List the chunks of a document ordered by page and position."""
    repo = DocumentRepository(session)
    doc = await repo.get_document(document_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Document not found")
    chunks = await repo.get_chunks(document_id)
    return [
        ChunkOut(
            id=c.id,
            document_id=c.document_id,
            content=c.content,
            page_number=c.page_number,
            embedding=list(c.embedding) if c.embedding is not None else None,
        )
        for c in chunks
    ]


@router.delete("/documents/{document_id}", status_code=204)
async def delete_document(
    document_id: str,
    session: AsyncSession = Depends(get_session),
) -> None:
    """Delete a document and all of its chunks (cascade)."""
    repo = DocumentRepository(session)
    doc = await repo.get_document(document_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Document not found")
    await repo.delete_document(document_id)
    await session.commit()
