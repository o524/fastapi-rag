"""
管理端 — 多模型接入管理

避坑指南：
1. 所有 admin 路由必须加 Depends(require_admin)
2. API Key 在列表中只返回是否已配置，不返回明文
3. 切换模型时需同步更新 model_router 单例
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from backend.core.security import require_admin
from backend.services.model_router import model_router

router = APIRouter(prefix="/models", tags=["管理端-模型管理"])

class ModelCreate(BaseModel):
    name: str
    provider: str = "openai"
    base_url: str
    api_key: str = ""
    model: str
    embedding_model: str = ""

class ModelUpdate(BaseModel):
    name: str | None = None
    provider: str | None = None
    base_url: str | None = None
    api_key: str | None = None
    model: str | None = None
    embedding_model: str | None = None

@router.get("", dependencies=[Depends(require_admin)])
def list_models():
    return model_router.list_models()

@router.post("", dependencies=[Depends(require_admin)])
def add_model(req: ModelCreate):
    model_id = model_router.add_model(req.model_dump())
    return {"message": "模型已添加", "id": model_id}

@router.put("/{model_id}", dependencies=[Depends(require_admin)])
def update_model(model_id: str, req: ModelUpdate):
    updates = {k: v for k, v in req.model_dump().items() if v is not None}
    model_router.update_model(model_id, updates)
    return {"message": "模型已更新"}

@router.delete("/{model_id}", dependencies=[Depends(require_admin)])
def delete_model(model_id: str):
    model_router.delete_model(model_id)
    return {"message": "模型已删除"}

@router.put("/{model_id}/activate", dependencies=[Depends(require_admin)])
def activate_model(model_id: str):
    model_router.activate(model_id)
    return {"message": "模型已切换", "active_id": model_id}