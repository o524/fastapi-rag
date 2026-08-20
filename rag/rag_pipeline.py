import os
import hashlib
import uuid
import json
import logging
from typing import Generator

from document_parser.pipeline import DocumentParserPipeline
from rag.embedding import get_embeddings_batch, get_embedding
from rag.retriever import hybrid_retrieve, hybrid_retrieve_with_diagnostics
from rag.generator import generate_answer, generate_with_stream, get_last_usage
from rag.context import ContextManager
from storage.pgvector_store import (
    insert_chunks,
    save_document,
    delete_document_chunks,
    list_documents,
    search_chunks,
    search_chunks_with_filter,
)
from storage.redis_cache import cache_query_result, get_cached_query_result
from storage.models import Document
import config

logger = logging.getLogger(__name__)


class RAGPipeline:
    """
    RAG 核心流水线 — 支持动态岗位角色过滤

    避坑指南：
    1. metadata_filter 在检索阶段生效，减少无关文档干扰
    2. prompt_suffix 在生成阶段动态拼接，注入岗位专业话术
    3. 两个机制独立工作，互不干扰
    """

    def __init__(self):
        self.parser = DocumentParserPipeline(
            chunk_size=config.CHUNK_SIZE,
            chunk_overlap=config.CHUNK_OVERLAP,
        )

    def ingest_document(
        self, pdf_path: str, document_name: str, document_id: str | None = None
    ) -> dict:
        if document_id is None:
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
        metadata_filter: dict | None = None,
        prompt_suffix: str = "",
        model_id: str | None = None,
        user_id: str = "",
        supplemental_context: str = "",
        supplemental_sources: list[str] | None = None,
    ) -> dict:
        """
        核心问答接口 — 支持岗位角色动态过滤

        Args:
            metadata_filter: 岗位角色的元数据过滤条件，如 {"chip_platform": "ESP32"}
            prompt_suffix: 岗位角色的 Prompt 后缀，如 "你正在协助一位 ESP32 嵌入式开发工程师..."
        """
        from storage.runtime_config import refresh_runtime_config
        refresh_runtime_config()
        if session_id is None:
            session_id = hashlib.md5(question.encode()).hexdigest()[:16]

        context_mgr = ContextManager(session_id, user_id)

        # ★ 核心：使用 metadata_filter 进行岗位过滤检索
        retrieved, retrieval_diagnostics = hybrid_retrieve_with_diagnostics(
            question,
            top_k=top_k,
            document_ids=document_ids,
            metadata_filter=metadata_filter,
        )

        context_text = ContextManager.assemble_context(retrieved)
        if supplemental_context.strip():
            context_text = ("本地项目源码上下文：\n" + supplemental_context + "\n\n" + context_text).strip()
        history = context_mgr.get_history()

        # ★ 核心：动态拼接岗位 Prompt 后缀
        system_prompt = config.SYSTEM_PROMPT_BASE
        if prompt_suffix:
            system_prompt = system_prompt + "\n\n" + prompt_suffix

        token_count = len(context_text) // 2
        answer = generate_answer(
            question, context_text, history, system_prompt=system_prompt, model_id=model_id,
            actor_id=user_id,
        )
        usage = get_last_usage()

        context_mgr.add_turn("user", question)
        message_id = context_mgr.add_turn("assistant", answer)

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
        sources.extend({"document_name": path, "page_number": 0, "heading": "本地项目源码",
                        "score": 1.0, "snippet": "本地项目文件"} for path in (supplemental_sources or []))

        result = {
            "question": question,
            "answer": answer,
            "sources": sources,
            "session_id": session_id,
            "message_id": message_id,
            "token_usage": {
                "prompt_tokens": usage.prompt_tokens,
                "completion_tokens": usage.completion_tokens,
                "total_tokens": usage.total_tokens,
            },
            "retrieval": retrieval_diagnostics,
        }

        return result

    def query_stream(
        self,
        question: str,
        session_id: str | None = None,
        document_ids: list[str] | None = None,
        top_k: int | None = None,
        metadata_filter: dict | None = None,
        prompt_suffix: str = "",
        model_id: str | None = None,
        user_id: str = "",
        supplemental_context: str = "",
        supplemental_sources: list[str] | None = None,
    ) -> Generator[str, None, None]:
        from storage.runtime_config import refresh_runtime_config
        refresh_runtime_config()
        if session_id is None:
            session_id = hashlib.md5(question.encode()).hexdigest()[:16]

        context_mgr = ContextManager(session_id, user_id)

        # ★ 岗位角色过滤检索
        retrieved, retrieval_diagnostics = hybrid_retrieve_with_diagnostics(
            question,
            top_k=top_k,
            document_ids=document_ids,
            metadata_filter=metadata_filter,
        )

        context_text = ContextManager.assemble_context(retrieved)
        if supplemental_context.strip():
            context_text = ("本地项目源码上下文：\n" + supplemental_context + "\n\n" + context_text).strip()
        history = context_mgr.get_history()

        context_mgr.add_turn("user", question)

        # ★ 动态拼接岗位 Prompt
        system_prompt = config.SYSTEM_PROMPT_BASE
        if prompt_suffix:
            system_prompt = system_prompt + "\n\n" + prompt_suffix

        source_items = [
                {
                    "document_name": r["document_name"],
                    "page_number": r["page_number"],
                    "heading": r.get("heading", ""),
                    "score": r["score"],
                    "snippet": r["content"][:200],
                }
                for r in retrieved
            ]
        source_items.extend({"document_name": path, "page_number": 0, "heading": "本地项目源码",
                             "score": 1.0, "snippet": "本地项目文件"} for path in (supplemental_sources or []))
        sources = json.dumps(source_items, ensure_ascii=False)

        yield f"data: {json.dumps({'type': 'meta', 'session_id': session_id, 'sources': json.loads(sources), 'retrieval': retrieval_diagnostics}, ensure_ascii=False)}\n\n"

        full_answer = ""
        for token in generate_with_stream(
            question, context_text, history, system_prompt=system_prompt, model_id=model_id,
            actor_id=user_id,
        ):
            full_answer += token
            yield f"data: {json.dumps({'type': 'token', 'content': token}, ensure_ascii=False)}\n\n"

        message_id = context_mgr.add_turn("assistant", full_answer)
        usage = get_last_usage()
        yield f"data: {json.dumps({'type': 'done', 'message_id': message_id, 'token_usage': {'prompt_tokens': usage.prompt_tokens, 'completion_tokens': usage.completion_tokens, 'total_tokens': usage.total_tokens}}, ensure_ascii=False)}\n\n"

    def get_history(self, session_id: str, user_id: str = "") -> list[dict]:
        return ContextManager(session_id, user_id).get_history()

    def clear_history(self, session_id: str, user_id: str = ""):
        ContextManager(session_id, user_id).clear_history()

    def export_history(self, session_id: str, user_id: str = "") -> dict:
        history = ContextManager(session_id, user_id).get_history()
        return {
            "session_id": session_id,
            "turns": len(history) // 2,
            "history": history,
            "exported_at": __import__("datetime").datetime.now().isoformat(),
        }

    def list_documents(self) -> list[dict]:
        return list_documents()

    def delete_document(self, document_id: str):
        delete_document_chunks(document_id)

    def search_documents(
        self, query: str, top_k: int = 10, metadata_filter: dict | None = None,
        document_ids: list[str] | None = None,
    ) -> list[dict]:
        return search_chunks_with_filter(query, top_k=top_k, metadata_filter=metadata_filter, document_ids=document_ids)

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
