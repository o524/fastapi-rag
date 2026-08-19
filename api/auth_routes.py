import hashlib
import uuid
import logging
from datetime import datetime, timedelta

import jwt
from fastapi import APIRouter, HTTPException, Depends, Header, Query
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, Field
from sqlalchemy import text

from storage.pgvector_store import get_session, get_engine
from storage.models import User, Base, RoleSetting
import config

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["认证与角色"])
security = HTTPBearer(auto_error=False)


def _hash_password(pw: str) -> str:
    return hashlib.sha256(pw.encode()).hexdigest()


def _ensure_user_table():
    engine = get_engine()
    Base.metadata.create_all(bind=engine, tables=[User.__table__])
    session = get_session()
    try:
        existing = session.execute(
            text("SELECT id FROM users WHERE username = :u"),
            {"u": config.DEFAULT_ADMIN_USERNAME},
        ).fetchone()
        if not existing:
            admin = User(
                username=config.DEFAULT_ADMIN_USERNAME,
                password_hash=_hash_password(config.DEFAULT_ADMIN_PASSWORD),
                role="admin",
                display_name="系统管理员",
                is_active=True,
            )
            session.add(admin)
            session.commit()
            logger.info(f"默认管理员已创建: {config.DEFAULT_ADMIN_USERNAME}")
    finally:
        session.close()


_ensure_user_table()


def create_token(username: str, role: str, user_id: str = "") -> str:
    payload = {
        "sub": username,
        "role": role,
        "user_id": user_id,
        "exp": datetime.utcnow() + timedelta(hours=config.JWT_EXPIRE_HOURS),
        "iat": datetime.utcnow(),
    }
    return jwt.encode(payload, config.JWT_SECRET, algorithm=config.JWT_ALGORITHM)


def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, config.JWT_SECRET, algorithms=[config.JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="令牌已过期，请重新登录")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="无效的令牌")


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
) -> dict:
    if credentials is None:
        raise HTTPException(status_code=401, detail="请提供认证令牌")
    payload = decode_token(credentials.credentials)
    session = get_session()
    try:
        user = session.query(User).filter(
            User.username == payload.get("sub"), User.is_active.is_(True), User.deleted_at.is_(None)
        ).first()
        if not user:
            raise HTTPException(status_code=401, detail="账号不存在、已禁用或已删除")
    finally:
        session.close()
    return payload


def require_admin(user: dict = Depends(get_current_user)) -> dict:
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="需要管理员权限")
    return user


def get_user_role_info(user: dict = Depends(get_current_user), override_role: str | None = None) -> dict:
    """
    返回 role_definition 供下游使用。
    优先使用 override_role（用户在前端选择的角色），否则使用 JWT 中的角色。
    同时尝试从数据库加载角色配置，失败则回退到 config.py。
    """
    role = override_role or user.get("role", "user")
    try:
        from storage.pgvector_store import SessionLocal
        from storage.models import RoleSetting
        db = SessionLocal()
        try:
            db_role = db.query(RoleSetting).filter(
                RoleSetting.role_key == role, RoleSetting.is_active == True
            ).first()
            if db_role:
                return {
                    "role_key": db_role.role_key,
                    "role_definition": {
                        "name": db_role.name,
                        "description": db_role.description,
                        "metadata_filter": db_role.metadata_filter or {},
                        "prompt_suffix": db_role.prompt_suffix or "",
                        "programming_style": db_role.programming_style or "",
                        "focus_areas": db_role.focus_areas or "",
                        "considerations": db_role.considerations or "",
                    },
                    "metadata_filter": db_role.metadata_filter or {},
                    "prompt_suffix": db_role.prompt_suffix or "",
                }
        finally:
            db.close()
    except Exception:
        pass
    role_def = config.ROLE_DEFINITIONS.get(role, config.ROLE_DEFINITIONS["user"])
    return {
        "role_key": role,
        "role_definition": role_def,
        "metadata_filter": role_def.get("metadata_filter", {}),
        "prompt_suffix": role_def.get("prompt_suffix", ""),
    }


# ============================================================
# Pydantic 模型
# ============================================================
class LoginRequest(BaseModel):
    username: str
    password: str


class CreateUserRequest(BaseModel):
    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=6)
    role: str = "user"
    display_name: str = ""
    email: str = ""


class UpdateUserRequest(BaseModel):
    password: str | None = None
    role: str | None = None
    display_name: str | None = None
    email: str | None = None
    is_active: bool | None = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    username: str
    role: str
    role_name: str = ""
    expires_in: int


# ============================================================
# 认证 API
# ============================================================
@router.post("/login", response_model=TokenResponse)
def login(req: LoginRequest):
    session = get_session()
    try:
        user = session.query(User).filter(User.username == req.username, User.deleted_at.is_(None)).first()
        if not user:
            raise HTTPException(status_code=401, detail="用户名或密码错误")
        if not user.is_active:
            raise HTTPException(status_code=403, detail="账号已被禁用")
        if user.password_hash != _hash_password(req.password):
            raise HTTPException(status_code=401, detail="用户名或密码错误")

        token = create_token(user.username, user.role, user.id)
        role_def = config.ROLE_DEFINITIONS.get(user.role, {})
        return TokenResponse(
            access_token=token,
            username=user.username,
            role=user.role,
            role_name=role_def.get("name", user.role),
            expires_in=config.JWT_EXPIRE_HOURS * 3600,
        )
    finally:
        session.close()


