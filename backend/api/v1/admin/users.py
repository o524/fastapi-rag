"""
管理端 — 用户 CRUD + 角色分配

避坑指南：
1. 管理员不能删除自己
2. 修改角色时需校验角色名是否在 ROLES 白名单内
3. 密码哈希用 sha256，生产环境应升级为 bcrypt
"""
import uuid
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from backend.core.security import require_admin, hash_password
from storage.pgvector_store import get_session
from storage.models import User

router = APIRouter(prefix="/users", tags=["管理端-用户管理"])
ROLES = ["admin", "user", "viewer"]

class UserCreate(BaseModel):
    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=6)
    role: str = "user"
    display_name: str = ""
    email: str = ""

class UserUpdate(BaseModel):
    username: str | None = None
    password: str | None = None
    role: str | None = None
    display_name: str | None = None
    email: str | None = None
    is_active: bool | None = None

@router.get("", dependencies=[Depends(require_admin)])
def list_users():
    session = get_session()
    try:
        users = session.query(User).all()
        return [
            {
                "id": u.id, "username": u.username, "role": u.role,
                "display_name": u.display_name, "email": u.email,
                "is_active": u.is_active, "created_at": str(u.created_at),
            }
            for u in users
        ]
    finally:
        session.close()

@router.post("", dependencies=[Depends(require_admin)])
def create_user(req: UserCreate):
    if req.role not in ROLES:
        raise HTTPException(status_code=400, detail=f"无效角色，可选: {ROLES}")
    session = get_session()
    try:
        existing = session.query(User).filter(User.username == req.username).first()
        if existing:
            raise HTTPException(status_code=409, detail="用户名已存在")
        user = User(
            id=uuid.uuid4().hex,
            username=req.username,
            password_hash=hash_password(req.password),
            role=req.role,
            display_name=req.display_name,
            email=req.email,
        )
        session.add(user)
        session.commit()
        return {"message": "用户已创建", "id": user.id}
    finally:
        session.close()

@router.put("/{user_id}", dependencies=[Depends(require_admin)])
def update_user(user_id: str, req: UserUpdate):
    if req.role and req.role not in ROLES:
        raise HTTPException(status_code=400, detail=f"无效角色，可选: {ROLES}")
    session = get_session()
    try:
        user = session.query(User).filter(User.id == user_id).first()
        if not user:
            raise HTTPException(status_code=404, detail="用户不存在")
        if req.password:
            user.password_hash = hash_password(req.password)
        for field in ["username", "role", "display_name", "email"]:
            v = getattr(req, field, None)
            if v is not None:
                setattr(user, field, v)
        if req.is_active is not None:
            user.is_active = req.is_active
        session.commit()
        return {"message": "用户已更新"}
    finally:
        session.close()

@router.delete("/{user_id}", dependencies=[Depends(require_admin)])
def delete_user(user_id: str, current_user: dict = Depends(require_admin)):
    if current_user["user_id"] == user_id:
        raise HTTPException(status_code=400, detail="不能删除自己")
    session = get_session()
    try:
        user = session.query(User).filter(User.id == user_id).first()
        if not user:
            raise HTTPException(status_code=404, detail="用户不存在")
        session.delete(user)
        session.commit()
        return {"message": "用户已删除"}
    finally:
        session.close()