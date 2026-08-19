"""
用户端 — 多格式导出 API

避坑指南：
1. 导出是耗时操作，生产环境应使用 BackgroundTasks 或 Celery
2. 返回 StreamingResponse 时需正确设置 Content-Disposition 和 Media Type
3. 文件名需 URL 编码，防止中文乱码
"""
from urllib.parse import quote
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from backend.core.security import require_user
from backend.export.word_exporter import export_conversation_to_docx
from backend.export.pdf_exporter import export_conversation_to_pdf
from rag.rag_pipeline import pipeline

router = APIRouter(prefix="/export", tags=["用户端-导出"])

@router.get("/conversation/{session_id}")
def export_conversation(
    session_id: str,
    format: str = Query("json", description="json / markdown / txt / docx / pdf"),
    user: dict = Depends(require_user),
):
    history = pipeline.get_history(session_id)
    if not history:
        raise HTTPException(status_code=404, detail="会话不存在或已过期")

    if format == "json":
        return pipeline.export_history(session_id)

    if format == "txt":
        lines = [
            f"会话导出: {session_id}",
            f"导出时间: {__import__('datetime').datetime.now().isoformat()}",
            "",
        ]
        for turn in history:
            role = "用户" if turn["role"] == "user" else "助手"
            lines.append(f"## {role}")
            lines.append(turn["content"])
            lines.append("")
        return Response("\n".join(lines), media_type="text/plain; charset=utf-8")

    if format == "markdown":
        lines = [
            f"# RAG 会话导出",
            f"**会话 ID**: `{session_id}`",
            f"**轮次**: {len(history) // 2}",
            f"---",
        ]
        for turn in history:
            role = "### 👤 用户" if turn["role"] == "user" else "### 🤖 助手"
            lines.append(role)
            lines.append("")
            lines.append(turn["content"])
            lines.append("")
        return Response("\n".join(lines), media_type="text/markdown; charset=utf-8")

    if format == "docx":
        content = export_conversation_to_docx(history, session_id)
        filename = quote(f"rag-会话-{session_id[:8]}.docx")
        return Response(
            content,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
        )

    if format == "pdf":
        content = export_conversation_to_pdf(history, session_id)
        filename = quote(f"rag-会话-{session_id[:8]}.pdf")
        return Response(
            content,
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
        )

    raise HTTPException(status_code=400, detail=f"不支持的格式: {format}")