from arq.connections import ArqRedis
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_session
from app.deps import get_embedder, get_queue
from app.models import KBDocument
from app.schemas import KBDocumentCreate, KBDocumentOut, KBSearchResult
from app.services import rag
from app.services.embeddings import Embedder

router = APIRouter(prefix="/api/knowledge", tags=["knowledge"])


@router.post("", response_model=KBDocumentOut, status_code=status.HTTP_202_ACCEPTED)
async def add_document(
    payload: KBDocumentCreate,
    session: AsyncSession = Depends(get_session),
    queue: ArqRedis = Depends(get_queue),
):
    doc = KBDocument(title=payload.title, content=payload.content, source=payload.source)
    session.add(doc)
    await session.commit()
    await queue.enqueue_job("index_kb_document", doc.id)  # chunk + embed in the background
    return doc


@router.post("/reindex", status_code=status.HTTP_202_ACCEPTED)
async def reindex_all(session: AsyncSession = Depends(get_session), queue: ArqRedis = Depends(get_queue)):
    """Re-embed every article, e.g. after switching EMBEDDING_PROVIDER."""
    ids = (await session.execute(select(KBDocument.id))).scalars().all()
    for doc_id in ids:
        await queue.enqueue_job("index_kb_document", doc_id)
    return {"queued": len(ids)}


@router.get("", response_model=list[KBDocumentOut])
async def list_documents(session: AsyncSession = Depends(get_session)):
    rows = await session.execute(select(KBDocument).order_by(KBDocument.created_at.desc()))
    return rows.scalars().all()


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(document_id: int, session: AsyncSession = Depends(get_session)):
    doc = await session.get(KBDocument, document_id)
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    await session.delete(doc)
    await session.commit()


@router.get("/search", response_model=list[KBSearchResult])
async def search(
    q: str = Query(min_length=1),
    k: int | None = Query(None, ge=1, le=20),
    session: AsyncSession = Depends(get_session),
    embedder: Embedder = Depends(get_embedder),
):
    results = await rag.search(session, embedder, q, top_k=k or get_settings().rag_top_k)
    return [KBSearchResult(**r.__dict__) for r in results]
