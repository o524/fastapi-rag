"""Embedding client resolved from the persisted active model configuration."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from openai import APIStatusError, OpenAI

import config
from storage.redis_cache import cache_embedding, get_cached_embedding

MODEL_CONFIGS_FILE = Path(__file__).resolve().parent.parent / "model_configs.json"


class EmbeddingConfigurationError(RuntimeError):
    """The selected provider cannot produce a pgvector-compatible vector."""


def _active_embedding_config() -> tuple[str, str, str]:
    # Celery and Uvicorn are separate processes. Reading this small persisted
    # file makes admin model switches visible to the worker without a restart.
    try:
        rows = json.loads(MODEL_CONFIGS_FILE.read_text(encoding="utf-8"))
        active = next((row for row in rows if row.get("is_active")), None)
        if active:
            values = tuple(str(active.get(key) or "").strip() for key in ("api_key", "base_url", "embedding_model"))
            if all(values):
                return values
    except (OSError, ValueError, TypeError):
        pass
    if not config.OPENAI_API_KEY or not config.OPENAI_BASE_URL or not config.EMBEDDING_MODEL:
        raise EmbeddingConfigurationError(
            "Embedding 未配置：请在后台模型管理中填写 Base URL、API Key 和 Embedding 模型并启用。"
        )
    return config.OPENAI_API_KEY, config.OPENAI_BASE_URL, config.EMBEDDING_MODEL


def _client_and_model() -> tuple[OpenAI, str, str]:
    api_key, base_url, model = _active_embedding_config()
    namespace = hashlib.sha256(f"{base_url}|{model}".encode()).hexdigest()[:16]
    return OpenAI(api_key=api_key, base_url=base_url), model, namespace


def reload_embedding_client() -> None:
    """Compatibility hook; clients are now resolved dynamically."""


def _provider_error(exc: APIStatusError) -> EmbeddingConfigurationError:
    if exc.status_code == 403:
        message = "Embedding 服务返回 403（地区限制或 API Key 无权限）"
    elif exc.status_code == 404:
        message = "Embedding 接口或模型不存在（请确认服务支持 /v1/embeddings）"
    else:
        message = f"Embedding 服务请求失败（HTTP {exc.status_code}）"
    return EmbeddingConfigurationError(f"{message}；请在后台启用可用的 Embedding 供应商后重试。")


def _validate_dimension(embedding: list[float]) -> None:
    if len(embedding) != config.VECTOR_DIM:
        raise EmbeddingConfigurationError(
            f"Embedding 维度为 {len(embedding)}，数据库要求 {config.VECTOR_DIM}；"
            "请选择维度匹配的模型，或迁移 pgvector 字段。"
        )


def get_embedding(text: str) -> list[float]:
    client, model, namespace = _client_and_model()
    cached = get_cached_embedding(text, namespace=namespace)
    if cached:
        return cached
    try:
        embedding = client.embeddings.create(model=model, input=text).data[0].embedding
    except APIStatusError as exc:
        raise _provider_error(exc) from exc
    _validate_dimension(embedding)
    cache_embedding(text, embedding, namespace=namespace)
    return embedding


def get_embeddings_batch(texts: list[str], batch_size: int = 100) -> list[list[float]]:
    if not texts:
        return []
    client, model, namespace = _client_and_model()
    embeddings: list[list[float]] = [[] for _ in texts]
    uncached: list[tuple[int, str]] = []
    for index, value in enumerate(texts):
        cached = get_cached_embedding(value, namespace=namespace)
        if cached:
            embeddings[index] = cached
        else:
            uncached.append((index, value))
    for start in range(0, len(uncached), batch_size):
        batch = uncached[start : start + batch_size]
        try:
            response = client.embeddings.create(model=model, input=[value for _, value in batch])
        except APIStatusError as exc:
            raise _provider_error(exc) from exc
        if len(response.data) != len(batch):
            raise EmbeddingConfigurationError("Embedding 服务返回的向量数量与输入数量不一致。")
        for (index, value), data in zip(batch, response.data):
            _validate_dimension(data.embedding)
            embeddings[index] = data.embedding
            cache_embedding(value, data.embedding, namespace=namespace)
    return embeddings
