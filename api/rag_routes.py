from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from rag.rag_pipeline import RAGPipeline

router = APIRouter(prefix="/rag", tags=["RAG"])
pipeline = RAGPipeline()


class RAGQueryRequest(BaseModel):
    question: str
    session_id: str | None = None
    document_ids: list[str] | None = None
    top_k: int | None = None


class RAGQueryResponse(BaseModel):
    question: str
    answer: str
    sources: list[dict]
    session_id: str


class HistoryResponse(BaseModel):
    session_id: str
    history: list[dict]


@router.post("/query", response_model=RAGQueryResponse)
def rag_query(req: RAGQueryRequest):
    if not req.question.strip():
        raise HTTPException(status_code=400, detail="问题不能为空")
    result = pipeline.query(
        question=req.question,
        session_id=req.session_id,
        document_ids=req.document_ids,
        top_k=req.top_k,
    )
    return RAGQueryResponse(**result)


@router.post("/query/stream")
async def rag_query_stream(req: RAGQueryRequest):
    from fastapi.responses import StreamingResponse

    def generate():
        for token in pipeline.query_stream(
            question=req.question,
            session_id=req.session_id,
            document_ids=req.document_ids,
            top_k=req.top_k,
        ):
            yield token

    return StreamingResponse(generate(), media_type="text/plain")


@router.get("/history/{session_id}", response_model=HistoryResponse)
def get_history(session_id: str):
    history = pipeline.get_history(session_id)
    return HistoryResponse(session_id=session_id, history=history)


@router.delete("/history/{session_id}")
def clear_history(session_id: str):
    pipeline.clear_history(session_id)
    return {"message": "历史已清除", "session_id": session_id}