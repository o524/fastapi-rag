from pgvector.sqlalchemy import Vector
from sqlalchemy import Column, String, Integer, Text, DateTime, Index, func, Boolean, Float, ForeignKey, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase
import uuid


class Base(DeclarativeBase):
    pass


class Project(Base):
    __tablename__ = "projects"
    id = Column(String(64), primary_key=True, default=lambda: uuid.uuid4().hex)
    name = Column(String(128), nullable=False)
    description = Column(Text, default="")
    instructions = Column(Text, default="")
    owner_id = Column(String(64), nullable=False, index=True)
    settings = Column(JSONB, default=dict)
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())
    deleted_at = Column(DateTime, nullable=True, index=True)


class AgentApproval(Base):
    """Durable review record for project-agent file changes."""
    __tablename__ = "agent_approvals"

    id = Column(String(64), primary_key=True, default=lambda: uuid.uuid4().hex)
    project_id = Column(String(64), ForeignKey("projects.id"), nullable=False, index=True)
    requested_by = Column(String(64), nullable=False, index=True)
    role_key = Column(String(64), default="")
    request_text = Column(Text, nullable=False)
    proposed_changes = Column(JSONB, nullable=False, default=list)
    payload_hash = Column(String(64), nullable=False)
    status = Column(String(32), nullable=False, default="pending", index=True)
    approved_by = Column(String(64), default="")
    approved_at = Column(DateTime, nullable=True)
    applied_at = Column(DateTime, nullable=True)
    error_message = Column(Text, default="")
    created_at = Column(DateTime, default=func.now(), nullable=False)


class User(Base):
    """
    用户模型 — 支持特异性研发岗位角色

    角色字段 role 存储枚举值，如 esp32_dev / hc32_dev / rk3588_dev 等，
    与 config.ROLE_DEFINITIONS 的 key 一一对应。
    """
    __tablename__ = "users"

    id = Column(String(64), primary_key=True, default=lambda: uuid.uuid4().hex)
    username = Column(String(64), unique=True, nullable=False, index=True)
    password_hash = Column(String(256), nullable=False)
    role = Column(String(32), nullable=False, default="user")
    display_name = Column(String(128), default="")
    email = Column(String(256), default="")
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())
    deleted_at = Column(DateTime, nullable=True, index=True)


class DocumentChunk(Base):
    """
    文档分块模型 — 包含元数据标签，用于岗位角色过滤

    避坑指南：
    - metadata JSON 字段存储 {"chip_platform": "ESP32", "tech_stack": "FreeRTOS"}
    - 检索时通过 metadata 字段做 JSONB 查询，实现按岗位过滤
    """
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
    meta_tags = Column("metadata", JSONB, default=dict)
    created_at = Column(DateTime, default=func.now())
    deleted_at = Column(DateTime, nullable=True, index=True)

    __table_args__ = (
        Index("idx_document_id", "document_id"),
        Index(
            "idx_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 200},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        Index("idx_chunk_metadata", "metadata", postgresql_using="gin"),
    )


class Conversation(Base):
    __tablename__ = "conversations"

    id = Column(String(64), primary_key=True, default=lambda: uuid.uuid4().hex)
    session_id = Column(String(64), nullable=False, index=True)
    user_id = Column(String(64), default="", index=True)
    project_id = Column(String(64), default="", index=True)
    role = Column(String(16), nullable=False)
    content = Column(Text, nullable=False)
    turn_index = Column(Integer, nullable=False)
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())
    deleted_at = Column(DateTime, nullable=True, index=True)

    __table_args__ = (Index("idx_session_turn", "session_id", "turn_index"),)


class Document(Base):
    """
    文档模型 — 完整生命周期状态机

    避坑指南：
    1. status 流转：pending → parsing → success / failed
    2. parse_error 字段记录失败原因，前端可展示
    3. metadata 字段存储文档级标签，用于自动匹配岗位角色
    4. uploaded_by 记录上传者，用于审计
    """
    __tablename__ = "documents"

    id = Column(String(64), primary_key=True, default=lambda: uuid.uuid4().hex)
    name = Column(String(256), nullable=False)
    file_path = Column(String(512), nullable=False)
    file_size = Column(Integer, default=0)
    total_pages = Column(Integer, default=0)
    chunk_count = Column(Integer, default=0)
    status = Column(String(32), default="pending", index=True)
    parse_error = Column(Text, default="")
    parse_traceback = Column(Text, default="")
    parse_config = Column(JSONB, default=dict)
    parse_quality = Column(String(32), default="unknown")
    version = Column(Integer, default=1)
    meta_tags = Column("metadata", JSONB, default=dict)
    uploaded_by = Column(String(64), default="")
    project_id = Column(String(64), default="", index=True)
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())
    deleted_at = Column(DateTime, nullable=True, index=True)


class RoleSetting(Base):
    __tablename__ = "role_settings"

    id = Column(String(64), primary_key=True, default=lambda: uuid.uuid4().hex)
    role_key = Column(String(64), unique=True, nullable=False, index=True)
    name = Column(String(128), nullable=False)
    description = Column(Text, default="")
    metadata_filter = Column(JSONB, default=dict)
    prompt_suffix = Column(Text, default="")
    programming_style = Column(Text, default="")
    focus_areas = Column(Text, default="")
    considerations = Column(Text, default="")
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())
    deleted_at = Column(DateTime, nullable=True, index=True)


