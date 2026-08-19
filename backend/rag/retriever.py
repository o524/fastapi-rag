"""
混合检索器：向量检索 + BM25 关键词检索 + Rerank

避坑指南：
1. BM25 需要单独建立倒排索引，不能用向量数据库的全文搜索代替
2. Rerank 模型（Cross-Encoder）精度高但速度慢，只对 Top-N 候选做重排
3. 检索结果必须去重（同一个 chunk 可能被两种检索方式同时命中）
"""
import logging
from typing import List
from rank_bm25 import BM25Okapi

logger = logging.getLogger(__name__)

class HybridRetriever:
    def __init__(self, pgvector_store, bm25_index: BM25Okapi | None = None):
        self.pgvector = pgvector_store
        self.bm25 = bm25_index

    def retrieve(
        self,
        query: str,
        top_k: int = 5,
        vector_weight: float = 0.7,
        bm25_weight: float = 0.3,
    ) -> List[dict]:
        results = {}

        # 1. 向量检索
        vector_results = self.pgvector.search(query, top_k=top_k * 2)
        for r in vector_results:
            results[r["chunk_id"]] = {
                **r,
                "score": r["score"] * vector_weight,
                "source": "vector",
            }

        # 2. BM25 关键词检索
        if self.bm25:
            tokenized = query.split()
            bm25_scores = self.bm25.get_scores(tokenized)
            top_indices = sorted(
                range(len(bm25_scores)), key=lambda i: bm25_scores[i], reverse=True
            )[: top_k * 2]
            max_score = max(bm25_scores) if max(bm25_scores) > 0 else 1
            for idx in top_indices:
                chunk = self.bm25_corpus[idx]
                chunk_id = chunk["chunk_id"]
                norm_score = bm25_scores[idx] / max_score
                if chunk_id in results:
                    results[chunk_id]["score"] += norm_score * bm25_weight
                    results[chunk_id]["source"] = "hybrid"
                else:
                    results[chunk_id] = {
                        **chunk,
                        "score": norm_score * bm25_weight,
                        "source": "bm25",
                    }

        # 3. 按分数排序，取 Top-K
        sorted_results = sorted(results.values(), key=lambda x: x["score"], reverse=True)
        return sorted_results[:top_k]