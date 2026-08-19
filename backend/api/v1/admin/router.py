"""
v1 路由聚合器 — 所有 API 统一前缀 /api/v1

避坑指南：
1. admin 和 user 路由必须分开注册，前缀不同
2. 路由注册顺序：先注册具体路由，再注册通用路由
3. 永远不要在 mount() 之后注册路由，否则 404
"""
from fastapi import APIRouter
from backend.api.v1.admin import users as admin_users
from backend.api.v1.admin import models as admin_models
from backend.api.v1.admin import system as admin_system
from backend.api.v1.user import chat as user_chat
from backend.api.v1.user import export as user_export
from backend.api.v1.user import settings as user_settings

# 管理员路由组
admin_router = APIRouter(prefix="/admin")
admin_router.include_router(admin_users.router)
admin_router.include_router(admin_models.router)
admin_router.include_router(admin_system.router)

# 用户路由组
user_router = APIRouter(prefix="/user")
user_router.include_router(user_chat.router)
user_router.include_router(user_export.router)
user_router.include_router(user_settings.router)

# 聚合到 v1
v1_router = APIRouter(prefix="/api/v1")
v1_router.include_router(admin_router)
v1_router.include_router(user_router)