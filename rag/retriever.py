from rag.embedding import get_embedding
from storage.pgvector_store import vector_search, keyword_search
import config


def hybrid_retrieve(
    query: str,
    top_k: int | None = None,
    document_ids: list[str] | None = None,
) -> list[dict]:
    if top_k is None:
        top_k = config.TOP_K

    query_embedding = get_embedding(query)
    vector_results = vector_search(
        query_embedding, top_k=top_k * 2, document_ids=document_ids
    )
    keyword_results = keyword_search(
        query, top_k=top_k, document_ids=document_ids
    )

    merged = _merge_hybrid_results(vector_results, keyword_results, top_k)
    return merged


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