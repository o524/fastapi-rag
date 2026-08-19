import logging
from typing import Any
from enterprise_ai_middleware import global_config

logger = logging.getLogger(__name__)


class Reranker:
    """
    重排序器。
    使用 bge-reranker-v2-m3 对初检结果进行精排。
    避坑：bge-reranker 需要 GPU 才能高效运行，CPU 推理极慢；
          若无法加载模型，降级为按原始分数排序。
    """

    def __init__(self):
        self.model = None
        self.top_k = global_config.rag.top_k_rerank
        self._init_model()

    def _init_model(self):
        try:
            from FlagEmbedding import FlagReranker
            self.model = FlagReranker(
                global_config.rag.reranker_model,
                use_fp16=True,
            )
            logger.info(f"Reranker 模型加载成功: {global_config.rag.reranker_model}")
        except ImportError:
            logger.warning(
                "FlagEmbedding 未安装，Rerank 降级为原始排序。"
                "安装: pip install FlagEmbedding"
            )
        except Exception as e:
            logger.warning(f"Reranker 模型加载失败: {e}，降级为原始排序")

    def rerank(self, query: str, candidates: list[dict]) -> list[dict]:
        """
        对候选文档进行重排序。
        返回 top_k 个最相关的结果。
        """
        if not candidates:
            return []
        if self.model is None:
            return sorted(candidates, key=lambda x: x.get("score", 0), reverse=True)[: self.top_k]

        try:
            pairs = [[query, c["content"]] for c in candidates]
            scores = self.model.compute_score(pairs, normalize=True)
            if isinstance(scores, float):
                scores = [scores]
            for i, score in enumerate(scores):
                candidates[i]["rerank_score"] = float(score)
            return sorted(candidates, key=lambda x: x.get("rerank_score", 0), reverse=True)[: self.top_k]
        except Exception as e:
            logger.warning(f"Rerank 失败，降级为原始排序: {e}")
            return sorted(candidates, key=lambda x: x.get("score", 0), reverse=True)[: self.top_k]