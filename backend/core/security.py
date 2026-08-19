"""
核心安全模块：JWT 签发/校验 + RBAC 权限装饰器

避坑指南：
1. 不要在 Depends 中直接抛 HTTPException，FastAPI 会自动处理
2. role 字段必须在 JWT payload 中，不要在每次请求时查数据库
3. 权限校验应使用 Depends 链式调用，而非中间件
"""
import hashlib
import logging
from datetime import datetime, timedelta
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

import config

logger = logging.getLogger(__name__)
security_scheme = HTTPBearer(auto_error=False)

# ============================================================
# JWT 核心
# ============================================================

def create_token(username: str, role: str, user_id: str) -> str:
    payload = {
        "sub": username,
        "role": role,
        "user_id": user_id,
        "iat": datetime.utcnow(),
        "exp": datetime.utcnow() + timedelta(hours=config.JWT_EXPIRE_HOURS),
    }
    return jwt.encode(payload, config.JWT_SECRET, algorithm=config.JWT_ALGORITHM)

def verify_token(token: str) -> dict:
    try:
        return jwt.decode(token, config.JWT_SECRET, algorithms=[config.JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="令牌已过期")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="无效令牌")

def hash_password(pw: str) -> str:
    return hashlib.sha256(pw.encode()).hexdigest()

# ============================================================
# RBAC 权限模型 — FastAPI Depends 链式调用
# ============================================================

def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(security_scheme)]
) -> dict:
    if credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="请先登录")
    return verify_token(credentials.credentials)

def require_role(*allowed_roles: str):
    """
    工厂函数，返回一个 Depends 可调用对象。
    用法: Depends(require_role("admin", "user"))
    """
    def _check(user: dict = Depends(get_current_user)) -> dict:
        if user.get("role") not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"权限不足，需要角色: {', '.join(allowed_roles)}",
            )
        return user
    return _check

# 快捷别名
require_admin = require_role("admin")
require_user = require_role("admin", "user")
require_any = require_role("admin", "user", "viewer")