import hashlib
import uuid
from document_parser.pipeline import DocumentParserPipeline
from rag.embedding import get_embeddings_batch, get_embedding
from rag.retriever import hybrid_retrieve
from rag.generator import generate_answer, generate_with_stream
from rag.context import ContextManager
from storage.pgvector_store import (
    insert_chunks,
    save_document,
    delete_document_chunks,
    list_documents,
)
from storage.redis_cache import cache_query_result, get_cached_query_result
from storage.models import Document
import config


class RAGPipeline:
    def __init__(self):
        self.parser = DocumentParserPipeline(
            chunk_size=config.CHUNK_SIZE,
            chunk_overlap=config.CHUNK_OVERLAP,
        )

    def ingest_document(self, pdf_path: str, document_name: str) -> dict:
        document_id = uuid.uuid4().hex
        doc = self.parser.process(pdf_path)
        chunks = self.parser.to_chunks(doc)

        chunk_texts = [c["content"] for c in chunks]
        embeddings = get_embeddings_batch(chunk_texts)

        for i, chunk in enumerate(chunks):
            chunk["heading"] = self._detect_heading(chunk, chunks, i)
            chunk["token_count"] = len(chunk["content"]) // 2

        count = insert_chunks(document_id, document_name, chunks, embeddings)

        doc_record = Document(
            id=document_id,
            name=document_name,
            file_path=pdf_path,
            total_pages=doc.total_pages,
            chunk_count=count,
            status="completed",
        )
        save_document(doc_record)

        return {
            "document_id": document_id,
            "document_name": document_name,
            "total_pages": doc.total_pages,
            "chunk_count": count,
            "status": "completed",
        }

    def query(
        self,
        question: str,
        session_id: str | None = None,
        document_ids: list[str] | None = None,
        top_k: int | None = None,
    ) -> dict:
        if session_id is None:
            session_id = hashlib.md5(question.encode()).hexdigest()[:16]

        cached = get_cached_query_result(question)
        if cached and not document_ids:
            return cached

        context_mgr = ContextManager(session_id)
        retrieved = hybrid_retrieve(question, top_k=top_k, document_ids=document_ids)
        context_text = ContextManager.assemble_context(retrieved)
        history = context_mgr.get_history()

        answer = generate_answer(question, context_text, history)

        context_mgr.add_turn("user", question)
        context_mgr.add_turn("assistant", answer)

        sources = [
            {
                "document_name": r["document_name"],
                "page_number": r["page_number"],
                "heading": r.get("heading", ""),
                "score": r["score"],
                "snippet": r["content"][:200],
            }
            for r in retrieved
        ]

        result = {
            "question": question,
            "answer": answer,
            "sources": sources,
            "session_id": session_id,
        }

        if not document_ids:
            cache_query_result(question, result)

        return result

    def query_stream(
        self,
        question: str,
        session_id: str | None = None,
        document_ids: list[str] | None = None,
        top_k: int | None = None,
    ):
        if session_id is None:
            session_id = hashlib.md5(question.encode()).hexdigest()[:16]

        context_mgr = ContextManager(session_id)
        retrieved = hybrid_retrieve(question, top_k=top_k, document_ids=document_ids)
        context_text = ContextManager.assemble_context(retrieved)
        history = context_mgr.get_history()

        context_mgr.add_turn("user", question)

        full_answer = ""
        for token in generate_with_stream(question, context_text, history):
            full_answer += token
            yield token

        context_mgr.add_turn("assistant", full_answer)

    def get_history(self, session_id: str) -> list[dict]:
        return ContextManager(session_id).get_history()

    def clear_history(self, session_id: str):
        ContextManager(session_id).clear_history()

    def list_documents(self) -> list[dict]:
        return list_documents()

    def delete_document(self, document_id: str):
        delete_document_chunks(document_id)

    @staticmethod
    def _detect_heading(chunk: dict, all_chunks: list[dict], idx: int) -> str:
        content = chunk["content"]
        lines = content.strip().split("\n")
        for line in lines[:3]:
            line = line.strip()
            if line.startswith("## "):
                return line[3:].strip()
            if len(line) < 60 and (
                line.startswith("第") or "章" in line or "节" in line
            ):
                return line
        if idx > 0:
            prev = all_chunks[idx - 1]["content"]
            prev_lines = prev.strip().split("\n")
            last_line = prev_lines[-1].strip() if prev_lines else ""
            if last_line.startswith("## "):
                return last_line[3:].strip()
        return ""