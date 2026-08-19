import logging
from typing import Any
from rag.embedding import get_embedding
from storage.pgvector_store import vector_search, keyword_search
from enterprise_ai_middleware import global_config

logger = logging.getLogger(__name__)


class HybridRetriever:
    """
    混合检索器：BM25（关键词） + 向量检索，加权融合。
    避坑：BM25 对中文分词不友好，使用 PostgreSQL 内置 tsvector 做简单关键词匹配；
          生产环境应集成 jieba 分词或使用 Elasticsearch。
    """

    def __init__(self):
        self.bm25_weight = global_config.rag.bm25_weight
        self.vector_weight = global_config.rag.vector_weight
        self.top_k = global_config.rag.top_k_retrieval

    def retrieve(self, query: str, variants: list[str] | None = None) -> list[dict]:
        """
        执行混合检索。支持查询变体（Rewrite 产物）以提升召回率。
        """
        all_queries = [query]
        if variants:
            all_queries.extend(variants)

        all_results: dict[str, dict] = {}
        for q in all_queries:
            query_embedding = get_embedding(q)
            vec_results = vector_search(query_embedding, top_k=self.top_k)
            kw_results = keyword_search(q, top_k=self.top_k)
            for r in vec_results:
                key = r["content"][:100]
                if key not in all_results:
                    all_results[key] = {**r, "score": r["score"] * self.vector_weight}
                else:
                    all_results[key]["score"] += r["score"] * self.vector_weight
            for r in kw_results:
                key = r["content"][:100]
                if key not in all_results:
                    all_results[key] = {**r, "score": r["score"] * self.bm25_weight}
                else:
                    all_results[key]["score"] += r["score"] * self.bm25_weight

        merged = sorted(all_results.values(), key=lambda x: x["score"], reverse=True)
        return merged[: self.top_k]