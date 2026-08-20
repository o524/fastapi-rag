import json
import hashlib
import logging
import redis
import config

logger = logging.getLogger(__name__)

# 懒加载：不在模块级别创建连接，防止 Redis 不可用时服务无法启动
_redis_client: redis.Redis | None = None
_redis_available: bool | None = None


def _get_client() -> redis.Redis | None:
    """懒加载 Redis 客户端，失败时返回 None 而不抛出异常。"""
    global _redis_client, _redis_available
    if _redis_available is False:
        return None
    if _redis_client is not None:
        try:
            _redis_client.ping()
            return _redis_client
        except redis.RedisError:
            _redis_client = None
    try:
        _redis_client = redis.Redis.from_url(
            config.REDIS_URL,
            decode_responses=True,
            socket_connect_timeout=3,
            socket_timeout=3,
        )
        _redis_client.ping()
        _redis_available = True
        return _redis_client
    except redis.RedisError as e:
        _redis_available = False
        _redis_client = None
        logger.warning(f"Redis 连接失败，缓存功能不可用: {e}")
        return None


def _embedding_key(text: str, namespace: str = "default") -> str:
    digest = hashlib.sha256(f"{namespace}\0{text}".encode()).hexdigest()
    return f"emb:{digest}"


def cache_embedding(text: str, embedding: list[float], namespace: str = "default") -> bool:
    client = _get_client()
    if client is None:
        return False
    key = _embedding_key(text, namespace)
    try:
        client.setex(key, config.CACHE_TTL, json.dumps(embedding))
        return True
    except redis.RedisError:
        return False


def get_cached_embedding(text: str, namespace: str = "default") -> list[float] | None:
    client = _get_client()
    if client is None:
        return None
    key = _embedding_key(text, namespace)
    try:
        data = client.get(key)
        if data:
            return json.loads(data)
    except redis.RedisError:
        pass
    return None


def cache_query_result(query: str, result: dict) -> bool:
    client = _get_client()
    if client is None:
        return False
    key = f"query:{hashlib.md5(query.encode()).hexdigest()}"
    try:
        client.setex(key, config.CACHE_TTL, json.dumps(result, ensure_ascii=False))
        return True
    except redis.RedisError:
        return False


def get_cached_query_result(query: str) -> dict | None:
    client = _get_client()
    if client is None:
        return None
    key = f"query:{hashlib.md5(query.encode()).hexdigest()}"
    try:
        data = client.get(key)
        if data:
            return json.loads(data)
    except redis.RedisError:
        pass
    return None


def save_session(session_id: str, data: dict, ttl: int = 7200):
    client = _get_client()
    if client is None:
        return
    key = f"session:{session_id}"
    try:
        client.setex(key, ttl, json.dumps(data, ensure_ascii=False))
    except redis.RedisError:
        pass


def get_session(session_id: str) -> dict | None:
    client = _get_client()
    if client is None:
        return None
    key = f"session:{session_id}"
    try:
        data = client.get(key)
        if data:
            return json.loads(data)
    except redis.RedisError:
        pass
    return None


def delete_session(session_id: str):
    client = _get_client()
    if client is None:
        return
    key = f"session:{session_id}"
    try:
        client.delete(key)
    except redis.RedisError:
        pass


def clear_all_caches():
    client = _get_client()
    if client is None:
        return
    try:
        for key in client.scan_iter("emb:*"):
            client.delete(key)
        for key in client.scan_iter("query:*"):
            client.delete(key)
    except redis.RedisError:
        pass


def is_connected() -> bool:
    return _get_client() is not None


def get_redis() -> redis.Redis | None:
    """Return the shared lazy client for infrastructure components."""
    return _get_client()
