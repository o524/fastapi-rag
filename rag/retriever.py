"""Hybrid retrieval used by the production RAG pipeline."""
from __future__ import annotations

import logging

import config
from rag.embedding import get_embedding
from rag.query_rewriter import rewrite_queries
from backend.rag.reranker import Reranker
from storage.pgvector_store import has_searchable_chunks, keyword_search, search_chunks_with_filter, vector_search

logger = logging.getLogger(__name__)
reranker = Reranker()


def hybrid_retrieve_with_diagnostics(
    query: str,
    top_k: int | None = None,
    document_ids: list[str] | None = None,
    metadata_filter: dict | None = None,
) -> tuple[list[dict], dict]:
    """Run both recall branches and fuse them; never bypass access filters."""
    top_k = top_k or config.TOP_K
    threshold = config.SIMILARITY_THRESHOLD
    diagnostics = {
        "strategy": "no_context", "degraded": True, "threshold_used": threshold,
        "vector_count": 0, "keyword_count": 0, "metadata_filter": metadata_filter or {},
    }
    if not has_searchable_chunks():
        diagnostics.update(result_count=0, reason="empty_knowledge_base")
        return [], diagnostics

    queries = rewrite_queries(query)
    diagnostics["rewritten_queries"] = queries
    vector_rankings: list[list[dict]] = []
    keyword_rankings: list[list[dict]] = []
    vector_results: list[dict] = []
    strong: list[dict] = []
    try:
        for variant in queries:
            vector_rankings.append(vector_search(
                get_embedding(variant), top_k=top_k * 3,
                document_ids=document_ids, metadata_filter=metadata_filter,
            ))
        # Preserve cosine scores for thresholding; RRF scores are not on the
        # same scale and must not be compared with the similarity threshold.
        vector_results = _deduplicate_max_score(vector_rankings)
        diagnostics["vector_count"] = len(vector_results)
        strong = [item for item in vector_results if item.get("score", 0) >= threshold]
    except Exception as exc:
        diagnostics["vector_error"] = type(exc).__name__
        logger.warning("Vector retrieval failed; using keyword fallback: %s", exc)

    relaxed_threshold = max(0.15, threshold * 0.6)
    relaxed = [item for item in vector_results if item.get("score", 0) >= relaxed_threshold]
    diagnostics["threshold_used"] = threshold if strong else relaxed_threshold
    try:
        for variant in queries:
            if metadata_filter:
                keyword_rankings.append(search_chunks_with_filter(
                    variant, top_k=top_k * 2, metadata_filter=metadata_filter,
                    document_ids=document_ids,
                ))
            else:
                keyword_rankings.append(keyword_search(
                    variant, top_k=top_k * 2, document_ids=document_ids,
                ))
        keyword_results = _rrf_many(keyword_rankings, top_k * 4)
        diagnostics["keyword_count"] = len(keyword_results)
    except Exception as exc:
        diagnostics["keyword_error"] = type(exc).__name__
        keyword_results = []
        logger.warning("Keyword retrieval failed: %s", exc)

    merged = _rrf(strong if strong else relaxed, keyword_results, top_k * 3)
    merged = reranker.rerank(query, merged, top_k=top_k)
    if merged:
        diagnostics.update(strategy="vector+keyword+rrf", degraded=not bool(strong), result_count=len(merged))
        return merged, diagnostics
    diagnostics["result_count"] = 0
    return [], diagnostics


def hybrid_retrieve(
    query: str,
    top_k: int | None = None,
    document_ids: list[str] | None = None,
    metadata_filter: dict | None = None,
) -> list[dict]:
    return hybrid_retrieve_with_diagnostics(query, top_k, document_ids, metadata_filter)[0]


def _rrf(vector_results: list[dict], keyword_results: list[dict], top_k: int) -> list[dict]:
    scores: dict[str, float] = {}
    records: dict[str, dict] = {}
    for results in (vector_results, keyword_results):
        for rank, item in enumerate(results, 1):
            key = str(item.get("chunk_id") or item["content"])
            records[key] = item
            scores[key] = scores.get(key, 0.0) + 1.0 / (60 + rank)
    output = []
    for key in sorted(scores, key=scores.get, reverse=True)[:top_k]:
        item = dict(records[key])
        item["score"] = round(scores[key], 6)
        output.append(item)
    return output


def _rrf_many(rankings: list[list[dict]], top_k: int) -> list[dict]:
    if not rankings:
        return []
    merged = rankings[0]
    for ranking in rankings[1:]:
        merged = _rrf(merged, ranking, top_k)
    return merged[:top_k]


def _deduplicate_max_score(rankings: list[list[dict]]) -> list[dict]:
    records: dict[str, dict] = {}
    for ranking in rankings:
        for item in ranking:
            key = str(item.get("chunk_id") or item["content"])
            if key not in records or item.get("score", 0) > records[key].get("score", 0):
                records[key] = item
    return sorted(records.values(), key=lambda item: item.get("score", 0), reverse=True)
