import os
import json
import logging
import traceback
import uuid
import threading
from contextvars import ContextVar
from pathlib import Path
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Depends
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, FileResponse

from api.rag_routes import router as rag_router
from api.document_routes import router as document_router
from api.auth_routes import router as auth_router
from api.auth_routes import get_current_user, require_admin
from api.role_routes import router as role_router
from api.conversation_routes import router as conversation_router
from api.integrity_routes import router as integrity_router
from api.project_routes import router as project_router
import config

logging.basicConfig(
    level=getattr(logging, os.getenv("LOG_LEVEL", "INFO")),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)
trace_id_context: ContextVar[str] = ContextVar("trace_id", default="")

MODEL_CONFIGS_FILE = Path(__file__).parent / "model_configs.json"


def _load_model_configs() -> list[dict]:
    if MODEL_CONFIGS_FILE.exists():
        try:
            return json.loads(MODEL_CONFIGS_FILE.read_text(encoding="utf-8"))
        except Exception:
            return []
    return _default_model_configs()


def _default_model_configs() -> list[dict]:
    return [
        {
            "id": "default",
            "name": "OpenAI 默认",
            "base_url": os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"),
            "api_key": os.getenv("OPENAI_API_KEY", ""),
            "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            "embedding_model": os.getenv("EMBEDDING_MODEL", "text-embedding-3-small"),
            "is_active": True,
            "provider": "openai",
        }
    ]


