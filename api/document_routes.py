import os
import uuid
import logging
import json
from pathlib import Path
from datetime import datetime

from fastapi import APIRouter, UploadFile, File, Form, HTTPException, Depends, Query, BackgroundTasks
from pydantic import BaseModel, Field
from sqlalchemy import text

from rag.rag_pipeline import RAGPipeline
from document_parser.pipeline import DocumentParserPipeline
from api.auth_routes import get_current_user, require_admin
from storage.pgvector_store import get_session
from storage.models import Document, ParseJob
from tasks.document_tasks import parse_document_task, sync_document_metadata_task
import config

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/document", tags=["文档管理"])
pipeline = RAGPipeline()
parser = DocumentParserPipeline(chunk_size=config.CHUNK_SIZE, chunk_overlap=config.CHUNK_OVERLAP)


def _infer_metadata(filename: str, metadata: dict) -> dict:
    """Fill common platform tags without overwriting administrator input."""
    inferred = dict(metadata)
    upper = filename.upper()
    mappings = (
        (("HC32F4A0",), {"chip_platform": "HC32F4A0", "tech_stack": "ARM Cortex-M4"}),
        (("ESP32",), {"chip_platform": "ESP32", "tech_stack": "FreeRTOS"}),
        (("RK3588", "RV1126"), {"chip_platform": "RK3588,RV1126", "tech_stack": "Linux,NPU"}),
    )
    for markers, values in mappings:
        if any(marker in upper for marker in markers):
            for key, value in values.items():
                inferred.setdefault(key, value)
            break
    return inferred


def _celery_worker_available() -> bool:
    try:
        return bool(parse_document_task.app.control.inspect(timeout=0.5).ping())
    except Exception:
        return False


def _run_parse_locally(document_id: str, task_id: str, parse_config: dict) -> None:
    """Worker 缺失时由 FastAPI 线程池执行，避免任务永久停留在 pending。"""
    result = parse_document_task.apply(
        kwargs={"document_id": document_id, "parse_config": parse_config},
        task_id=task_id,
        throw=False,
    )
    if result.failed():
        logger.error("本地解析任务失败 document_id=%s: %s", document_id, result.result)


def recover_orphaned_documents_locally() -> None:
    """Recover queue entries left behind when the application had no worker."""
    if _celery_worker_available():
        return
    session = get_session()
    lock_acquired = False
    try:
        lock_acquired = bool(session.execute(text("SELECT pg_try_advisory_lock(82461021)")).scalar())
        if not lock_acquired:
            return
        documents = session.query(Document).filter(
            Document.deleted_at.is_(None), Document.status.in_(("pending", "parsing"))
        ).order_by(Document.created_at).all()
        for document in documents:
            document_id = document.id
            old_jobs = session.query(ParseJob).filter(
                ParseJob.document_id == document_id,
                ParseJob.status.in_(("pending", "parsing")),
            ).all()
            for old_job in old_jobs:
                old_job.status, old_job.stage = "superseded", "orphan_recovered"
                old_job.error_type = "WorkerUnavailable"
                old_job.error_message = "服务重启时检测到无 Worker 的遗留任务，已转本地恢复"
            task_id = uuid.uuid4().hex
            parse_config = document.parse_config or ParseConfigRequest().model_dump()
            document.status, document.parse_error = "pending", ""
            session.add(ParseJob(document_id=document_id, task_id=task_id, status="pending", stage="local_recovery", parse_config=parse_config))
            session.commit()
            logger.warning("开始恢复遗留解析任务 document_id=%s", document_id)
            _run_parse_locally(document_id, task_id, parse_config)
    except Exception:
        logger.exception("遗留解析任务恢复失败")
    finally:
        if lock_acquired:
            session.execute(text("SELECT pg_advisory_unlock(82461021)"))
        session.close()


class DocumentUploadResponse(BaseModel):
    document_id: str
    document_name: str
    total_pages: int
    chunk_count: int
    status: str
    task_id: str | None = None


class ParsePreviewResponse(BaseModel):
    file_name: str
    total_pages: int
    chunks: list[dict]
    markdown_preview: str


