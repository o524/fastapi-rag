import os
from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="RAG 服务", version="1.0.0")

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://user:pass@localhost:5432/ragdb")
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379")


class QueryRequest(BaseModel):
    question: str
    top_k: int = 5
    user_id: str | None = None


class QueryResponse(BaseModel):
    question: str
    answer: str
    sources: list[str]


@app.get("/")
def home():
    return {
        "message": "RAG 服务运行中",
        "database": DATABASE_URL,
        "redis": REDIS_URL,
    }


@app.post("/rag/query", response_model=QueryResponse)
def rag_query(req: QueryRequest):
    answer = f"这是关于「{req.question}」的答案"
    sources = ["制度文档A.pdf", "员工手册B.pdf"]

    return QueryResponse(
        question=req.question,
        answer=answer,
        sources=sources,
    )
@app.post("/detail/query", response_model=QueryResponse)
def detail_query(req: QueryRequest):
    answer = f"这是关于「{req.question}」的答案"
    sources = ["制度.文档A.pdf", "大家小心","大家小心"]

    return QueryResponse(
        question=req.question,
        answer=answer,
        sources=sources,
    )