from pgvector.sqlalchemy import Vector
from sqlalchemy import Column, String, Integer, Text, DateTime, Index, func
from sqlalchemy.orm import DeclarativeBase
import uuid


class Base(DeclarativeBase):
    pass


class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    id = Column(String(64), primary_key=True, default=lambda: uuid.uuid4().hex)
    document_id = Column(String(64), nullable=False, index=True)
    document_name = Column(String(256), nullable=False)
    chunk_index = Column(Integer, nullable=False)
    content = Column(Text, nullable=False)
    content_hash = Column(String(64), nullable=False)
    embedding = Column(Vector(1536), nullable=False)
    page_number = Column(Integer, default=0)
    heading = Column(String(512), default="")
    has_table = Column(Integer, default=0)
    token_count = Column(Integer, default=0)
    created_at = Column(DateTime, default=func.now())

    __table_args__ = (
        Index("idx_document_id", "document_id"),
        Index(
            "idx_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 200},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )


class Conversation(Base):
    __tablename__ = "conversations"

    id = Column(String(64), primary_key=True, default=lambda: uuid.uuid4().hex)
    session_id = Column(String(64), nullable=False, index=True)
    role = Column(String(16), nullable=False)
    content = Column(Text, nullable=False)
    turn_index = Column(Integer, nullable=False)
    created_at = Column(DateTime, default=func.now())

    __table_args__ = (Index("idx_session_turn", "session_id", "turn_index"),)


class Document(Base):
    __tablename__ = "documents"

    id = Column(String(64), primary_key=True, default=lambda: uuid.uuid4().hex)
    name = Column(String(256), nullable=False)
    file_path = Column(String(512), nullable=False)
    total_pages = Column(Integer, default=0)
    chunk_count = Column(Integer, default=0)
    status = Column(String(32), default="pending")
    created_at = Column(DateTime, default=func.now())