class DocumentUpdateRequest(BaseModel):
    name: str | None = None
    metadata: dict | None = None


class ParseConfigRequest(BaseModel):
    use_ocr: bool = False
    use_vlm: bool = False
    allow_fallback: bool = True
    chunk_size: int = Field(default=500, ge=100, le=4000)
    chunk_overlap: int = Field(default=50, ge=0, le=1000)
    timeout_seconds: int = Field(default=300, ge=30, le=1800)
    extract_tables: bool | None = None


# ============================================================
# 文档上传（带状态机）
# 避坑指南：
# 1. 上传前先创建 pending 记录
# 2. 解析过程用 BackgroundTasks 异步执行
# 3. 解析完成后更新 status 为 success/failed
# ============================================================
@router.post("/upload", response_model=DocumentUploadResponse)
async def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    parse_config_json: str = Form("{}"),
    metadata_json: str = Form("{}"),
    project_id: str = Form(""),
    user: dict = Depends(get_current_user),
):
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="仅支持 PDF 文件")

    try:
        parse_config = ParseConfigRequest.model_validate(json.loads(parse_config_json or "{}"))
        metadata = json.loads(metadata_json or "{}")
        if not isinstance(metadata, dict):
            raise ValueError("metadata 必须是 JSON 对象")
        metadata = _infer_metadata(file.filename or "", metadata)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"解析参数无效: {exc}") from exc

    document_id = uuid.uuid4().hex
    task_id = uuid.uuid4().hex
    upload_dir = Path(config.UPLOAD_DIR).resolve()
    upload_dir.mkdir(parents=True, exist_ok=True)
    # 永不以用户文件名作为存储名，避免同名覆盖和 Windows 文件占用冲突。
    file_path = upload_dir / f"{document_id}.pdf"
    content = await file.read()
    await file.close()
    if not content:
        raise HTTPException(status_code=400, detail="PDF 文件为空")
    if not content.startswith(b"%PDF-"):
        raise HTTPException(status_code=400, detail="文件内容不是有效的 PDF")

    session = get_session()
    try:
        doc_record = Document(
            id=document_id,
            name=file.filename,
            file_path=str(file_path),
            file_size=len(content),
            status=config.DOC_STATUS["PENDING"],
            uploaded_by=user.get("sub", ""),
            project_id=project_id,
            meta_tags=metadata,
            parse_config=parse_config.model_dump(),
        )
        session.add(doc_record)
        session.add(ParseJob(
            document_id=document_id,
            task_id=task_id,
            status="pending",
            stage="queued",
            parse_config=parse_config.model_dump(),
        ))
        session.commit()
    finally:
        session.close()

    try:
        file_path.write_bytes(content)
    except Exception as exc:
        logger.exception("上传文件落盘失败")
        session = get_session()
        try:
            with session.begin():
                document = session.query(Document).filter(Document.id == document_id).with_for_update().first()
                job = session.query(ParseJob).filter(ParseJob.task_id == task_id).with_for_update().first()
                if document:
                    document.status = "failed"
                    document.parse_error = f"文件落盘失败: {exc}"
                if job:
                    job.status = "failed"
                    job.stage = "upload_failed"
                    job.error_type = type(exc).__name__
                    job.error_message = str(exc)[:4000]
        finally:
            session.close()
        raise HTTPException(status_code=500, detail=f"上传目录不可写: {upload_dir}") from exc

    try:
        task_kwargs = {"document_id": document_id, "parse_config": parse_config.model_dump()}
        if _celery_worker_available():
            parse_document_task.apply_async(kwargs=task_kwargs, task_id=task_id)
        else:
            background_tasks.add_task(
                _run_parse_locally, document_id, task_id, parse_config.model_dump()
            )
            logger.warning("Celery Worker 不在线，文档 %s 使用本地后台解析", document_id)
        return DocumentUploadResponse(
            document_id=document_id,
            document_name=file.filename,
            total_pages=0,
            chunk_count=0,
            status="pending",
            task_id=task_id,
        )
    except Exception as e:
        logger.exception("解析任务投递失败")
        session = get_session()
        try:
            session.execute(
                text(
                    "UPDATE documents SET status = :s, parse_error = :e, updated_at = :t WHERE id = :id"
                ),
                {
                    "s": config.DOC_STATUS["FAILED"],
                    "e": f"任务投递失败: {str(e)[:1900]}",
                    "t": datetime.now(),
                    "id": document_id,
                },
            )
            session.commit()
        finally:
            session.close()
        raise HTTPException(status_code=503, detail=f"解析任务投递失败: {str(e)[:200]}")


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
    file_path = upload_dir / f"preview-{uuid.uuid4().hex}.pdf"
    content = await file.read()
    file_path.write_bytes(content)

    preview_parser = DocumentParserPipeline(chunk_size=chunk_size, chunk_overlap=chunk_overlap)
    doc = preview_parser.process(str(file_path))
    chunks = preview_parser.to_chunks(doc)
    markdown = preview_parser.to_markdown(doc)

    return ParsePreviewResponse(
        file_name=file.filename,
        total_pages=doc.total_pages,
        chunks=chunks,
        markdown_preview=markdown[:3000],
    )


