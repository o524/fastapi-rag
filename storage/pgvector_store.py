import hashlib
import logging
from sqlalchemy import create_engine, text, or_
from sqlalchemy.orm import sessionmaker, Session
from storage.models import Base, DocumentChunk, Document
import config

logger = logging.getLogger(__name__)

# 懒加载：不在模块级别创建引擎，防止数据库不可用时服务无法启动
_engine = None
_SessionLocal = None


def _get_engine():
    global _engine
    if _engine is None:
        _engine = create_engine(
            config.DATABASE_URL,
            pool_size=10,
            max_overflow=20,
            pool_pre_ping=True,
            pool_recycle=3600,
            connect_args={"options": "-c idle_in_transaction_session_timeout=60000 -c lock_timeout=10000"},
        )
    return _engine


def get_engine():
    return _get_engine()


def _get_session_local():
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(
            bind=_get_engine(),
            autoflush=False,
            autocommit=False,
        )
    return _SessionLocal


def init_db():
    engine = _get_engine()
    # pgvector 类型必须先于包含 Vector 列的表创建。
    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.create_all(bind=engine)
    _apply_compat_migrations(engine)
    logger.info("数据库初始化成功")


def _apply_compat_migrations(engine) -> None:
    """为旧安装执行幂等的轻量兼容迁移；正式环境仍建议使用 Alembic。"""
    statements = [
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMP",
        "ALTER TABLE document_chunks ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMP",
        "ALTER TABLE conversations ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP DEFAULT NOW()",
        "ALTER TABLE conversations ADD COLUMN IF NOT EXISTS user_id VARCHAR(64) DEFAULT ''",
        "ALTER TABLE conversations ADD COLUMN IF NOT EXISTS project_id VARCHAR(64) DEFAULT ''",
        "ALTER TABLE message_versions ADD COLUMN IF NOT EXISTS user_id VARCHAR(64) DEFAULT ''",
        "ALTER TABLE conversations ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMP",
        "ALTER TABLE documents ADD COLUMN IF NOT EXISTS parse_traceback TEXT DEFAULT ''",
        "ALTER TABLE documents ADD COLUMN IF NOT EXISTS parse_config JSONB DEFAULT '{}'::jsonb",
        "ALTER TABLE documents ADD COLUMN IF NOT EXISTS parse_quality VARCHAR(32) DEFAULT 'unknown'",
        "ALTER TABLE documents ADD COLUMN IF NOT EXISTS version INTEGER DEFAULT 1",
        "ALTER TABLE documents ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMP",
        "ALTER TABLE documents ADD COLUMN IF NOT EXISTS project_id VARCHAR(64) DEFAULT ''",
        "ALTER TABLE role_settings ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMP",
        "UPDATE document_chunks SET metadata='{\"visibility\":\"public\"}'::jsonb WHERE metadata IS NULL OR metadata='{}'::jsonb",
        "UPDATE role_settings SET is_active=TRUE, deleted_at=NULL WHERE role_key IN ('admin','user')",
    ]
    with engine.begin() as conn:
        for statement in statements:
            conn.execute(text(statement))


def check_db_connection() -> bool:
    try:
        engine = _get_engine()
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception as e:
        logger.warning(f"数据库连接检查失败: {e}")
        return False


def has_searchable_chunks() -> bool:
    session = get_session()
    try:
        return session.query(DocumentChunk.id).filter(DocumentChunk.deleted_at.is_(None)).first() is not None
    finally:
        session.close()


def get_session() -> Session:
    return _get_session_local()()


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


def replace_document_chunks(
    document_id: str,
    document_name: str,
    chunks: list[dict],
    embeddings: list[list[float]],
    metadata: dict | None = None,
) -> int:
    """在单个事务中替换文档向量，失败时保留旧版本。"""
    session = get_session()
    try:
        session.query(DocumentChunk).filter(DocumentChunk.document_id == document_id).delete()
        for index, (chunk, embedding) in enumerate(zip(chunks, embeddings)):
            session.add(DocumentChunk(
                document_id=document_id,
                document_name=document_name,
                chunk_index=index,
                content=chunk["content"],
                content_hash=hashlib.md5(f"{document_id}:{index}:{chunk['content']}".encode()).hexdigest(),
                embedding=embedding,
                page_number=chunk.get("page_range", (0, 0))[0],
                heading=chunk.get("heading", ""),
                has_table=1 if chunk.get("has_table") else 0,
                token_count=chunk.get("token_count", _estimate_tokens(chunk["content"])),
                meta_tags=metadata or {},
            ))
        session.commit()
        return len(chunks)
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def sync_document_chunk_metadata(document_id: str, metadata: dict) -> int:
    session = get_session()
    try:
        count = session.query(DocumentChunk).filter(
            DocumentChunk.document_id == document_id,
            DocumentChunk.deleted_at.is_(None),
        ).update({DocumentChunk.meta_tags: metadata}, synchronize_session=False)
        session.commit()
        return count
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def vector_search(
    query_embedding: list[float],
    top_k: int = 5,
    document_ids: list[str] | None = None,
    metadata_filter: dict | None = None,
) -> list[dict]:
    session = get_session()
    try:
        query = session.query(
            DocumentChunk,
            DocumentChunk.embedding.cosine_distance(query_embedding).label("distance"),
        )
        if document_ids:
            query = query.filter(DocumentChunk.document_id.in_(document_ids))
        if metadata_filter:
            # Only explicitly public chunks may bypass a role metadata filter.
            query = query.filter(or_(
                DocumentChunk.meta_tags.contains(metadata_filter),
                DocumentChunk.meta_tags.contains({"visibility": "public"}),
            ))
        query = query.filter(DocumentChunk.deleted_at.is_(None))
        # Fetch a wider pool because manuals often repeat the same running
        # header on every page. Deduplicate below before applying TopK.
        query = query.order_by("distance").limit(min(500, max(top_k * 20, top_k)))
        results = query.all()
        output = []
        seen_content: set[str] = set()
        for r in results:
            normalized = " ".join(r.DocumentChunk.content.split()).casefold()
            if normalized in seen_content:
                continue
            seen_content.add(normalized)
            output.append({
                "chunk_id": r.DocumentChunk.id,
                "document_id": r.DocumentChunk.document_id,
                "content": r.DocumentChunk.content,
                "document_name": r.DocumentChunk.document_name,
                "page_number": r.DocumentChunk.page_number,
                "heading": r.DocumentChunk.heading,
                "has_table": bool(r.DocumentChunk.has_table),
                "score": round(1 - r.distance, 4) if r.distance else 0,
            })
            if len(output) >= top_k:
                break
        return output
    finally:
        session.close()


