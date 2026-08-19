from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from storage.redis_cache import is_connected, clear_all_caches
from storage.pgvector_store import list_documents, get_document_chunks, get_session
from storage.models import SystemConfig
from api.auth_routes import get_current_user, require_admin
import config

router = APIRouter(prefix="/admin", tags=["系统管理"])


class SystemStatus(BaseModel):
    openai_configured: bool
    redis_connected: bool
    openai_model: str
    openai_base_url: str
    embedding_model: str
    chunk_size: int
    chunk_overlap: int
    top_k: int
    max_context_tokens: int
    temperature: float
    rerank_threshold: float
    similarity_threshold: float


class ConfigUpdate(BaseModel):
    openai_api_key: str | None = None
    openai_base_url: str | None = None
    openai_model: str | None = None
    embedding_model: str | None = None
    chunk_size: int | None = None
    chunk_overlap: int | None = None
    top_k: int | None = None
    rerank_threshold: float | None = Field(None, ge=0, le=1)
    similarity_threshold: float | None = Field(None, ge=0, le=1)
    max_context_tokens: int | None = None
    temperature: float | None = None


@router.get("/status", response_model=SystemStatus)
def system_status(user: dict = Depends(get_current_user)):
    return SystemStatus(
        openai_configured=bool(config.OPENAI_API_KEY),
        redis_connected=is_connected(),
        openai_model=config.OPENAI_MODEL,
        openai_base_url=config.OPENAI_BASE_URL,
        embedding_model=config.EMBEDDING_MODEL,
        chunk_size=config.CHUNK_SIZE,
        chunk_overlap=config.CHUNK_OVERLAP,
        top_k=config.TOP_K,
        max_context_tokens=config.MAX_CONTEXT_TOKENS,
        temperature=config.TEMPERATURE,
        rerank_threshold=config.RERANK_THRESHOLD,
        similarity_threshold=config.SIMILARITY_THRESHOLD,
    )


@router.put("/config")
def update_config(update: ConfigUpdate, admin: dict = Depends(require_admin)):
    changed = []
    if update.openai_api_key:
        config.OPENAI_API_KEY = update.openai_api_key
        changed.append("openai_api_key")
    if update.openai_base_url:
        config.OPENAI_BASE_URL = update.openai_base_url
        changed.append("openai_base_url")
    if update.openai_model:
        config.OPENAI_MODEL = update.openai_model
        changed.append("openai_model")
    if update.embedding_model:
        config.EMBEDDING_MODEL = update.embedding_model
        changed.append("embedding_model")
    if update.chunk_size:
        config.CHUNK_SIZE = update.chunk_size
        changed.append("chunk_size")
    if update.chunk_overlap is not None:
        config.CHUNK_OVERLAP = update.chunk_overlap
        changed.append("chunk_overlap")
    if update.top_k:
        config.TOP_K = update.top_k
        changed.append("top_k")
    if update.temperature is not None:
        config.TEMPERATURE = update.temperature
        changed.append("temperature")
    if update.max_context_tokens is not None:
        config.MAX_CONTEXT_TOKENS = update.max_context_tokens
        changed.append("max_context_tokens")
    if update.rerank_threshold is not None:
        config.RERANK_THRESHOLD = update.rerank_threshold
        changed.append("rerank_threshold")
    if update.similarity_threshold is not None:
        config.SIMILARITY_THRESHOLD = update.similarity_threshold
        changed.append("similarity_threshold")

    values = update.model_dump(exclude_none=True)
    session = get_session()
    try:
        with session.begin():
            for key, value in values.items():
                row = session.query(SystemConfig).filter_by(namespace="rag", config_key=key).with_for_update().first()
                if row:
                    row.value = {"value": value}
                    row.version += 1
                    row.updated_by = admin.get("sub", "")
                else:
                    session.add(SystemConfig(namespace="rag", config_key=key, value={"value": value}, updated_by=admin.get("sub", "")))
    finally:
        session.close()
    if any(key in changed for key in ("openai_api_key", "openai_base_url")):
        from rag.generator import reload_default_client
        from rag.embedding import reload_embedding_client
        reload_default_client()
        reload_embedding_client()
    return {"message": "配置已更新", "changed": changed}


@router.post("/cache/clear")
def clear_cache(admin: dict = Depends(require_admin)):
    clear_all_caches()
    return {"message": "缓存已清除"}


@router.get("/stats")
def system_stats(user: dict = Depends(get_current_user)):
    docs = list_documents()
    total_chunks = 0
    total_pages = 0
    for d in docs:
        total_chunks += d["chunk_count"]
        total_pages += d["total_pages"]
    return {
        "document_count": len(docs),
        "total_chunks": total_chunks,
        "total_pages": total_pages,
        "redis_connected": is_connected(),
    }