def _save_model_configs(configs: list[dict]):
    MODEL_CONFIGS_FILE.write_text(json.dumps(configs, ensure_ascii=False, indent=2), encoding="utf-8")
    # 模型路由是进程内单例，写盘后必须同步刷新，否则仍会使用旧配置。
    try:
        from backend.core.model_router import get_router
        get_router().reload()
    except Exception as exc:
        logger.warning(f"模型路由刷新失败: {exc}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("正在启动 RAG 智能问答服务...")
    if not MODEL_CONFIGS_FILE.exists():
        _save_model_configs(_default_model_configs())
        logger.info("已创建默认模型配置文件")
    try:
        from storage.pgvector_store import init_db
        init_db()
        from storage.pgvector_store import get_session
        from storage.models import SystemConfig
        session = get_session()
        try:
            for row in session.query(SystemConfig).filter(SystemConfig.namespace == "rag").all():
                if hasattr(config, row.config_key.upper()):
                    setattr(config, row.config_key.upper(), (row.value or {}).get("value"))
        finally:
            session.close()
        logger.info("数据库初始化成功")
        from api.document_routes import recover_orphaned_documents_locally
        threading.Thread(
            target=recover_orphaned_documents_locally,
            name="document-recovery",
            daemon=True,
        ).start()
    except Exception as e:
        logger.warning(f"数据库未连接，问答/文档功能暂不可用: {e}")
        logger.warning("请先启动 PGVector 和 Redis: docker compose up -d db redis")
    yield
    logger.info("服务正在关闭...")


app = FastAPI(
    title="RAG 智能问答服务",
    version="2.2.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def trace_middleware(request: Request, call_next):
    trace_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
    token = trace_id_context.set(trace_id)
    try:
        response = await call_next(request)
        response.headers["X-Request-ID"] = trace_id
        return response
    finally:
        trace_id_context.reset(token)


@app.middleware("http")
async def global_error_handler(request: Request, call_next):
    try:
        response = await call_next(request)
        return response
    except Exception as e:
        logger.error(f"未处理的异常: {traceback.format_exc()}")
        return JSONResponse(
            status_code=500,
            content={
                "error": "服务器内部错误",
                "detail": str(e),
                "path": str(request.url.path),
            },
        )


static_dir = Path(__file__).parent / "static"

# /admin 页面路由必须在 include_router(admin_router) 之前定义，否则会被 router prefix 拦截
@app.get("/admin")
def admin_page():
    admin_html = static_dir / "admin.html"
    if admin_html.exists():
        return FileResponse(str(admin_html))
    return JSONResponse(status_code=404, content={"error": "管理页面不存在"})


@app.get("/api/models")
def get_models(user: dict = Depends(get_current_user)):
    configs = _load_model_configs()
    return [
        {
            "id": c["id"],
            "name": c["name"],
            "base_url": c["base_url"],
            "model": c["model"],
            "embedding_model": c.get("embedding_model", ""),
            "is_active": c["is_active"],
            "provider": c.get("provider", "openai"),
            "has_key": bool(c.get("api_key", "")),
        }
        for c in configs
    ]


@app.put("/api/models/activate")
async def activate_model(request: Request, user: dict = Depends(get_current_user)):
    body = await request.json()
    model_id = body.get("id", "")
    configs = _load_model_configs()
    if not any(c.get("id") == model_id for c in configs):
        return JSONResponse(status_code=404, content={"error": "模型不存在"})
    for c in configs:
        c["is_active"] = c["id"] == model_id
    _save_model_configs(configs)
    return {"message": "模型已切换", "active_id": model_id}


@app.post("/api/models")
async def add_model(request: Request, admin: dict = Depends(require_admin)):
    body = await request.json()
    configs = _load_model_configs()
    new_id = f"model_{uuid.uuid4().hex[:12]}"
    configs.append({
        "id": new_id,
        "name": body.get("name", "新模型"),
        "base_url": body.get("base_url", ""),
        "api_key": body.get("api_key", ""),
        "model": body.get("model", ""),
        "embedding_model": body.get("embedding_model", ""),
        "is_active": False,
        "provider": body.get("provider", "custom"),
    })
    _save_model_configs(configs)
    return {"message": "模型已添加", "id": new_id}


@app.put("/api/models/{model_id}")
async def update_model(model_id: str, request: Request, admin: dict = Depends(require_admin)):
    body = await request.json()
    configs = _load_model_configs()
    for c in configs:
        if c["id"] == model_id:
            for key in ["name", "base_url", "api_key", "model", "embedding_model", "provider"]:
                if key in body:
                    c[key] = body[key]
            _save_model_configs(configs)
            return {"message": "模型已更新"}
    return JSONResponse(status_code=404, content={"error": "模型不存在"})


@app.delete("/api/models/{model_id}")
def delete_model(model_id: str, admin: dict = Depends(require_admin)):
    configs = _load_model_configs()
    configs = [c for c in configs if c["id"] != model_id]
    if not any(c["is_active"] for c in configs) and configs:
        configs[0]["is_active"] = True
    _save_model_configs(configs)
    return {"message": "模型已删除"}


@app.get("/api/models/active")
def get_active_model(user: dict = Depends(get_current_user)):
    configs = _load_model_configs()
    active = next((c for c in configs if c["is_active"]), None)
    if active:
        return {
            "id": active["id"],
            "name": active["name"],
            "base_url": active["base_url"],
            "model": active["model"],
            "embedding_model": active.get("embedding_model", ""),
            "provider": active.get("provider", "openai"),
        }
    return {"id": "", "name": "未配置", "base_url": "", "model": "", "embedding_model": "", "provider": ""}


@app.get("/")
def home():
    return {
        "service": "RAG 智能问答服务 v2.2",
        "docs": "/docs",
        "redoc": "/redoc",
        "user_ui": "/ui",
        "admin_ui": "/admin",
        "health": "/health",
    }


@app.get("/health")
def health():
    db_ok = False
    redis_ok = False
    try:
        from storage.pgvector_store import check_db_connection
        db_ok = check_db_connection()
    except Exception:
        pass
    try:
        from storage.redis_cache import is_connected as redis_connected
        redis_ok = redis_connected()
    except Exception:
        pass
    status = "healthy" if db_ok else "degraded"
    return {
        "status": status,
        "database": "connected" if db_ok else "disconnected",
        "redis": "connected" if redis_ok else "disconnected",
        "version": "2.2.0",
    }


# 路由挂载
from api.admin_routes import router as admin_router
app.include_router(rag_router)
app.include_router(role_router)
app.include_router(document_router)
app.include_router(admin_router)
app.include_router(auth_router)
app.include_router(conversation_router)
app.include_router(integrity_router)
app.include_router(project_router)

if static_dir.exists():
    app.mount("/ui", StaticFiles(directory=str(static_dir), html=True), name="static")
