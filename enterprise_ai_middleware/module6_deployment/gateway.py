"""
OpenAI-compatible API 网关。

功能：
1. 代理 vLLM 推理服务，提供 OpenAI-compatible API
2. JWT 鉴权
3. Token 消耗统计（prompt_tokens + completion_tokens）
4. 基于 Redis 的简单限流

避坑指南：
1. 网关层不做模型推理，只做鉴权、限流、统计、转发；
2. 限流使用 Redis 滑动窗口，避免单机内存限流在多实例下失效；
3. Token 统计从 /v1/chat/completions 的 usage 字段提取，非侵入式；
4. 生产环境应接入 Prometheus + Grafana 做监控告警。
"""

import time
import logging
import hashlib
from typing import Any
from fastapi import FastAPI, Request, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
import httpx
from enterprise_ai_middleware import global_config
from enterprise_ai_middleware.module6_deployment.auth import verify_token, create_token, refresh_access_token

logger = logging.getLogger(__name__)

app = FastAPI(title="Enterprise AI API Gateway", version="1.0.0")
security = HTTPBearer()

# vLLM 后端地址
VLLM_BASE_URL = "http://localhost:8001/v1"

# Token 消耗统计（内存存储，生产环境用 Redis/DB）
token_stats: dict[str, dict[str, int]] = {}


# ------------------------------------------------------------------
# CORS 中间件
# ------------------------------------------------------------------
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ------------------------------------------------------------------
# Redis 限流（带降级策略）
# ------------------------------------------------------------------
def get_rate_limiter():
    """
    获取限流器。
    优先使用 Redis，不可用时降级为内存限流。
    """
    try:
        import redis
        r = redis.Redis.from_url(
            "redis://localhost:6379",
            socket_connect_timeout=2,
            decode_responses=True,
        )
        r.ping()
        return RedisRateLimiter(r)
    except Exception:
        logger.warning("Redis 不可用，降级为内存限流（仅适用于单实例）")
        return MemoryRateLimiter()


class RedisRateLimiter:
    """基于 Redis 的滑动窗口限流器。"""

    def __init__(self, client):
        self.client = client
        self.window_seconds = 60
        self.max_requests = global_config.deploy.rate_limit_per_minute

    def is_allowed(self, user_id: str) -> bool:
        key = f"rate_limit:{user_id}"
        now = time.time()
        window_start = now - self.window_seconds
        try:
            pipe = self.client.pipeline()
            pipe.zremrangebyscore(key, 0, window_start)
            pipe.zcard(key)
            pipe.zadd(key, {str(now): now})
            pipe.expire(key, self.window_seconds + 1)
            _, count, _, _ = pipe.execute()
            return count < self.max_requests
        except Exception:
            return True


class MemoryRateLimiter:
    """内存限流器（降级用）。"""

    def __init__(self):
        self.window_seconds = 60
        self.max_requests = global_config.deploy.rate_limit_per_minute
        self._requests: dict[str, list[float]] = {}

    def is_allowed(self, user_id: str) -> bool:
        now = time.time()
        window_start = now - self.window_seconds
        record = self._requests.get(user_id, [])
        record = [t for t in record if t > window_start]
        if len(record) < self.max_requests:
            record.append(now)
            self._requests[user_id] = record
            return True
        return False


rate_limiter = get_rate_limiter()


# ------------------------------------------------------------------
# 鉴权依赖
# ------------------------------------------------------------------
async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> dict[str, Any]:
    """验证 JWT 并提取用户信息。"""
    try:
        payload = verify_token(credentials.credentials)
        return payload
    except Exception as e:
        raise HTTPException(status_code=401, detail=f"鉴权失败: {str(e)}")


async def check_rate_limit(
    request: Request,
    user: dict = Depends(get_current_user),
) -> None:
    """检查请求频率限制。"""
    user_id = user.get("sub", "anonymous")
    if not rate_limiter.is_allowed(user_id):
        raise HTTPException(
            status_code=429,
            detail=f"请求过于频繁，每分钟限制 {global_config.deploy.rate_limit_per_minute} 次",
        )


# ------------------------------------------------------------------
# API 路由
# ------------------------------------------------------------------

@app.post("/v1/auth/login")
async def login(username: str, password: str):
    """
    用户登录，返回 JWT token。
    生产环境应接入 LDAP/OAuth2/SSO。
    """
    # 示例：简化认证逻辑
    if username == "admin" and password == "admin123":
        return create_token(user_id=username, role="admin")
    elif username == "user" and password == "user123":
        return create_token(user_id=username, role="user")
    raise HTTPException(status_code=401, detail="用户名或密码错误")


