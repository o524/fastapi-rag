import logging
from typing import Any
from enterprise_ai_middleware import global_config
from enterprise_ai_middleware.module2_rag.loader import DocumentLoader
from enterprise_ai_middleware.module2_rag.chunker import MetadataAwareChunker
from enterprise_ai_middleware.module2_rag.rewriter import QueryRewriter
from enterprise_ai_middleware.module2_rag.retriever import HybridRetriever
from enterprise_ai_middleware.module2_rag.reranker import Reranker
from enterprise_ai_middleware.module1_prompt.engine import PromptEngine
from rag.embedding import get_embeddings_batch
from storage.pgvector_store import insert_chunks
from rag.context import ContextManager

logger = logging.getLogger(__name__)


class AdvancedRAGPipeline:
    """
    高级 RAG 流水线，串联所有模块。
    流程：文档加载 → 分块 → Embedding → 存储 → 查询改写 → 混合检索 → 重排序 → Prompt 生成 → 回答
    """

    def __init__(self):
        self.loader = DocumentLoader()
        self.chunker = MetadataAwareChunker()
        self.rewriter = QueryRewriter()
        self.retriever = HybridRetriever()
        self.reranker = Reranker()
        self.prompt_engine = PromptEngine()

    def ingest(self, file_path: str, document_name: str, document_id: str) -> dict:
        """
        文档入库：加载 → 分块 → Embedding → 存储。
        """
        doc = self.loader.load(file_path)
        chunks = self.chunker.chunk(doc)
        chunk_texts = [c["content"] for c in chunks]
        embeddings = get_embeddings_batch(chunk_texts)
        count = insert_chunks(document_id, document_name, chunks, embeddings)
        return {
            "document_id": document_id,
            "document_name": document_name,
            "total_pages": doc.total_pages,
            "chunk_count": count,
            "status": "completed",
        }

    def query(self, question: str, session_id: str | None = None) -> dict[str, Any]:
        """
        完整 RAG 查询：
        1. Query Rewrite → 生成改写查询和变体
        2. Hybrid Retrieval → BM25 + 向量混合检索
        3. Rerank → bge-reranker 重排序
        4. Context Assembly → 拼接上下文
        5. Prompt Generation → CoT + JSON 输出
        """
        rewrite_result = self.rewriter.rewrite(question)
        rewritten_query = rewrite_result["rewritten"]
        variants = rewrite_result["variants"]

        candidates = self.retriever.retrieve(rewritten_query, variants)
        reranked = self.reranker.rerank(question, candidates)

        context = ContextManager.assemble_context(reranked)

        result = self.prompt_engine.generate(question, context)

        result["rewritten_query"] = rewritten_query
        result["variants"] = variants
        result["retrieved_count"] = len(candidates)
        result["reranked_count"] = len(reranked)
        result["session_id"] = session_id

        return result