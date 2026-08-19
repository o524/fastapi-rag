"""
用户端 — 个人设置（偏好模型 + 引用格式）

避坑指南：
1. 用户只能选择管理员已授权的模型
2. 引用格式偏好存在 Redis，key 为 user:{user_id}:settings
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from backend.core.security import require_user
from backend.services.model_router import model_router
from storage.redis_cache import get_redis

router = APIRouter(prefix="/settings", tags=["用户端-设置"])

class UserSettings(BaseModel):
    preferred_model: str = ""
    citation_format: str = "number"  # number / author_year / inline
    show_sources: bool = True
    language: str = "zh"
    stream_mode: bool = True
    top_k: int = 5

@router.get("")
def get_settings(user: dict = Depends(require_user)):
    redis = get_redis()
    key = f"user:{user['user_id']}:settings"
    data = redis.hgetall(key) if redis else {}
    defaults = UserSettings().model_dump()
    return {k: data.get(k, str(v)) for k, v in defaults.items()}

@router.put("")
def update_settings(req: UserSettings, user: dict = Depends(require_user)):
    redis = get_redis()
    if redis:
        key = f"user:{user['user_id']}:settings"
        redis.hset(key, mapping=req.model_dump())
    return {"message": "设置已保存"}

@router.get("/models/available")
def available_models(user: dict = Depends(require_user)):
    """返回用户可用的模型列表"""
    models = model_router.list_models()
    return [m for m in models if m.get("has_key")]