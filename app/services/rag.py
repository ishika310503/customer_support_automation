"""Knowledge-base ingestion and retrieval (pgvector cosine similarity)."""

from dataclasses import dataclass

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import KBChunk, KBDocument
from app.services.embeddings import Embedder


@dataclass
class RetrievedChunk:
    chunk_id: int
    document_id: int
    title: str
    content: str
    score: float


def chunk_text(text: str, max_chars: int = 1200, overlap: int = 200) -> list[str]:
    """Split on paragraphs, packing them into chunks of ~max_chars with a character overlap."""
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    chunks: list[str] = []
    current = ""
    for para in paragraphs:
        # Hard-split paragraphs that are longer than a chunk on their own.
        while len(para) > max_chars:
            if current:
                chunks.append(current)
                current = ""
            chunks.append(para[:max_chars])
            para = para[max_chars - overlap :]
        candidate = f"{current}\n\n{para}" if current else para
        if len(candidate) <= max_chars:
            current = candidate
        else:
            chunks.append(current)
            tail = current[-overlap:] if overlap else ""
            current = f"{tail}\n\n{para}" if tail else para
    if current:
        chunks.append(current)
    return chunks


async def index_document(session: AsyncSession, embedder: Embedder, document: KBDocument) -> int:
    """(Re)build chunks + embeddings for a document. Returns the chunk count."""
    await session.execute(delete(KBChunk).where(KBChunk.document_id == document.id))
    pieces = chunk_text(f"{document.title}\n\n{document.content}")
    vectors = await embedder.embed_documents(pieces) if pieces else []
    for i, (piece, vec) in enumerate(zip(pieces, vectors)):
        session.add(KBChunk(document_id=document.id, chunk_index=i, content=piece, embedding=vec))
    document.indexed = True
    await session.commit()
    return len(pieces)


async def search(
    session: AsyncSession, embedder: Embedder, query: str, top_k: int = 4, min_score: float = 0.0
) -> list[RetrievedChunk]:
    qvec = await embedder.embed_query(query)
    distance = KBChunk.embedding.cosine_distance(qvec).label("distance")
    rows = await session.execute(
        select(KBChunk, KBDocument.title, distance)
        .join(KBDocument, KBDocument.id == KBChunk.document_id)
        .order_by(distance)
        .limit(top_k)
    )
    results = []
    for chunk, title, dist in rows.all():
        score = 1.0 - float(dist)
        if score >= min_score:
            results.append(RetrievedChunk(chunk.id, chunk.document_id, title, chunk.content, score))
    return results


def format_context(chunks: list[RetrievedChunk]) -> str:
    if not chunks:
        return "<knowledge_base>No relevant articles found.</knowledge_base>"
    parts = [
        f'<article id="{i}" title="{c.title}">\n{c.content}\n</article>' for i, c in enumerate(chunks)
    ]
    return "<knowledge_base>\n" + "\n".join(parts) + "\n</knowledge_base>"