@router.get("/me")
def get_me(user: dict = Depends(get_current_user)):
    session = get_session()
    try:
        u = session.query(User).filter(User.username == user["sub"]).first()
        if not u:
            raise HTTPException(status_code=404, detail="用户不存在")
        role_def = config.ROLE_DEFINITIONS.get(u.role, {})
        return {
            "username": u.username,
            "role": u.role,
            "role_name": role_def.get("name", u.role),
            "role_description": role_def.get("description", ""),
            "display_name": u.display_name,
            "email": u.email,
            "is_active": u.is_active,
            "created_at": u.created_at.isoformat() if u.created_at else None,
        }
    finally:
        session.close()


# ============================================================
# 用户管理 API（管理员专用）
# ============================================================
@router.post("/users")
def create_user(req: CreateUserRequest, admin: dict = Depends(require_admin)):
    session = get_session()
    try:
        valid_role = req.role in config.VALID_ROLES or session.query(RoleSetting).filter(
            RoleSetting.role_key == req.role, RoleSetting.is_active.is_(True), RoleSetting.deleted_at.is_(None)
        ).first() is not None
        if not valid_role:
            raise HTTPException(status_code=400, detail="无效或已停用的角色")
        existing = session.query(User).filter(User.username == req.username, User.deleted_at.is_(None)).first()
        if existing:
            raise HTTPException(status_code=409, detail="用户名已存在")
        user = User(
            username=req.username,
            password_hash=_hash_password(req.password),
            role=req.role,
            display_name=req.display_name or req.username,
            email=req.email,
        )
        session.add(user)
        session.commit()
        return {"message": "用户创建成功", "username": req.username, "role": req.role}
    finally:
        session.close()


@router.get("/users")
def list_users(
    page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
    keyword: str | None = None, role: str | None = None,
    admin: dict = Depends(require_admin),
):
    session = get_session()
    try:
        query = session.query(User).filter(User.deleted_at.is_(None))
        if keyword:
            query = query.filter(User.username.ilike(f"%{keyword}%"))
        if role:
            query = query.filter(User.role == role)
        total = query.count()
        users = query.order_by(User.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
        items = [
            {
                "id": u.id,
                "username": u.username,
                "role": u.role,
                "role_name": config.ROLE_DEFINITIONS.get(u.role, {}).get("name", u.role),
                "display_name": u.display_name,
                "email": u.email,
                "is_active": u.is_active,
                "created_at": u.created_at.isoformat() if u.created_at else None,
            }
            for u in users
        ]
        return {"items": items, "total": total, "page": page, "page_size": page_size}
    finally:
        session.close()


@router.put("/users/{user_id}")
def update_user(
    user_id: str, req: UpdateUserRequest, admin: dict = Depends(require_admin)
):
    session = get_session()
    try:
        user = session.query(User).filter(User.id == user_id, User.deleted_at.is_(None)).first()
        if not user:
            raise HTTPException(status_code=404, detail="用户不存在")
        if req.password is not None:
            user.password_hash = _hash_password(req.password)
        if req.role is not None:
            valid_role = req.role in config.VALID_ROLES or session.query(RoleSetting).filter(
                RoleSetting.role_key == req.role, RoleSetting.is_active.is_(True), RoleSetting.deleted_at.is_(None)
            ).first() is not None
            if not valid_role:
                raise HTTPException(status_code=400, detail="无效或已停用的角色")
            user.role = req.role
        if req.display_name is not None:
            user.display_name = req.display_name
        if req.email is not None:
            user.email = req.email
        if req.is_active is not None:
            user.is_active = req.is_active
        session.commit()
        return {"message": "用户更新成功", "username": user.username}
    finally:
        session.close()


@router.delete("/users/{user_id}")
def delete_user(user_id: str, admin: dict = Depends(require_admin)):
    session = get_session()
    try:
        user = session.query(User).filter(User.id == user_id).first()
        if not user:
            raise HTTPException(status_code=404, detail="用户不存在")
        if user.username == admin["sub"]:
            raise HTTPException(status_code=400, detail="不能删除自己")
        user.deleted_at = datetime.utcnow()
        user.is_active = False
        session.commit()
        return {"message": "用户已删除", "username": user.username}
    finally:
        session.close()


@router.get("/roles")
def list_roles(user: dict = Depends(get_current_user)):
    return {
        "roles": [
            {
                "key": key,
                "name": val["name"],
                "description": val["description"],
                "has_filter": bool(val["metadata_filter"]),
            }
            for key, val in config.ROLE_DEFINITIONS.items()
        ]
    }