class SystemConfig(Base):
    __tablename__ = "system_configs"
    __table_args__ = (UniqueConstraint("namespace", "config_key", name="uq_system_config"),)
    id = Column(String(64), primary_key=True, default=lambda: uuid.uuid4().hex)
    namespace = Column(String(64), nullable=False, index=True)
    config_key = Column(String(128), nullable=False)
    value = Column(JSONB, nullable=False, default=dict)
    description = Column(Text, default="")
    version = Column(Integer, default=1)
    updated_by = Column(String(64), default="")
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())


class LLMProvider(Base):
    __tablename__ = "llm_providers"
    id = Column(String(64), primary_key=True, default=lambda: uuid.uuid4().hex)
    name = Column(String(128), nullable=False)
    provider = Column(String(64), nullable=False, default="custom")
    base_url = Column(String(512), nullable=False)
    encrypted_api_key = Column(Text, nullable=False, default="")
    model = Column(String(256), nullable=False)
    embedding_model = Column(String(256), default="")
    is_active = Column(Boolean, default=False, index=True)
    version = Column(Integer, default=1)
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())
    deleted_at = Column(DateTime, nullable=True, index=True)


class ParseJob(Base):
    __tablename__ = "parse_jobs"
    id = Column(String(64), primary_key=True, default=lambda: uuid.uuid4().hex)
    document_id = Column(String(64), ForeignKey("documents.id"), nullable=False, index=True)
    task_id = Column(String(128), unique=True, nullable=False, index=True)
    status = Column(String(32), default="pending", index=True)
    stage = Column(String(64), default="queued")
    progress = Column(Integer, default=0)
    attempt = Column(Integer, default=0)
    parse_config = Column(JSONB, default=dict)
    checkpoint = Column(JSONB, default=dict)
    error_type = Column(String(256), default="")
    error_message = Column(Text, default="")
    error_traceback = Column(Text, default="")
    quality = Column(String(32), default="unknown")
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now(), index=True)


class MessageVersion(Base):
    __tablename__ = "message_versions"
    __table_args__ = (UniqueConstraint("session_id", "turn_index", "version", name="uq_message_version"),)
    id = Column(String(64), primary_key=True, default=lambda: uuid.uuid4().hex)
    session_id = Column(String(64), nullable=False, index=True)
    user_id = Column(String(64), default="", index=True)
    parent_id = Column(String(64), nullable=True, index=True)
    role = Column(String(16), nullable=False)
    content = Column(Text, nullable=False, default="")
    turn_index = Column(Integer, nullable=False)
    version = Column(Integer, default=1)
    is_current = Column(Boolean, default=True, index=True)
    generation_status = Column(String(32), default="success", index=True)
    model_id = Column(String(64), default="")
    retrieval_snapshot = Column(JSONB, default=dict)
    token_usage = Column(JSONB, default=dict)
    error_message = Column(Text, default="")
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())


class MessageCitation(Base):
    __tablename__ = "message_citations"
    id = Column(String(64), primary_key=True, default=lambda: uuid.uuid4().hex)
    message_id = Column(String(64), ForeignKey("message_versions.id"), nullable=False, index=True)
    document_id = Column(String(64), ForeignKey("documents.id"), nullable=False, index=True)
    chunk_id = Column(String(64), ForeignKey("document_chunks.id"), nullable=False, index=True)
    quote = Column(Text, default="")
    relevance_score = Column(Float, default=0)
    order_index = Column(Integer, default=0)
    is_corrected = Column(Boolean, default=False)
    corrected_by = Column(String(64), default="")
    created_at = Column(DateTime, default=func.now())


class CitationCorrection(Base):
    __tablename__ = "citation_corrections"
    id = Column(String(64), primary_key=True, default=lambda: uuid.uuid4().hex)
    message_id = Column(String(64), ForeignKey("message_versions.id"), nullable=False, index=True)
    original_citation_id = Column(String(64), nullable=True)
    corrected_document_id = Column(String(64), nullable=False)
    corrected_chunk_id = Column(String(64), nullable=False)
    reason = Column(Text, nullable=False)
    corrected_by = Column(String(64), nullable=False)
    created_at = Column(DateTime, default=func.now())


class MessageFeedback(Base):
    __tablename__ = "message_feedback"
    __table_args__ = (UniqueConstraint("message_id", "user_id", name="uq_message_feedback_user"),)
    id = Column(String(64), primary_key=True, default=lambda: uuid.uuid4().hex)
    message_id = Column(String(64), nullable=False, index=True)
    user_id = Column(String(64), nullable=False, index=True)
    rating = Column(String(16), nullable=False)
    reasons = Column(JSONB, default=list)
    comment = Column(Text, default="")
    expected_answer = Column(Text, default="")
    status = Column(String(32), default="open", index=True)
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())


class TrainingSample(Base):
    __tablename__ = "training_samples"
    id = Column(String(64), primary_key=True, default=lambda: uuid.uuid4().hex)
    source_feedback_id = Column(String(64), unique=True, nullable=False, index=True)
    sample_type = Column(String(16), nullable=False)
    instruction = Column(Text, nullable=False)
    input_text = Column(Text, default="")
    output_text = Column(Text, nullable=False)
    meta_tags = Column("metadata", JSONB, default=dict)
    review_status = Column(String(32), default="pending", index=True)
    created_by = Column(String(64), nullable=False)
    created_at = Column(DateTime, default=func.now())
