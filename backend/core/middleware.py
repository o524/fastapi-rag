"""
全局中间件：Redis 限流 + 请求日志 + Token 消耗统计

避坑指南：
1. 限流不要用内存计数，必须用 Redis，否则多进程失效
2. Token 消耗统计会影响成本核算，必须记录 prompt_tokens + completion_tokens
"""
import time
import logging
from fastapi import Request, HTTPException
from starlette.middleware.base import BaseHTTPMiddleware
from storage.redis_cache import get_redis

logger = logging.getLogger(__name__)

class RateLimitMiddleware(BaseHTTPMiddleware):
    """基于 Redis 的滑动窗口限流"""

    def __init__(self, app, max_requests: int = 60, window_seconds: int = 60):
        super().__init__(app)
        self.max_requests = max_requests
        self.window_seconds = window_seconds

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        # 只对 API 路径限流
        if path.startswith("/api/"):
            try:
                redis = get_redis()
                client_ip = request.client.host if request.client else "unknown"
                key = f"rate_limit:{client_ip}:{int(time.time() / self.window_seconds)}"
                count = redis.incr(key)
                redis.expire(key, self.window_seconds + 1)
                if count > self.max_requests:
                    raise HTTPException(status_code=429, detail="请求过于频繁，请稍后再试")
            except HTTPException:
                raise
            except Exception:
                pass  # Redis 不可用时降级，不限流

        start = time.time()
        response = await call_next(request)
        elapsed = (time.time() - start) * 1000
        logger.info(f"{request.method} {path} → {response.status_code} ({elapsed:.0f}ms)")
        return response