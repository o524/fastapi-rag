import json
import logging
from typing import Any
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


@dataclass
class EvalSample:
    """单条评测样本。"""
    question: str
    answer: str
    contexts: list[str]
    ground_truth: str = ""


@dataclass
class EvalResult:
    """单条评测结果。"""
    question: str
    context_relevancy: float = 0.0
    faithfulness: float = 0.0
    answer_relevancy: float = 0.0
    context_recall: float = 0.0
    details: dict = field(default_factory=dict)


class RAGEvaluator:
    """
    RAGAS 评测引擎。
    评测指标：Context Relevance（上下文相关性）、Faithfulness（忠实度）、
              Answer Relevancy（答案相关性）、Context Recall（上下文召回率）。

    避坑指南：
    1. RAGAS 内部使用 LLM 做评判，需要配置 eval_llm；
    2. 评测结果受 LLM 质量影响，建议用 gpt-4o 做评判；
    3. faithfulness 需要将 answer 拆分为 statements 逐一验证，耗时较长；
    4. 评测数据量建议 50-200 条，太少不具统计意义，太多成本过高。
    """

    def __init__(self):
        self.metrics = None
        self._init_ragas()

    def _init_ragas(self):
        try:
            from ragas.metrics import (
                context_relevancy,
                faithfulness,
                answer_relevancy,
                context_recall,
            )
            self.metrics = [
                context_relevancy,
                faithfulness,
                answer_relevancy,
                context_recall,
            ]
            logger.info("RAGAS 评测指标初始化成功")
        except ImportError:
            logger.warning(
                "RAGAS 未安装，评测功能不可用。"
                "安装: pip install ragas"
            )

    def evaluate(
        self,
        samples: list[EvalSample],
    ) -> list[EvalResult]:
        """
        对一组样本进行评测。
        返回每个样本的详细评测结果。
        """
        if self.metrics is None:
            logger.warning("RAGAS 未初始化，返回空结果")
            return [EvalResult(question=s.question) for s in samples]

        from ragas import evaluate
        from ragas.llms import LangchainLLMWrapper
        from langchain_openai import ChatOpenAI
        from enterprise_ai_middleware import global_config
        from datasets import Dataset

        eval_llm = LangchainLLMWrapper(ChatOpenAI(
            model=global_config.eval.eval_llm,
            api_key=global_config.openai_api_key,
            base_url=global_config.openai_base_url,
            temperature=0.0,
        ))

        dataset_dict = {
            "question": [s.question for s in samples],
            "answer": [s.answer for s in samples],
            "contexts": [s.contexts for s in samples],
        }
        if any(s.ground_truth for s in samples):
            dataset_dict["ground_truth"] = [s.ground_truth for s in samples]

        dataset = Dataset.from_dict(dataset_dict)

        try:
            score = evaluate(
                dataset,
                metrics=self.metrics,
                llm=eval_llm,
            )
            results = []
            for i, s in enumerate(samples):
                result = EvalResult(question=s.question)
                score_row = score[i] if i < len(score) else {}
                result.context_relevancy = float(score_row.get("context_relevancy", 0))
                result.faithfulness = float(score_row.get("faithfulness", 0))
                result.answer_relevancy = float(score_row.get("answer_relevancy", 0))
                result.context_recall = float(score_row.get("context_recall", 0))
                result.details = {k: float(v) for k, v in score_row.items() if isinstance(v, (int, float))}
                results.append(result)
            return results
        except Exception as e:
            logger.error(f"RAGAS 评测失败: {e}")
            return [EvalResult(question=s.question) for s in samples]

    def evaluate_single(
        self,
        question: str,
        answer: str,
        contexts: list[str],
        ground_truth: str = "",
    ) -> EvalResult:
        """评测单条问答。"""
        sample = EvalSample(
            question=question,
            answer=answer,
            contexts=contexts,
            ground_truth=ground_truth,
        )
        results = self.evaluate([sample])
        return results[0] if results else EvalResult(question=question)