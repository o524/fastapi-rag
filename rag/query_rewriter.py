"""LLM query rewrite with a safe original-query fallback."""
from __future__ import annotations

import json
import logging

from backend.core.llm_gateway import LLMGateway
from backend.core.model_router import get_router

logger = logging.getLogger(__name__)
gateway = LLMGateway(timeout_seconds=12.0, max_retries=1)


def rewrite_queries(question: str, actor_id: str = "") -> list[str]:
    router = get_router()
    router.reload()
    cfg = router.get_config()
    client = router.get_client()
    if not cfg or not client or len(question.strip()) < 4:
        return [question]
    prompt = (
        "将问题改写成最多3条独立的知识库检索语句。保留型号、错误码、函数名，"
        "不要回答。严格返回JSON：{\"queries\":[\"...\"]}。\n问题：" + question
    )
    try:
        result = gateway.complete(
            client=client, provider_id=cfg.id, actor_id=actor_id,
            model=cfg.model, messages=[{"role": "user", "content": prompt}],
            temperature=0.0, max_tokens=240,
        )
        payload = json.loads(result.content)
        queries = [question]
        queries.extend(str(item).strip() for item in payload.get("queries", []) if str(item).strip())
        return list(dict.fromkeys(queries))[:4]
    except Exception as exc:
        logger.warning("Query rewrite degraded to original query: %s", exc)
        return [question]
