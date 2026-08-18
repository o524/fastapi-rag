import hashlib
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, Session
from storage.models import Base, DocumentChunk, Document
import config


engine = create_engine(config.DATABASE_URL, pool_size=10, max_overflow=20)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def init_db():
    Base.metadata.create_all(bind=engine)
    with engine.connect() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        conn.commit()


def get_session() -> Session:
    return SessionLocal()


def insert_chunks(
    document_id: str,
    document_name: str,
    chunks: list[dict],
    embeddings: list[list[float]],
) -> int:
    session = get_session()
    count = 0
    try:
        for i, (chunk, emb) in enumerate(zip(chunks, embeddings)):
            content_hash = hashlib.md5(chunk["content"].encode()).hexdigest()
            existing = (
                session.query(DocumentChunk)
                .filter(DocumentChunk.content_hash == content_hash)
                .first()
            )
            if existing:
                continue
            heading = chunk.get("heading") or ""
            page_start = chunk.get("page_range", (0, 0))[0]
            has_table = 1 if chunk.get("has_table") else 0
            token_count = chunk.get("token_count", _estimate_tokens(chunk["content"]))
            record = DocumentChunk(
                document_id=document_id,
                document_name=document_name,
                chunk_index=i,
                content=chunk["content"],
                content_hash=content_hash,
                embedding=emb,
                page_number=page_start,
                heading=heading,
                has_table=has_table,
                token_count=token_count,
            )
            session.add(record)
            count += 1
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
    return count


def vector_search(
    query_embedding: list[float],
    top_k: int = 5,
    document_ids: list[str] | None = None,
) -> list[dict]:
    session = get_session()
    try:
        query = session.query(
            DocumentChunk,
            DocumentChunk.embedding.cosine_distance(query_embedding).label("distance"),
        )
        if document_ids:
            query = query.filter(DocumentChunk.document_id.in_(document_ids))
        query = query.order_by("distance").limit(top_k)
        results = query.all()
        return [
            {
                "content": r.DocumentChunk.content,
                "document_name": r.DocumentChunk.document_name,
                "page_number": r.DocumentChunk.page_number,
                "heading": r.DocumentChunk.heading,
                "has_table": bool(r.DocumentChunk.has_table),
                "score": round(1 - r.distance, 4) if r.distance else 0,
            }
            for r in results
        ]
    finally:
        session.close()


def keyword_search(
    keywords: str,
    top_k: int = 5,
    document_ids: list[str] | None = None,
) -> list[dict]:
    session = get_session()
    try:
        ts_query = " & ".join(keywords.split())
        query = text("""
            SELECT content, document_name, page_number, heading, has_table,
                   ts_rank(to_tsvector('simple', content), to_tsquery('simple', :query)) AS rank
            FROM document_chunks
            WHERE to_tsvector('simple', content) @@ to_tsquery('simple', :query)
            ORDER BY rank DESC
            LIMIT :limit
        """)
        params = {"query": ts_query, "limit": top_k}
        result = session.execute(query, params)
        return [
            {
                "content": row.content,
                "document_name": row.document_name,
                "page_number": row.page_number,
                "heading": row.heading,
                "has_table": bool(row.has_table),
                "score": round(float(row.rank), 4),
            }
            for row in result
        ]
    finally:
        session.close()


def get_document_chunks(document_id: str) -> int:
    session = get_session()
    try:
        return session.query(DocumentChunk).filter(
            DocumentChunk.document_id == document_id
        ).count()
    finally:
        session.close()


def delete_document_chunks(document_id: str):
    session = get_session()
    try:
        session.query(DocumentChunk).filter(
            DocumentChunk.document_id == document_id
        ).delete()
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def list_documents() -> list[dict]:
    session = get_session()
    try:
        docs = session.query(Document).order_by(Document.created_at.desc()).all()
        result = []
        for d in docs:
            chunk_count = get_document_chunks(d.id)
            result.append({
                "id": d.id,
                "name": d.name,
                "total_pages": d.total_pages,
                "chunk_count": chunk_count,
                "status": d.status,
                "created_at": d.created_at.isoformat() if d.created_at else "",
            })
        return result
    finally:
        session.close()


def save_document(doc: Document):
    session = get_session()
    try:
        session.merge(doc)
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def _estimate_tokens(text: str) -> int:
    return len(text) // 2