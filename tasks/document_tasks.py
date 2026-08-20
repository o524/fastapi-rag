import traceback
import fitz
from datetime import datetime, timedelta

from sqlalchemy import text
from openai import APIConnectionError, APITimeoutError, RateLimitError

from document_parser.pipeline import DocumentParserPipeline
from rag.embedding import get_embeddings_batch
from storage.models import Document, ParseJob
from storage.pgvector_store import get_session, replace_document_chunks, sync_document_chunk_metadata
from tasks.celery_app import celery_app


ALLOWED_TRANSITIONS = {
    "pending": {"parsing", "failed"},
    "parsing": {"success", "failed"},
    "failed": {"pending"},
    "success": {"pending"},
}


def _transition(document: Document, target: str) -> None:
    if target not in ALLOWED_TRANSITIONS.get(document.status, set()):
        raise ValueError(f"非法状态流转: {document.status} -> {target}")
    document.status = target


@celery_app.task(bind=True, max_retries=3, soft_time_limit=300, time_limit=330)
def parse_document_task(self, document_id: str, parse_config: dict) -> dict:
    session = get_session()
    try:
        document = session.query(Document).filter(Document.id == document_id).with_for_update().first()
        job = session.query(ParseJob).filter(ParseJob.task_id == self.request.id).with_for_update().first()
        if not document or not job:
            raise ValueError("文档或解析任务不存在")
        _transition(document, "parsing")
        job.status, job.stage, job.progress, job.attempt = "parsing", "extracting", 5, job.attempt + 1
        session.commit()

        chunk_size = int(parse_config.get("chunk_size", 500))
        overlap = int(parse_config.get("chunk_overlap", 50))
        page_count = 0
        with fitz.open(document.file_path) as pdf_info:
            page_count = len(pdf_info)
        extract_tables = parse_config.get("extract_tables")
        if extract_tables is None:
            # pdfplumber table detection is intentionally disabled for very
            # large manuals; 2,000+ pages would otherwise exceed task limits.
            extract_tables = page_count <= 500
        quality = "degraded" if (parse_config.get("use_ocr") or parse_config.get("use_vlm") or not extract_tables) else "standard"
        parser = DocumentParserPipeline(chunk_size=chunk_size, chunk_overlap=overlap, extract_tables=extract_tables)
        try:
            parsed = parser.process(document.file_path)
        except Exception:
            # 当前基础解析器即 PyMuPDF；高级 OCR/VLM 接入失败时明确标记降级。
            if not parse_config.get("allow_fallback", True):
                raise
            fallback = DocumentParserPipeline(chunk_size=chunk_size, chunk_overlap=0, extract_tables=False)
            parsed = fallback.process(document.file_path)
            parser, quality = fallback, "degraded"

        chunks = parser.to_chunks(parsed)
        job.stage, job.progress = "embedding", 55
        job.checkpoint = {"extraction_complete": True, "chunk_count": len(chunks)}
        # Publish extraction results immediately. Large manuals may spend
        # minutes embedding; showing 0 pages/0 chunks incorrectly looked stuck.
        document.total_pages = parsed.total_pages
        document.chunk_count = len(chunks)
        document.parse_quality = quality
        session.commit()

        embeddings = get_embeddings_batch([item["content"] for item in chunks])
        count = replace_document_chunks(
            document.id, document.name, chunks, embeddings, document.meta_tags or {}
        )

        session.refresh(document)
        _transition(document, "success")
        document.total_pages = parsed.total_pages
        document.chunk_count = count
        document.parse_quality = quality
        document.parse_config = parse_config
        document.parse_error = ""
        document.parse_traceback = ""
        job.status, job.stage, job.progress, job.quality = "success", "completed", 100, quality
        session.commit()
        return {"document_id": document_id, "status": "success", "quality": quality, "chunk_count": count}
    except Exception as exc:
        session.rollback()
        trace = traceback.format_exc()
        document = session.query(Document).filter(Document.id == document_id).first()
        job = session.query(ParseJob).filter(ParseJob.task_id == self.request.id).first()
        transient = isinstance(exc, (TimeoutError, ConnectionError, APIConnectionError, APITimeoutError, RateLimitError))
        will_retry = transient and self.request.retries < self.max_retries
        if document:
            document.status = "pending" if will_retry else "failed"
            document.parse_error = str(exc)[:4000]
            document.parse_traceback = trace[:20000]
        if job:
            job.status = "pending" if will_retry else "failed"
            job.stage = "retry_wait" if will_retry else "failed"
            job.error_type = type(exc).__name__
            job.error_message = str(exc)[:4000]
            job.error_traceback = trace[:20000]
        session.commit()
        if will_retry:
            raise self.retry(exc=exc, countdown=min(60, 2 ** (self.request.retries + 1)))
        raise
    finally:
        session.close()


@celery_app.task
def sync_document_metadata_task(document_id: str, expected_version: int) -> dict:
    session = get_session()
    try:
        document = session.query(Document).filter(Document.id == document_id).first()
        if not document or document.deleted_at or document.version != expected_version:
            return {"status": "ignored", "reason": "stale_or_deleted"}
        count = sync_document_chunk_metadata(document_id, document.meta_tags or {})
        return {"status": "success", "updated_chunks": count}
    finally:
        session.close()


@celery_app.task
def recover_stuck_parse_jobs(max_age_minutes: int = 30) -> dict:
    session = get_session()
    try:
        deadline = datetime.utcnow() - timedelta(minutes=max_age_minutes)
        jobs = session.query(ParseJob).filter(ParseJob.status == "parsing", ParseJob.updated_at < deadline).all()
        for job in jobs:
            job.status, job.stage = "failed", "timeout_recovered"
            job.error_type, job.error_message = "WorkerTimeout", "任务长时间无心跳，已自动终止"
            document = session.query(Document).filter(Document.id == job.document_id).first()
            if document and document.status == "parsing":
                document.status, document.parse_error = "failed", job.error_message
        session.commit()
        return {"recovered_count": len(jobs), "job_ids": [job.id for job in jobs]}
    finally:
        session.close()
