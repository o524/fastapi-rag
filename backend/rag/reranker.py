"""
Cross-Encoder Reranker — 对候选文档精排

避坑指南：
1. Rerank 模型通常较大（~400MB），首次加载需时间
2. 输入格式: (query, document) 对，输出: 相关性分数
3. 生产环境建议用 API 服务（如 Cohere Rerank）而非本地模型
"""
import logging
from typing import List

logger = logging.getLogger(__name__)

class Reranker:
    def __init__(self, model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"):
        self.model_name = model_name
        self._model = None

    def _load_model(self):
        if self._model is None:
            try:
                from sentence_transformers import CrossEncoder
                self._model = CrossEncoder(self.model_name)
                logger.info(f"Reranker 模型已加载: {self.model_name}")
            except Exception as exc:
                logger.warning("Reranker unavailable; using RRF order: %s", exc)
                logger.warning("sentence-transformers 未安装，Rerank 功能不可用")
                self._model = False

    def rerank(self, query: str, candidates: List[dict], top_k: int = 5) -> List[dict]:
        self._load_model()
        if not self._model:
            return candidates[:top_k]

        pairs = [(query, c["content"]) for c in candidates]
        scores = self._model.predict(pairs)

        for i, c in enumerate(candidates):
            c["rerank_score"] = float(scores[i])

        return sorted(candidates, key=lambda x: x["rerank_score"], reverse=True)[:top_k]
