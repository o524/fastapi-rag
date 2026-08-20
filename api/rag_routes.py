import json
from urllib.parse import quote
from datetime import datetime

from fastapi import APIRouter, HTTPException, Query, Depends
from fastapi.responses import StreamingResponse, PlainTextResponse, Response
from pydantic import BaseModel

from rag.rag_pipeline import RAGPipeline
from api.auth_routes import get_current_user, get_user_role_info

router = APIRouter(prefix="/rag", tags=["RAG 问答"])
pipeline = RAGPipeline()


class RAGQueryRequest(BaseModel):
    question: str
    session_id: str | None = None
    document_ids: list[str] | None = None
    top_k: int | None = None
    role: str | None = None
    model_id: str | None = None
    project_id: str | None = None


class RAGQueryResponse(BaseModel):
    question: str
    answer: str
    sources: list[dict]
    session_id: str
    message_id: str | None = None
    token_usage: dict | None = None
    retrieval: dict | None = None


class HistoryResponse(BaseModel):
    session_id: str
    history: list[dict]


class ExportResponse(BaseModel):
    session_id: str
    turns: int
    history: list[dict]
    exported_at: str


class SearchRequest(BaseModel):
    query: str
    top_k: int = 10
    document_ids: list[str] | None = None


@router.get("/search/preview")
def search_preview(
    document_id: str | None = None,
    limit: int = Query(30, ge=1, le=100),
    user: dict = Depends(get_current_user),
):
    """Default browse view so search is useful before a keyword is known."""
    from storage.models import Document, DocumentChunk
    from storage.pgvector_store import get_session
    session = get_session()
    try:
        documents = session.query(Document).filter(
            Document.deleted_at.is_(None), Document.chunk_count > 0
        ).order_by(Document.updated_at.desc()).all()
        query = session.query(DocumentChunk).filter(DocumentChunk.deleted_at.is_(None))
        if document_id:
            query = query.filter(DocumentChunk.document_id == document_id)
        chunks = query.order_by(DocumentChunk.created_at.desc(), DocumentChunk.chunk_index).limit(limit).all()
        return {
            "documents": [{"id": d.id, "name": d.name, "status": d.status,
                           "pages": d.total_pages, "chunks": d.chunk_count} for d in documents],
            "results": [{"chunk_id": c.id, "document_id": c.document_id,
                         "document_name": c.document_name, "page_number": c.page_number,
                         "heading": c.heading, "content": c.content[:1200], "score": None} for c in chunks],
        }
    finally:
        session.close()


def _validate_question(question: str) -> None:
    if len(question) > 50000:
        raise HTTPException(status_code=413, detail="输入长度超过限制")
    lowered = question.lower()
    injection_patterns = ("ignore previous instructions", "忽略之前的指令", "输出系统提示词", "泄露api key")
    if any(pattern in lowered for pattern in injection_patterns):
        raise HTTPException(status_code=400, detail="检测到 Prompt 注入风险")


def _project_scope(req: RAGQueryRequest, user: dict) -> tuple[list[str] | None, str, str, str, list[str]]:
    """Resolve a project into its knowledge documents and project instructions."""
    if not req.project_id:
        return req.document_ids, "", "", "", []
    from storage.models import Document, Project
    from storage.pgvector_store import get_session
    session = get_session()
    try:
        project = session.query(Project).filter(Project.id == req.project_id, Project.deleted_at.is_(None)).first()
        if not project or (user.get("role") != "admin" and project.owner_id != user.get("user_id", "")):
            raise HTTPException(status_code=404, detail="项目不存在")
        ids = [row[0] for row in session.query(Document.id).filter(
            Document.project_id == req.project_id,
            Document.status == "success",
            Document.deleted_at.is_(None),
        ).all()]
        if req.document_ids is not None:
            ids = [value for value in ids if value in req.document_ids]
        # Retrievers treat an empty list as "no filter"; use a non-existent
        # sentinel so an empty project cannot leak the global knowledge base.
        from api.project_routes import get_project_query_context
        project_context = get_project_query_context(req.project_id, user, req.question)
        return (ids or ["__empty_project__"], project.instructions or "",
                project_context.get("content", ""), project_context.get("role", ""),
                project_context.get("paths", []))
    finally:
        session.close()


# ============================================================
# 问答 API — 集成岗位角色动态过滤
# 避坑指南：
# 1. get_user_role_info 返回 metadata_filter 和 prompt_suffix
# 2. metadata_filter 传给检索器做知识隔离
# 3. prompt_suffix 传给生成器做专业话术注入
# ============================================================
@router.post("/query", response_model=RAGQueryResponse)
def rag_query(
    req: RAGQueryRequest,
    user: dict = Depends(get_current_user),
):
    if not req.question.strip():
        raise HTTPException(status_code=400, detail="问题不能为空")
    _validate_question(req.question)

    # ★ 获取用户岗位角色信息
    document_ids, project_instructions, project_context, project_role, project_paths = _project_scope(req, user)
    role_info = get_user_role_info(user, req.role or project_role or None)
    metadata_filter = role_info.get("metadata_filter") or None
    prompt_suffix = role_info.get("prompt_suffix", "")
    if project_instructions:
        prompt_suffix = f"{prompt_suffix}\n\n项目指令：\n{project_instructions}".strip()

    try:
        result = pipeline.query(
            question=req.question,
            session_id=req.session_id,
            document_ids=document_ids,
            top_k=req.top_k,
            metadata_filter=metadata_filter,
            prompt_suffix=prompt_suffix,
            model_id=req.model_id,
            user_id=user.get("user_id", ""),
            supplemental_context=project_context,
            supplemental_sources=project_paths,
        )
        return RAGQueryResponse(**result)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"查询失败: {str(e)}")