# ============================================================
# 文档列表（含状态、元数据、上传者）
# ============================================================
@router.get("/list")
def list_documents(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    keyword: str | None = None,
    status: str | None = None,
    project_id: str | None = None,
    user: dict = Depends(get_current_user),
):
    session = get_session()
    try:
        query = session.query(Document).filter(Document.deleted_at.is_(None))
        if keyword:
            query = query.filter(Document.name.ilike(f"%{keyword}%"))
        if status:
            query = query.filter(Document.status == status)
        if project_id is not None:
            query = query.filter(Document.project_id == project_id)
        total = query.count()
        docs = (
            query
            .order_by(Document.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )
        items = [
            {
                "id": d.id,
                "name": d.name,
                "file_size": d.file_size,
                "total_pages": d.total_pages,
                "chunk_count": d.chunk_count,
                "status": d.status,
                "parse_error": d.parse_error,
                "parse_quality": d.parse_quality,
                "metadata": d.meta_tags,
                "uploaded_by": d.uploaded_by,
                "project_id": d.project_id,
                "created_at": d.created_at.isoformat() if d.created_at else None,
                "updated_at": d.updated_at.isoformat() if d.updated_at else None,
            }
            for d in docs
        ]
        return {"items": items, "total": total, "page": page, "page_size": page_size}
    finally:
        session.close()


@router.get("/{document_id}")
def get_document(document_id: str, user: dict = Depends(get_current_user)):
    session = get_session()
    try:
        doc = session.query(Document).filter(Document.id == document_id, Document.deleted_at.is_(None)).first()
        if not doc:
            raise HTTPException(status_code=404, detail="文档不存在")
        return {
            "id": doc.id,
            "name": doc.name,
            "file_size": doc.file_size,
            "total_pages": doc.total_pages,
            "chunk_count": doc.chunk_count,
            "status": doc.status,
            "parse_error": doc.parse_error,
            "parse_traceback": doc.parse_traceback,
            "parse_config": doc.parse_config,
            "parse_quality": doc.parse_quality,
            "metadata": doc.meta_tags,
            "uploaded_by": doc.uploaded_by,
            "created_at": doc.created_at.isoformat() if doc.created_at else None,
            "updated_at": doc.updated_at.isoformat() if doc.updated_at else None,
        }
    finally:
        session.close()


@router.put("/{document_id}")
def update_document(
    document_id: str,
    req: DocumentUpdateRequest,
    admin: dict = Depends(require_admin),
):
    session = get_session()
    try:
        doc = session.query(Document).filter(Document.id == document_id, Document.deleted_at.is_(None)).with_for_update().first()
        if not doc:
            raise HTTPException(status_code=404, detail="文档不存在")
        if req.name is not None:
            doc.name = req.name
        metadata_changed = req.metadata is not None and req.metadata != (doc.meta_tags or {})
        if req.metadata is not None:
            doc.meta_tags = req.metadata
        doc.version = (doc.version or 0) + 1
        version = doc.version
        session.commit()
        if metadata_changed:
            try:
                sync_document_metadata_task.apply_async(
                    kwargs={"document_id": document_id, "expected_version": version},
                    task_id=f"metadata-{document_id}-{version}",
                )
            except Exception as exc:
                logger.warning("Metadata 异步同步投递失败，改为同步执行: %s", exc)
                sync_document_metadata_task(document_id, version)
        return {"message": "文档已更新", "version": version, "vector_sync_queued": metadata_changed}
    finally:
        session.close()


@router.delete("/{document_id}")
def delete_document(document_id: str, admin: dict = Depends(require_admin)):
    session = get_session()
    try:
        doc = session.query(Document).filter(Document.id == document_id, Document.deleted_at.is_(None)).first()
        if not doc:
            raise HTTPException(status_code=404, detail="文档不存在")
        doc.deleted_at = datetime.utcnow()
        doc.status = "deleted"
        session.commit()
    finally:
        session.close()
    pipeline.delete_document(document_id)
    return {"message": "文档已删除", "document_id": document_id}


@router.get("/{document_id}/chunks")
def get_document_chunks(document_id: str, user: dict = Depends(get_current_user)):
    from storage.pgvector_store import get_document_chunks
    chunks = get_document_chunks(document_id)
    return chunks


@router.post("/{document_id}/reparse")
def reparse_document(
    document_id: str,
    background_tasks: BackgroundTasks,
    parse_config: ParseConfigRequest | None = None,
    admin: dict = Depends(require_admin),
):
    session = get_session()
    try:
        doc = session.query(Document).filter(Document.id == document_id, Document.deleted_at.is_(None)).with_for_update().first()
        if not doc:
            raise HTTPException(status_code=404, detail="文档不存在")
        if not os.path.exists(doc.file_path):
            raise HTTPException(status_code=404, detail="原始文件不存在")

        if doc.status not in ("failed", "success"):
            raise HTTPException(status_code=409, detail=f"当前状态 {doc.status} 不允许重新解析")
        effective_config = (parse_config or ParseConfigRequest.model_validate(doc.parse_config or {})).model_dump()
        task_id = uuid.uuid4().hex
        doc.status = "pending"
        doc.parse_error = ""
        doc.parse_traceback = ""
        doc.parse_config = effective_config
        session.add(ParseJob(document_id=document_id, task_id=task_id, status="pending", stage="queued", parse_config=effective_config))
        session.commit()
        if _celery_worker_available():
            parse_document_task.apply_async(kwargs={"document_id": document_id, "parse_config": effective_config}, task_id=task_id)
        else:
            background_tasks.add_task(_run_parse_locally, document_id, task_id, effective_config)
            logger.warning("Celery Worker 不在线，文档 %s 使用本地后台重新解析", document_id)
        return {"message": "文档已进入重新解析队列", "document_id": document_id, "task_id": task_id, "status": "pending"}
    except HTTPException:
        session.rollback()
        raise
    except Exception as e:
        logger.error(f"重新解析失败: {e}")
        session.execute(
            text("UPDATE documents SET status = :s, parse_error = :e WHERE id = :id"),
            {"s": config.DOC_STATUS["FAILED"], "e": str(e)[:2000], "id": document_id},
        )
        session.commit()
        raise HTTPException(status_code=503, detail=f"重新解析任务投递失败: {str(e)[:200]}")
    finally:
        session.close()


@router.get("/{document_id}/parse-jobs")
def list_parse_jobs(document_id: str, admin: dict = Depends(require_admin)):
    session = get_session()
    try:
        jobs = session.query(ParseJob).filter(ParseJob.document_id == document_id).order_by(ParseJob.created_at.desc()).all()
        return [{
            "id": job.id, "task_id": job.task_id, "status": job.status,
            "stage": job.stage, "progress": job.progress, "attempt": job.attempt,
            "parse_config": job.parse_config, "checkpoint": job.checkpoint,
            "error_type": job.error_type, "error_message": job.error_message,
            "error_traceback": job.error_traceback, "quality": job.quality,
            "created_at": job.created_at.isoformat() if job.created_at else None,
            "updated_at": job.updated_at.isoformat() if job.updated_at else None,
        } for job in jobs]
    finally:
        session.close()
