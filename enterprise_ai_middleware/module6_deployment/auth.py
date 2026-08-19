"""
JWT 鉴权模块。

避坑指南：
1. JWT_SECRET 必须从环境变量读取，绝不能硬编码；
2. access_token 过期时间建议 30min-2h，过期后用 refresh_token 刷新；
3. 生产环境建议使用非对称加密（RS256），此处为简化使用 HS256；
4. sub 字段存储用户标识，role 用于权限控制。
"""

import os
import time
import logging
from typing import Any
from datetime import datetime, timedelta
import jwt
from enterprise_ai_middleware import global_config

logger = logging.getLogger(__name__)

SECRET = global_config.deploy.jwt_secret
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60
REFRESH_TOKEN_EXPIRE_DAYS = 7


def create_token(
    user_id: str,
    role: str = "user",
    expire_minutes: int | None = None,
) -> dict[str, str]:
    """
    创建 JWT access_token + refresh_token。

    Args:
        user_id: 用户唯一标识
        role: 用户角色（admin/user/readonly）
        expire_minutes: access_token 过期时间（分钟），默认 60 分钟

    Returns:
        {"access_token": "...", "refresh_token": "...", "token_type": "bearer"}
    """
    now = datetime.utcnow()
    access_expire = now + timedelta(minutes=expire_minutes or ACCESS_TOKEN_EXPIRE_MINUTES)
    refresh_expire = now + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)

    access_payload = {
        "sub": user_id,
        "role": role,
        "type": "access",
        "iat": now,
        "exp": access_expire,
    }
    refresh_payload = {
        "sub": user_id,
        "role": role,
        "type": "refresh",
        "iat": now,
        "exp": refresh_expire,
    }

    access_token = jwt.encode(access_payload, SECRET, algorithm=ALGORITHM)
    refresh_token = jwt.encode(refresh_payload, SECRET, algorithm=ALGORITHM)

    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
    }


def verify_token(token: str) -> dict[str, Any]:
    """
    验证 JWT token，返回 payload。

    Raises:
        jwt.ExpiredSignatureError: token 已过期
        jwt.InvalidTokenError: token 无效
    """
    try:
        payload = jwt.decode(token, SECRET, algorithms=[ALGORITHM])
        if payload.get("type") != "access":
            raise jwt.InvalidTokenError("Token 类型错误，需要 access_token")
        return payload
    except jwt.ExpiredSignatureError:
        raise
    except jwt.InvalidTokenError as e:
        raise


def refresh_access_token(refresh_token: str) -> dict[str, str]:
    """使用 refresh_token 刷新 access_token。"""
    try:
        payload = jwt.decode(refresh_token, SECRET, algorithms=[ALGORITHM])
        if payload.get("type") != "refresh":
            raise jwt.InvalidTokenError("Token 类型错误，需要 refresh_token")
        return create_token(
            user_id=payload["sub"],
            role=payload.get("role", "user"),
        )
    except jwt.ExpiredSignatureError:
        raise
    except jwt.InvalidTokenError as e:
        raise