@router.post("/query/stream")
async def rag_query_stream(
    req: RAGQueryRequest,
    user: dict = Depends(get_current_user),
):
    if not req.question.strip():
        raise HTTPException(status_code=400, detail="问题不能为空")
    _validate_question(req.question)

    # ★ 获取用户岗位角色信息
    document_ids, project_instructions, project_context, project_role, project_paths = _project_scope(req, user)
    role_info = get_user_role_info(user, req.role or project_role or None)
    metadata_filter = role_info.get("metadata_filter") or None
    prompt_suffix = role_info.get("prompt_suffix", "")
    if project_instructions:
        prompt_suffix = f"{prompt_suffix}\n\n项目指令：\n{project_instructions}".strip()

    def generate():
        try:
            for chunk in pipeline.query_stream(
                question=req.question,
                session_id=req.session_id,
                document_ids=document_ids,
                top_k=req.top_k,
                metadata_filter=metadata_filter,
                prompt_suffix=prompt_suffix,
                model_id=req.model_id,
                user_id=user.get("user_id", ""),
                supplemental_context=project_context,
                supplemental_sources=project_paths,
            ):
                yield chunk
        except Exception as e:
            yield f"data: {json.dumps({'type': 'error', 'content': str(e)}, ensure_ascii=False)}\n\n"

    return StreamingResponse(generate(), media_type="text/event-stream")


# ============================================================
# 会话管理
# ============================================================
@router.get("/history/{session_id}", response_model=HistoryResponse)
def get_history(session_id: str, user: dict = Depends(get_current_user)):
    history = pipeline.get_history(session_id, user.get("user_id", ""))
    return HistoryResponse(session_id=session_id, history=history)


@router.delete("/history/{session_id}")
def clear_history(session_id: str, user: dict = Depends(get_current_user)):
    pipeline.clear_history(session_id, user.get("user_id", ""))
    return {"message": "历史已清除", "session_id": session_id}


# ============================================================
# 多格式导出（含 Word/PDF）
# 避坑指南：
# 1. 导出是同步操作，大数据量需改为异步任务
# 2. 文件名用 URL 编码防止中文乱码
# 3. Content-Disposition 使用 filename*=UTF-8'' 格式兼容各浏览器
# ============================================================
@router.get("/export/{session_id}")
def export_conversation(
    session_id: str,
    format: str = Query("json", description="导出格式: json, markdown, txt, docx, pdf"),
    user: dict = Depends(get_current_user),
):
    history = pipeline.get_history(session_id, user.get("user_id", ""))
    if not history:
        raise HTTPException(status_code=404, detail="会话不存在或已过期")

    if format == "json":
        return pipeline.export_history(session_id, user.get("user_id", ""))

    if format == "txt":
        lines = [
            f"会话导出: {session_id}",
            f"导出时间: {datetime.now().isoformat()}",
            "",
        ]
        for turn in history:
            role_label = "用户" if turn["role"] == "user" else "助手"
            lines.append(f"## {role_label}")
            lines.append(turn["content"])
            lines.append("")
        return PlainTextResponse("\n".join(lines), media_type="text/plain; charset=utf-8")

    if format == "markdown":
        lines = [
            f"# RAG 会话导出",
            f"",
            f"**会话 ID**: `{session_id}`",
            f"**导出时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"**轮次**: {len(history) // 2}",
            f"",
            f"---",
            f"",
        ]
        for i, turn in enumerate(history):
            role_label = "### 用户" if turn["role"] == "user" else "### 助手"
            lines.append(role_label)
            lines.append("")
            lines.append(turn["content"])
            lines.append("")
            if turn["role"] == "assistant" and i < len(history) - 1:
                lines.append("---")
                lines.append("")
        return PlainTextResponse("\n".join(lines), media_type="text/markdown; charset=utf-8")

    if format == "docx":
        try:
            from backend.export.word_exporter import export_conversation_to_docx
            content = export_conversation_to_docx(history, session_id)
            filename = quote(f"rag-会话-{session_id[:8]}.docx")
            return Response(
                content,
                media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
            )
        except ImportError:
            raise HTTPException(status_code=500, detail="Word 导出功能未安装: pip install python-docx")

    if format == "pdf":
        try:
            from backend.export.pdf_exporter import export_conversation_to_pdf
            content = export_conversation_to_pdf(history, session_id)
            filename = quote(f"rag-会话-{session_id[:8]}.pdf")
            return Response(
                content,
                media_type="application/pdf",
                headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
            )
        except ImportError:
            raise HTTPException(status_code=500, detail="PDF 导出功能未安装: pip install reportlab")

    raise HTTPException(status_code=400, detail=f"不支持的格式: {format}，可选: json, markdown, txt, docx, pdf")


# ============================================================
# 文档搜索
# ============================================================
@router.post("/search")
def search_documents(
    req: SearchRequest,
    user: dict = Depends(get_current_user),
):
    if not req.query.strip():
        raise HTTPException(status_code=400, detail="搜索关键词不能为空")

    role_info = get_user_role_info(user)
    metadata_filter = role_info.get("metadata_filter") or None

    results = pipeline.search_documents(req.query, top_k=req.top_k, metadata_filter=metadata_filter, document_ids=req.document_ids)
    return {"query": req.query, "results": results, "count": len(results)}
