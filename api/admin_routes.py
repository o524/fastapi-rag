from fastapi import APIRouter
from pydantic import BaseModel
from storage.redis_cache import is_connected, clear_all_caches
from storage.pgvector_store import list_documents, get_document_chunks
import config

router = APIRouter(prefix="/admin", tags=["系统管理"])


class SystemStatus(BaseModel):
    openai_configured: bool
    redis_connected: bool
    openai_model: str
    embedding_model: str
    chunk_size: int
    chunk_overlap: int
    top_k: int
    max_context_tokens: int
    temperature: float


class ConfigUpdate(BaseModel):
    openai_api_key: str | None = None
    openai_base_url: str | None = None
    openai_model: str | None = None
    embedding_model: str | None = None
    chunk_size: int | None = None
    top_k: int | None = None
    temperature: float | None = None


@router.get("/status", response_model=SystemStatus)
def system_status():
    return SystemStatus(
        openai_configured=bool(config.OPENAI_API_KEY),
        redis_connected=is_connected(),
        openai_model=config.OPENAI_MODEL,
        embedding_model=config.EMBEDDING_MODEL,
        chunk_size=config.CHUNK_SIZE,
        chunk_overlap=config.CHUNK_OVERLAP,
        top_k=config.TOP_K,
        max_context_tokens=config.MAX_CONTEXT_TOKENS,
        temperature=config.TEMPERATURE,
    )


@router.put("/config")
def update_config(update: ConfigUpdate):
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
    if update.top_k:
        config.TOP_K = update.top_k
        changed.append("top_k")
    if update.temperature is not None:
        config.TEMPERATURE = update.temperature
        changed.append("temperature")
    return {"message": "配置已更新", "changed": changed}


@router.post("/cache/clear")
def clear_cache():
    clear_all_caches()
    return {"message": "缓存已清除"}


@router.get("/stats")
def system_stats():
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