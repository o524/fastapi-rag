import os
from pathlib import Path

from fastapi import FastAPI, UploadFile, File, Form
from pydantic import BaseModel

from document_parser.pipeline import DocumentParserPipeline

app = FastAPI(title="RAG 服务", version="1.0.0")

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://user:pass@localhost:5432/ragdb")
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379")

UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", "uploads"))
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


class QueryRequest(BaseModel):
    question: str
    top_k: int = 5
    user_id: str | None = None


class QueryResponse(BaseModel):
    question: str
    answer: str
    sources: list[str]


class ParseResult(BaseModel):
    file_name: str
    total_pages: int
    chunks: list[dict]
    markdown_preview: str


class ParseSummary(BaseModel):
    file_name: str
    total_pages: int
    total_chunks: int
    pages: list[dict]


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
    sources = ["制度文档A.pdf"]

    return QueryResponse(
        question=req.question,
        answer=answer,
        sources=sources,
    )


@app.post("/document/parse", response_model=ParseResult)
async def parse_document(
    file: UploadFile = File(...),
    chunk_size: int = Form(500),
    chunk_overlap: int = Form(50),
):
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        return {"error": "仅支持 PDF 文件"}

    file_path = UPLOAD_DIR / file.filename
    content = await file.read()
    file_path.write_bytes(content)

    pipeline = DocumentParserPipeline(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
    )
    doc = pipeline.process(str(file_path))
    chunks = pipeline.to_chunks(doc)
    markdown = pipeline.to_markdown(doc)

    return ParseResult(
        file_name=file.filename,
        total_pages=doc.total_pages,
        chunks=chunks,
        markdown_preview=markdown[:3000],
    )


@app.post("/document/parse-summary", response_model=ParseSummary)
async def parse_document_summary(
    file: UploadFile = File(...),
    chunk_size: int = Form(500),
    chunk_overlap: int = Form(50),
):
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        return {"error": "仅支持 PDF 文件"}

    file_path = UPLOAD_DIR / file.filename
    content = await file.read()
    file_path.write_bytes(content)

    pipeline = DocumentParserPipeline(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
    )
    doc = pipeline.process(str(file_path))
    chunks = pipeline.to_chunks(doc)

    pages_summary = []
    for page in doc.pages:
        pages_summary.append({
            "page_number": page.page_number,
            "text_blocks": len(page.text_blocks),
            "tables": len(page.tables),
            "headings": [b.text for b in page.text_blocks if b.block_type == "heading"],
        })

    return ParseSummary(
        file_name=file.filename,
        total_pages=doc.total_pages,
        total_chunks=len(chunks),
        pages=pages_summary,
    )