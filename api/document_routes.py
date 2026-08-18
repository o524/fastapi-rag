import os
from pathlib import Path
from fastapi import APIRouter, UploadFile, File, Form, HTTPException
from pydantic import BaseModel
from rag.rag_pipeline import RAGPipeline
from document_parser.pipeline import DocumentParserPipeline
import config

router = APIRouter(prefix="/document", tags=["文档管理"])
pipeline = RAGPipeline()
parser = DocumentParserPipeline(
    chunk_size=config.CHUNK_SIZE,
    chunk_overlap=config.CHUNK_OVERLAP,
)


class DocumentUploadResponse(BaseModel):
    document_id: str
    document_name: str
    total_pages: int
    chunk_count: int
    status: str


class ParsePreviewResponse(BaseModel):
    file_name: str
    total_pages: int
    chunks: list[dict]
    markdown_preview: str


@router.post("/upload", response_model=DocumentUploadResponse)
async def upload_document(file: UploadFile = File(...)):
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="仅支持 PDF 文件")

    upload_dir = Path(config.UPLOAD_DIR)
    upload_dir.mkdir(parents=True, exist_ok=True)
    file_path = upload_dir / file.filename
    content = await file.read()
    file_path.write_bytes(content)

    result = pipeline.ingest_document(str(file_path), file.filename)
    return DocumentUploadResponse(**result)


@router.post("/parse-preview", response_model=ParsePreviewResponse)
async def parse_preview(
    file: UploadFile = File(...),
    chunk_size: int = Form(500),
    chunk_overlap: int = Form(50),
):
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="仅支持 PDF 文件")

    upload_dir = Path(config.UPLOAD_DIR)
    upload_dir.mkdir(parents=True, exist_ok=True)
    file_path = upload_dir / file.filename
    content = await file.read()
    file_path.write_bytes(content)

    preview_parser = DocumentParserPipeline(
        chunk_size=chunk_size, chunk_overlap=chunk_overlap
    )
    doc = preview_parser.process(str(file_path))
    chunks = preview_parser.to_chunks(doc)
    markdown = preview_parser.to_markdown(doc)

    return ParsePreviewResponse(
        file_name=file.filename,
        total_pages=doc.total_pages,
        chunks=chunks,
        markdown_preview=markdown[:3000],
    )


@router.get("/list")
def list_documents():
    return pipeline.list_documents()


@router.delete("/{document_id}")
def delete_document(document_id: str):
    pipeline.delete_document(document_id)
    return {"message": "文档已删除", "document_id": document_id}