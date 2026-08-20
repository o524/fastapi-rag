import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from api.auth_routes import get_current_user, require_admin
from rag.rag_pipeline import RAGPipeline
from storage.models import (
    CitationCorrection, Conversation, DocumentChunk, MessageFeedback,
    MessageVersion, TrainingSample, User,
)
from storage.pgvector_store import get_session

router = APIRouter(tags=["对话修复与反馈"])
pipeline = RAGPipeline()


@router.get("/admin/conversations")
def admin_list_conversations(
    page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
    session_id: str | None = None, username: str | None = None,
    admin: dict = Depends(require_admin),
):
    session = get_session()
    try:
        query = session.query(Conversation).filter(Conversation.deleted_at.is_(None))
        if session_id:
            query = query.filter(Conversation.session_id == session_id)
        if username:
            user_ids = session.query(User.id).filter(User.username.ilike(f"%{username}%"))
            query = query.filter(Conversation.user_id.in_(user_ids))
        session_rows = query.with_entities(
            Conversation.session_id, __import__('sqlalchemy').func.max(Conversation.updated_at).label("last_at")
        ).group_by(Conversation.session_id).order_by(__import__('sqlalchemy').func.max(Conversation.updated_at).desc()).offset((page - 1) * page_size).limit(page_size).all()
        session_ids = [row[0] for row in session_rows]
        total = query.with_entities(Conversation.session_id).distinct().count()
        items = []
        for sid in session_ids:
            messages = query.filter(Conversation.session_id == sid).order_by(Conversation.turn_index).all()
            owner = session.query(User).filter(User.id == (messages[0].user_id if messages else "")).first()
            items.append({
                "session_id": sid, "username": owner.username if owner else "unknown",
                "message_count": len(messages),
                "history": [{"id": m.id, "role": m.role, "content": m.content, "turn_index": m.turn_index} for m in messages],
                "updated_at": messages[-1].updated_at.isoformat() if messages and messages[-1].updated_at else None,
                "title": next((m.content[:80] for m in messages if m.role == "user"), "未命名会话"),
                "last_message": messages[-1].content[:160] if messages else "",
            })
        return {"items": items, "total": total, "page": page, "page_size": page_size}
    finally:
        session.close()


class EditMessageRequest(BaseModel):
    content: str = Field(min_length=1, max_length=50000)


class FeedbackRequest(BaseModel):
    rating: str = Field(pattern="^(up|down)$")
    reasons: list[str] = []
    comment: str = Field(default="", max_length=4000)
    expected_answer: str = Field(default="", max_length=20000)


class CitationCorrectionRequest(BaseModel):
    corrected_chunk_id: str
    original_citation_id: str | None = None
    reason: str = Field(min_length=2, max_length=2000)


def _owned_message(session, session_id: str, message_id: str, user_id: str):
    return session.query(Conversation).filter(
        Conversation.id == message_id,
        Conversation.session_id == session_id,
        Conversation.user_id == user_id,
        Conversation.deleted_at.is_(None),
    ).first()


def _ensure_version(session, message: Conversation) -> MessageVersion:
    version = session.query(MessageVersion).filter(
        MessageVersion.session_id == message.session_id,
        MessageVersion.turn_index == message.turn_index,
        MessageVersion.is_current.is_(True),
    ).first()
    if version:
        return version
    version = MessageVersion(
        session_id=message.session_id,
        user_id=message.user_id,
        role=message.role,
        content=message.content,
        turn_index=message.turn_index,
        version=1,
        is_current=True,
        generation_status="success",
    )
    session.add(version)
    session.flush()
    return version


@router.patch("/conversations/{session_id}/messages/{message_id}")
def edit_history_message(
    session_id: str,
    message_id: str,
    req: EditMessageRequest,
    user: dict = Depends(get_current_user),
):
    session = get_session()
    try:
        user_id = user.get("user_id", "")
        message = _owned_message(session, session_id, message_id, user_id)
        if not message or message.role != "user":
            raise HTTPException(404, "用户消息不存在")
        old_version = _ensure_version(session, message)
        old_version.is_current = False
        session.query(Conversation).filter(
            Conversation.session_id == session_id,
            Conversation.user_id == user_id,
            Conversation.turn_index >= message.turn_index,
        ).delete(synchronize_session=False)
        session.add(MessageVersion(
            session_id=session_id, parent_id=old_version.id, role="user",
            content=req.content, turn_index=message.turn_index,
            version=old_version.version + 1, is_current=True,
        ))
        session.commit()
    finally:
        session.close()
    return pipeline.query(req.content, session_id=session_id, user_id=user_id)


