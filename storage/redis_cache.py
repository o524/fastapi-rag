import json
import hashlib
import redis
import config


redis_client = redis.Redis.from_url(
    config.REDIS_URL,
    decode_responses=True,
    socket_connect_timeout=5,
    socket_timeout=5,
)


def cache_embedding(text: str, embedding: list[float]) -> bool:
    key = f"emb:{hashlib.md5(text.encode()).hexdigest()}"
    try:
        redis_client.setex(key, config.CACHE_TTL, json.dumps(embedding))
        return True
    except redis.RedisError:
        return False


def get_cached_embedding(text: str) -> list[float] | None:
    key = f"emb:{hashlib.md5(text.encode()).hexdigest()}"
    try:
        data = redis_client.get(key)
        if data:
            return json.loads(data)
    except redis.RedisError:
        pass
    return None


def cache_query_result(query: str, result: dict) -> bool:
    key = f"query:{hashlib.md5(query.encode()).hexdigest()}"
    try:
        redis_client.setex(key, config.CACHE_TTL, json.dumps(result, ensure_ascii=False))
        return True
    except redis.RedisError:
        return False


def get_cached_query_result(query: str) -> dict | None:
    key = f"query:{hashlib.md5(query.encode()).hexdigest()}"
    try:
        data = redis_client.get(key)
        if data:
            return json.loads(data)
    except redis.RedisError:
        pass
    return None


def save_session(session_id: str, data: dict, ttl: int = 7200):
    key = f"session:{session_id}"
    try:
        redis_client.setex(key, ttl, json.dumps(data, ensure_ascii=False))
    except redis.RedisError:
        pass


def get_session(session_id: str) -> dict | None:
    key = f"session:{session_id}"
    try:
        data = redis_client.get(key)
        if data:
            return json.loads(data)
    except redis.RedisError:
        pass
    return None


def delete_session(session_id: str):
    key = f"session:{session_id}"
    try:
        redis_client.delete(key)
    except redis.RedisError:
        pass


def clear_all_caches():
    try:
        for key in redis_client.scan_iter("emb:*"):
            redis_client.delete(key)
        for key in redis_client.scan_iter("query:*"):
            redis_client.delete(key)
    except redis.RedisError:
        pass


def is_connected() -> bool:
    try:
        return redis_client.ping()
    except redis.RedisError:
        return False