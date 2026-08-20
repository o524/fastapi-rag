import logging

from rag.embedding import get_embedding
from storage.pgvector_store import vector_search, keyword_search, search_chunks_with_filter, has_searchable_chunks
import config

logger = logging.getLogger(__name__)


def hybrid_retrieve_with_diagnostics(
    query: str,
    top_k: int | None = None,
    document_ids: list[str] | None = None,
    metadata_filter: dict | None = None,
) -> tuple[list[dict], dict]:
    top_k = top_k or config.TOP_K
    threshold = config.SIMILARITY_THRESHOLD
    diagnostics = {"strategy": "no_context", "degraded": True, "threshold_used": threshold,
                   "vector_count": 0, "keyword_count": 0, "metadata_filter": metadata_filter or {}}
    if not has_searchable_chunks():
        diagnostics.update(result_count=0, reason="empty_knowledge_base")
        return [], diagnostics
    vector_results: list[dict] = []
    try:
        vector_results = vector_search(
            get_embedding(query), top_k=top_k * 3,
            document_ids=document_ids, metadata_filter=metadata_filter,
        )
        diagnostics["vector_count"] = len(vector_results)
        strong = [item for item in vector_results if item.get("score", 0) >= threshold]
        if len(strong) >= min(3, top_k):
            diagnostics.update(strategy="vector", degraded=False, result_count=len(strong[:top_k]))
            return strong[:top_k], diagnostics
    except Exception as exc:
        diagnostics["vector_error"] = type(exc).__name__
        logger.warning("向量检索失败，降级到关键词检索: %s", exc)

    relaxed_threshold = max(0.15, threshold * 0.6)
    relaxed = [item for item in vector_results if item.get("score", 0) >= relaxed_threshold]
    diagnostics["threshold_used"] = relaxed_threshold
    try:
        if metadata_filter:
            keyword_results = search_chunks_with_filter(query, top_k=top_k * 2, metadata_filter=metadata_filter, document_ids=document_ids)
            # all 条件无结果时降级为角色条件 any，不取消角色隔离。
            if not keyword_results and len(metadata_filter) > 1:
                candidates = []
                for key, value in metadata_filter.items():
                    candidates.extend(search_chunks_with_filter(query, top_k=top_k, metadata_filter={key: value}, document_ids=document_ids))
                keyword_results = _deduplicate(candidates)
                diagnostics["metadata_mode"] = "any"
        else:
            keyword_results = keyword_search(query, top_k=top_k * 2, document_ids=document_ids)
        diagnostics["keyword_count"] = len(keyword_results)
    except Exception as exc:
        diagnostics["keyword_error"] = type(exc).__name__
        keyword_results = []
        logger.warning("关键词检索失败: %s", exc)

    merged = _rrf(relaxed, keyword_results, top_k)
    if merged:
        diagnostics.update(strategy="vector_relaxed+keyword", result_count=len(merged))
        return merged, diagnostics
    diagnostics["result_count"] = 0
    return [], diagnostics


def hybrid_retrieve(
    query: str,
    top_k: int | None = None,
    document_ids: list[str] | None = None,
    metadata_filter: dict | None = None,
) -> list[dict]:
    """
    混合检索 — 支持岗位角色元数据过滤

    避坑指南：
    1. metadata_filter 非空时，使用 search_chunks_with_filter 做 JSONB 过滤
    2. 向量检索目前不支持 metadata_filter（需要 pgvector + JSONB 联合查询），
       但有 filter 时退化为纯关键词搜索 + JSONB 过滤
    3. 无 filter 时保持原有混合检索逻辑
    """
    return hybrid_retrieve_with_diagnostics(query, top_k, document_ids, metadata_filter)[0]


def _deduplicate(items: list[dict]) -> list[dict]:
    output = {}
    for item in items:
        output[item.get("chunk_id") or item["content"]] = item
    return list(output.values())


def _rrf(vector_results: list[dict], keyword_results: list[dict], top_k: int) -> list[dict]:
    scores, records = {}, {}
    for results in (vector_results, keyword_results):
        for rank, item in enumerate(results, 1):
            key = item.get("chunk_id") or item["content"]
            records[key] = item
            scores[key] = scores.get(key, 0.0) + 1.0 / (60 + rank)
    output = []
    for key in sorted(scores, key=scores.get, reverse=True)[:top_k]:
        item = dict(records[key]); item["score"] = round(scores[key], 6); output.append(item)
    return output


def _merge_hybrid_results(
    vector_results: list[dict],
    keyword_results: list[dict],
    top_k: int,
) -> list[dict]:
    seen = set()
    merged: list[dict] = []
    vector_weight = 0.6
    keyword_weight = 0.4

    vector_map = {r["content"]: r for r in vector_results}
    keyword_map = {r["content"]: r for r in keyword_results}

    all_contents = set(vector_map.keys()) | set(keyword_map.keys())
    scored = []

    for content in all_contents:
        v_score = vector_map[content]["score"] if content in vector_map else 0
        k_score = keyword_map[content]["score"] if content in keyword_map else 0
        final_score = v_score * vector_weight + k_score * keyword_weight
        source = vector_map.get(content) or keyword_map.get(content)
        if source:
            source["score"] = round(final_score, 4)
            scored.append(source)

    scored.sort(key=lambda x: x["score"], reverse=True)
    for item in scored:
        if item["content"] not in seen:
            seen.add(item["content"])
            merged.append(item)
            if len(merged) >= top_k:
                break
    return merged