@router.post("/conversations/{session_id}/messages/{message_id}/regenerate")
def regenerate_answer(
    session_id: str,
    message_id: str,
    user: dict = Depends(get_current_user),
):
    session = get_session()
    try:
        user_id = user.get("user_id", "")
        answer = _owned_message(session, session_id, message_id, user_id)
        if not answer or answer.role != "assistant":
            raise HTTPException(404, "回答不存在")
        question = session.query(Conversation).filter(
            Conversation.session_id == session_id,
            Conversation.user_id == user_id,
            Conversation.role == "user",
            Conversation.turn_index < answer.turn_index,
        ).order_by(Conversation.turn_index.desc()).first()
        if not question:
            raise HTTPException(409, "回答缺少对应问题")
        old_version = _ensure_version(session, answer)
        old_version.is_current = False
        question_text = question.content
        session.query(Conversation).filter(
            Conversation.session_id == session_id,
            Conversation.user_id == user_id,
            Conversation.turn_index >= question.turn_index,
        ).delete(synchronize_session=False)
        session.commit()
    finally:
        session.close()
    return pipeline.query(question_text, session_id=session_id, user_id=user_id)


@router.put("/messages/{message_id}/feedback")
def submit_feedback(
    message_id: str,
    req: FeedbackRequest,
    user: dict = Depends(get_current_user),
):
    user_id = user.get("user_id") or user.get("sub", "")
    session = get_session()
    try:
        message = session.query(Conversation).filter(
            Conversation.id == message_id, Conversation.role == "assistant", Conversation.user_id == user_id
        ).first()
        if not message:
            raise HTTPException(404, "回答不存在")
        row = session.query(MessageFeedback).filter_by(message_id=message_id, user_id=user_id).first()
        if not row:
            row = MessageFeedback(id=uuid.uuid4().hex, message_id=message_id, user_id=user_id)
            session.add(row)
        row.rating, row.reasons = req.rating, req.reasons
        row.comment, row.expected_answer = req.comment, req.expected_answer
        row.status = "open" if req.rating == "down" else "closed"
        session.commit()
        return {"message": "反馈已提交", "feedback_id": row.id}
    finally:
        session.close()


@router.get("/admin/bad-cases")
def list_bad_cases(
    page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
    status: str | None = None, admin: dict = Depends(require_admin),
):
    session = get_session()
    try:
        query = session.query(MessageFeedback).filter(MessageFeedback.rating == "down")
        if status:
            query = query.filter(MessageFeedback.status == status)
        total = query.count()
        rows = query.order_by(MessageFeedback.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
        return {"items": [{
            "id": row.id, "message_id": row.message_id, "reasons": row.reasons,
            "comment": row.comment, "expected_answer": row.expected_answer,
            "status": row.status, "created_at": row.created_at.isoformat() if row.created_at else None,
        } for row in rows], "total": total, "page": page, "page_size": page_size}
    finally:
        session.close()


@router.post("/admin/bad-cases/{feedback_id}/convert/{sample_type}")
def convert_bad_case(
    feedback_id: str, sample_type: str, admin: dict = Depends(require_admin),
):
    if sample_type not in ("sft", "rag"):
        raise HTTPException(400, "sample_type 仅支持 sft 或 rag")
    session = get_session()
    try:
        feedback = session.query(MessageFeedback).filter(MessageFeedback.id == feedback_id).with_for_update().first()
        if not feedback:
            raise HTTPException(404, "反馈不存在")
        if not feedback.expected_answer.strip():
            raise HTTPException(409, "请先填写期望答案")
        answer = session.query(Conversation).filter(Conversation.id == feedback.message_id).first()
        question = session.query(Conversation).filter(
            Conversation.session_id == answer.session_id, Conversation.role == "user",
            Conversation.turn_index < answer.turn_index,
        ).order_by(Conversation.turn_index.desc()).first()
        sample = TrainingSample(
            source_feedback_id=feedback.id, sample_type=sample_type,
            instruction=question.content if question else "", output_text=feedback.expected_answer,
            meta_tags={"original_answer": answer.content, "reasons": feedback.reasons},
            created_by=admin.get("user_id") or admin.get("sub", ""),
        )
        session.add(sample)
        feedback.status = "converted"
        session.commit()
        return {"sample_id": sample.id, "type": sample_type, "review_status": "pending"}
    finally:
        session.close()


@router.post("/admin/messages/{message_id}/citation-corrections")
def correct_citation(
    message_id: str,
    req: CitationCorrectionRequest,
    admin: dict = Depends(require_admin),
):
    session = get_session()
    try:
        message = session.query(Conversation).filter(Conversation.id == message_id, Conversation.role == "assistant").first()
        chunk = session.query(DocumentChunk).filter(DocumentChunk.id == req.corrected_chunk_id).first()
        if not message or not chunk:
            raise HTTPException(404, "回答或目标知识块不存在")
        version = _ensure_version(session, message)
        correction = CitationCorrection(
            message_id=version.id, original_citation_id=req.original_citation_id,
            corrected_document_id=chunk.document_id, corrected_chunk_id=chunk.id,
            reason=req.reason, corrected_by=admin.get("user_id") or admin.get("sub", ""),
        )
        session.add(correction)
        session.commit()
        return {"message": "引用关系已修正", "correction_id": correction.id}
    finally:
        session.close()