def keyword_search(
    keywords: str,
    top_k: int = 5,
    document_ids: list[str] | None = None,
) -> list[dict]:
    session = get_session()
    try:
        ts_query = keywords.strip()
        document_clause = " AND document_id = ANY(:document_ids)" if document_ids else ""
        query = text(f"""
            SELECT id, document_id, content, document_name, page_number, heading, has_table,
                   ts_rank(to_tsvector('simple', content), plainto_tsquery('simple', :query)) AS rank
            FROM document_chunks
            WHERE to_tsvector('simple', content) @@ plainto_tsquery('simple', :query)
              AND deleted_at IS NULL
              {document_clause}
            ORDER BY rank DESC
            LIMIT :limit
        """)
        params = {"query": ts_query, "limit": top_k}
        if document_ids:
            params["document_ids"] = document_ids
        result = session.execute(query, params)
        return [
            {
                "chunk_id": row.id,
                "document_id": row.document_id,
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
        docs = session.query(Document).filter(Document.deleted_at.is_(None)).order_by(Document.created_at.desc()).all()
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


def search_chunks(query: str, top_k: int = 10) -> list[dict]:
    session = get_session()
    try:
        ts_query = query.strip()
        sql = text("""
            SELECT id, document_id, content, document_name, page_number, heading, has_table,
                   ts_rank(to_tsvector('simple', content), plainto_tsquery('simple', :query)) AS rank
            FROM document_chunks
            WHERE to_tsvector('simple', content) @@ plainto_tsquery('simple', :query)
               OR content ILIKE '%' || :raw_query || '%'
            ORDER BY rank DESC NULLS LAST
            LIMIT :limit
        """)
        result = session.execute(sql, {"query": ts_query, "raw_query": query, "limit": top_k})
        return [
            {
                "chunk_id": row.id,
                "document_id": row.document_id,
                "content": row.content[:300],
                "document_name": row.document_name,
                "page_number": row.page_number,
                "heading": row.heading,
                "has_table": bool(row.has_table),
                "score": round(float(row.rank) if row.rank else 0, 4),
            }
            for row in result
        ]
    finally:
        session.close()


def search_chunks_with_filter(
    query: str, top_k: int = 10, metadata_filter: dict | None = None,
    document_ids: list[str] | None = None,
) -> list[dict]:
    """
    带元数据过滤的全文搜索 — 用于岗位角色知识隔离

    避坑指南：
    1. metadata_filter 做 JSONB 包含查询，如 metadata @> '{"chip_platform":"ESP32"}'
    2. 空 filter 时退化为普通搜索
    3. 使用 GIN 索引加速 JSONB 查询
    """
    session = get_session()
    try:
        ts_query = query.strip()
        params = {"query": ts_query, "raw_query": query, "limit": top_k}
        document_clause = " AND document_id = ANY(:document_ids)" if document_ids else ""
        if document_ids:
            params["document_ids"] = document_ids

        if metadata_filter:
            import json as _json
            filter_json = _json.dumps(metadata_filter)
            sql = text(f"""
                SELECT id, document_id, content, document_name, page_number, heading, has_table,
                       ts_rank(to_tsvector('simple', content), plainto_tsquery('simple', :query)) AS rank
                FROM document_chunks
                WHERE (to_tsvector('simple', content) @@ plainto_tsquery('simple', :query)
                       OR content ILIKE '%' || :raw_query || '%')
                  AND (metadata @> CAST(:filter_json AS jsonb)
                       OR metadata @> '{{"visibility":"public"}}'::jsonb)
                  AND deleted_at IS NULL
                  {document_clause}
                ORDER BY rank DESC NULLS LAST
                LIMIT :limit
            """)
            params["filter_json"] = filter_json
        else:
            sql = text(f"""
                SELECT id, document_id, content, document_name, page_number, heading, has_table,
                       ts_rank(to_tsvector('simple', content), plainto_tsquery('simple', :query)) AS rank
                FROM document_chunks
                WHERE (to_tsvector('simple', content) @@ plainto_tsquery('simple', :query)
                   OR content ILIKE '%' || :raw_query || '%')
                  AND deleted_at IS NULL
                  {document_clause}
                ORDER BY rank DESC NULLS LAST
                LIMIT :limit
            """)

        result = session.execute(sql, params)
        return [
            {
                "chunk_id": row.id,
                "document_id": row.document_id,
                "content": row.content[:300],
                "document_name": row.document_name,
                "page_number": row.page_number,
                "heading": row.heading,
                "has_table": bool(row.has_table),
                "score": round(float(row.rank) if row.rank else 0, 4),
            }
            for row in result
        ]
    finally:
        session.close()


def _estimate_tokens(text: str) -> int:
    return len(text) // 2
