"""
角色管理 API — 支持编辑岗位特点、编程风格、关注领域、注意事项
"""
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session
from storage.pgvector_store import get_session
from storage.models import RoleSetting, User
from api.auth_routes import get_current_user, require_admin
import config

router = APIRouter(prefix="/admin/roles", tags=["角色管理"])

class RoleUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    metadata_filter: dict | None = None
    prompt_suffix: str | None = None
    programming_style: str | None = None
    focus_areas: str | None = None
    considerations: str | None = None
    is_active: bool | None = None

class RoleCreate(RoleUpdate):
    role_key: str
    name: str

def get_db():
    db = get_session()
    try:
        yield db
    finally:
        db.close()

def _seed_roles(db: Session):
    for role_key, role_def in config.ROLE_DEFINITIONS.items():
        existing = db.query(RoleSetting).filter(RoleSetting.role_key == role_key).first()
        if not existing:
            db.add(RoleSetting(
                role_key=role_key,
                name=role_def.get("name", role_key),
                description=role_def.get("description", ""),
                metadata_filter=role_def.get("metadata_filter", {}),
                prompt_suffix=role_def.get("prompt_suffix", ""),
                programming_style=role_def.get("programming_style", ""),
                focus_areas=role_def.get("focus_areas", ""),
                considerations=role_def.get("considerations", ""),
            ))
    db.commit()

def get_all_roles(db: Session) -> list[dict]:
    roles = db.query(RoleSetting).filter(RoleSetting.deleted_at.is_(None)).order_by(RoleSetting.name).all()
    if not roles:
        _seed_roles(db)
        roles = db.query(RoleSetting).order_by(RoleSetting.name).all()
    return [
        {
            "id": r.id,
            "role_key": r.role_key,
            "name": r.name,
            "description": r.description,
            "metadata_filter": r.metadata_filter or {},
            "prompt_suffix": r.prompt_suffix or "",
            "programming_style": r.programming_style or "",
            "focus_areas": r.focus_areas or "",
            "considerations": r.considerations or "",
            "is_active": r.is_active,
        }
        for r in roles
    ]

@router.get("")
def list_roles(db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    return {"roles": get_all_roles(db)}

@router.get("/{role_key}")
def get_role(role_key: str, db: Session = Depends(get_db), user: dict = Depends(get_current_user)):
    role = db.query(RoleSetting).filter(RoleSetting.role_key == role_key, RoleSetting.deleted_at.is_(None)).first()
    if not role:
        raise HTTPException(status_code=404, detail=f"角色 {role_key} 不存在")
    return {
        "id": role.id,
        "role_key": role.role_key,
        "name": role.name,
        "description": role.description,
        "metadata_filter": role.metadata_filter or {},
        "prompt_suffix": role.prompt_suffix or "",
        "programming_style": role.programming_style or "",
        "focus_areas": role.focus_areas or "",
        "considerations": role.considerations or "",
        "is_active": role.is_active,
    }

@router.put("/{role_key}")
def update_role(role_key: str, update: RoleUpdate, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    role = db.query(RoleSetting).filter(RoleSetting.role_key == role_key).first()
    if not role:
        raise HTTPException(status_code=404, detail=f"角色 {role_key} 不存在")
    if update.name is not None:
        role.name = update.name
    if update.description is not None:
        role.description = update.description
    if update.metadata_filter is not None:
        role.metadata_filter = update.metadata_filter
    if update.prompt_suffix is not None:
        role.prompt_suffix = update.prompt_suffix
    if update.programming_style is not None:
        role.programming_style = update.programming_style
    if update.focus_areas is not None:
        role.focus_areas = update.focus_areas
    if update.considerations is not None:
        role.considerations = update.considerations
    if update.is_active is False and role_key in ("admin", "user"):
        raise HTTPException(status_code=400, detail="系统内置角色不能停用")
    if update.is_active is not None:
        role.is_active = update.is_active
    db.commit()
    return {"message": f"角色 {role_key} 已更新", "role_key": role_key}

@router.post("")
def create_role(req: RoleCreate, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    try:
        existing = db.query(RoleSetting).filter(RoleSetting.role_key == req.role_key).with_for_update().first()
        if existing and existing.deleted_at is None:
            raise HTTPException(status_code=409, detail=f"角色 {req.role_key} 已存在")
        if existing:
            existing.name, existing.description = req.name, req.description or ""
            existing.metadata_filter, existing.prompt_suffix = req.metadata_filter or {}, req.prompt_suffix or ""
            existing.programming_style, existing.focus_areas = req.programming_style or "", req.focus_areas or ""
            existing.considerations, existing.is_active, existing.deleted_at = req.considerations or "", True, None
        else:
            db.add(RoleSetting(
                role_key=req.role_key, name=req.name, description=req.description or "",
                metadata_filter=req.metadata_filter or {}, prompt_suffix=req.prompt_suffix or "",
                programming_style=req.programming_style or "", focus_areas=req.focus_areas or "",
                considerations=req.considerations or "", is_active=True if req.is_active is None else req.is_active,
            ))
        db.commit()
        return {"message": f"角色 {req.role_key} 已创建", "role_key": req.role_key}
    except HTTPException:
        db.rollback(); raise
    except Exception as exc:
        db.rollback(); raise HTTPException(status_code=500, detail=f"创建角色失败: {exc}") from exc

@router.delete("/{role_key}")
def delete_role(role_key: str, migrate_to_role: str | None = None, db: Session = Depends(get_db), admin: dict = Depends(require_admin)):
    if role_key in ("admin", "user"):
        raise HTTPException(status_code=400, detail="不能删除系统内置角色")
    try:
        role = db.query(RoleSetting).filter(RoleSetting.role_key == role_key, RoleSetting.deleted_at.is_(None)).with_for_update().first()
        if not role:
            raise HTTPException(status_code=404, detail=f"角色 {role_key} 不存在")
        users = db.query(User).filter(User.role == role_key, User.deleted_at.is_(None))
        related = users.count()
        if related and not migrate_to_role:
            raise HTTPException(status_code=409, detail=f"角色仍关联 {related} 个用户，请指定迁移目标角色")
        if migrate_to_role:
            target = db.query(RoleSetting).filter(RoleSetting.role_key == migrate_to_role, RoleSetting.is_active.is_(True), RoleSetting.deleted_at.is_(None)).first()
            if not target:
                raise HTTPException(status_code=400, detail="迁移目标角色无效")
            users.update({User.role: migrate_to_role}, synchronize_session=False)
        from datetime import datetime
        role.deleted_at, role.is_active = datetime.utcnow(), False
        db.commit()
        return {"message": f"角色 {role_key} 已删除", "migrated_users": related}
    except HTTPException:
        db.rollback(); raise
    except Exception as exc:
        db.rollback(); raise HTTPException(status_code=500, detail=f"删除角色失败: {exc}") from exc
