import os
import logging
from pathlib import Path
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware

from api.rag_routes import router as rag_router
from api.document_routes import router as document_router
from api.admin_routes import router as admin_router

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        from storage.pgvector_store import init_db
        init_db()
        logger.info("数据库初始化成功")
    except Exception as e:
        logger.warning(f"数据库未连接，问答功能暂不可用: {e}")
        logger.warning("请先启动 PGVector 和 Redis: docker compose up -d db redis")
    yield


app = FastAPI(title="RAG 智能问答服务", version="2.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(rag_router)
app.include_router(document_router)
app.include_router(admin_router)

static_dir = Path(__file__).parent / "static"
if static_dir.exists():
    app.mount("/ui", StaticFiles(directory=str(static_dir), html=True), name="static")


@app.get("/")
def home():
    return {
        "message": "RAG 智能问答服务 v2.0",
        "docs": "/docs",
        "management_ui": "/ui",
    }