@app.post("/v1/auth/refresh")
async def refresh_token(refresh_token: str):
    """刷新 access_token。"""
    try:
        return refresh_access_token(refresh_token)
    except Exception as e:
        raise HTTPException(status_code=401, detail=f"Token 刷新失败: {str(e)}")


@app.post("/v1/chat/completions")
async def chat_completions(
    request: Request,
    user: dict = Depends(check_rate_limit),
):
    """
    OpenAI-compatible Chat Completions 接口。
    转发到 vLLM 后端，并统计 token 消耗。
    """
    body = await request.json()
    headers = {"Content-Type": "application/json"}

    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            response = await client.post(
                f"{VLLM_BASE_URL}/chat/completions",
                json=body,
                headers=headers,
            )
            data = response.json()

            # 统计 token 消耗
            if "usage" in data:
                usage = data["usage"]
                user_id = user.get("sub", "anonymous")
                current = token_stats.get(user_id, {"prompt_tokens": 0, "completion_tokens": 0, "total_requests": 0})
                current["prompt_tokens"] += usage.get("prompt_tokens", 0)
                current["completion_tokens"] += usage.get("completion_tokens", 0)
                current["total_requests"] += 1
                token_stats[user_id] = current

            return data
    except httpx.ConnectError:
        raise HTTPException(status_code=503, detail="vLLM 推理服务不可用")
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="推理服务超时")


@app.get("/v1/models")
async def list_models(user: dict = Depends(get_current_user)):
    """列出可用模型。"""
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(f"{VLLM_BASE_URL}/models")
            return response.json()
    except Exception:
        raise HTTPException(status_code=503, detail="vLLM 服务不可用")


@app.get("/v1/stats/tokens")
async def get_token_stats(user: dict = Depends(get_current_user)):
    """获取 Token 消耗统计（仅管理员）。"""
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="仅管理员可查看统计")
    return {
        "users": token_stats,
        "total_prompt_tokens": sum(s["prompt_tokens"] for s in token_stats.values()),
        "total_completion_tokens": sum(s["completion_tokens"] for s in token_stats.values()),
        "total_requests": sum(s["total_requests"] for s in token_stats.values()),
    }


@app.get("/v1/health")
async def health_check():
    """健康检查。"""
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(f"{VLLM_BASE_URL}/models")
            vllm_status = "healthy" if resp.status_code == 200 else "unhealthy"
    except Exception:
        vllm_status = "unreachable"

    return {
        "status": "ok",
        "vllm": vllm_status,
        "rate_limiter": "redis" if isinstance(rate_limiter, RedisRateLimiter) else "memory",
    }


@app.get("/v1/checklist")
async def get_checklist(user: dict = Depends(get_current_user)):
    """
    获取企业级大模型落地自查清单。
    仅管理员可访问。
    """
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="仅管理员可查看自查清单")
    try:
        from enterprise_ai_middleware.module6_deployment.checklist import EnterpriseChecklist
        checklist = EnterpriseChecklist()
        report = checklist.generate()
        return report
    except ImportError as e:
        raise HTTPException(status_code=500, detail=f"自查清单模块加载失败: {str(e)}")


@app.get("/v1/checklist/markdown")
async def get_checklist_markdown(user: dict = Depends(get_current_user)):
    """
    获取 Markdown 格式的自查清单。
    仅管理员可访问。
    """
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="仅管理员可查看自查清单")
    try:
        from enterprise_ai_middleware.module6_deployment.checklist import EnterpriseChecklist
        from fastapi.responses import PlainTextResponse
        checklist = EnterpriseChecklist()
        report = checklist.generate()
        return PlainTextResponse(content=checklist.to_markdown(report), media_type="text/markdown")
    except ImportError as e:
        raise HTTPException(status_code=500, detail=f"自查清单模块加载失败: {str(e)}")


@app.get("/v1/roles")
async def list_roles(user: dict = Depends(get_current_user)):
    """列出所有可用的岗位角色定义。"""
    try:
        from enterprise_ai_middleware.module2_rag.role_rag_bridge import role_rag_bridge
        return {"roles": role_rag_bridge.get_all_roles()}
    except ImportError:
        return {"roles": []}


@app.get("/v1/roles/{role}/filter")
async def get_role_filter(role: str, user: dict = Depends(get_current_user)):
    """获取指定岗位角色的 RAG 过滤配置。"""
    try:
        from enterprise_ai_middleware.module2_rag.role_rag_bridge import get_role_rag_filter
        return get_role_rag_filter(role)
    except ImportError:
        return {"error": "RAG 桥接模块未加载"}


# ------------------------------------------------------------------
# 启动方式
# ------------------------------------------------------------------
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)