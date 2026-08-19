import json
from typing import Any
from dataclasses import dataclass, field
from enterprise_ai_middleware.module3_evaluation.evaluator import EvalResult


@dataclass
class EvaluationReport:
    """
    评测报告生成器。
    输出：平均分、最低分、最高分、分布统计、详细结果。
    """

    results: list[EvalResult] = field(default_factory=list)
    total_samples: int = 0

    def generate(self) -> dict[str, Any]:
        if not self.results:
            return {"message": "无评测结果"}

        metrics = {
            "context_relevancy": [],
            "faithfulness": [],
            "answer_relevancy": [],
            "context_recall": [],
        }

        for r in self.results:
            metrics["context_relevancy"].append(r.context_relevancy)
            metrics["faithfulness"].append(r.faithfulness)
            metrics["answer_relevancy"].append(r.answer_relevancy)
            metrics["context_recall"].append(r.context_recall)

        summary = {}
        for name, scores in metrics.items():
            valid = [s for s in scores if s > 0]
            summary[name] = {
                "avg": round(sum(valid) / len(valid), 4) if valid else 0,
                "min": round(min(valid), 4) if valid else 0,
                "max": round(max(valid), 4) if valid else 0,
                "valid_count": len(valid),
            }

        overall_avg = sum(s["avg"] for s in summary.values()) / len(summary)

        details = []
        for i, r in enumerate(self.results):
            details.append({
                "index": i + 1,
                "question": r.question[:100],
                "context_relevancy": r.context_relevancy,
                "faithfulness": r.faithfulness,
                "answer_relevancy": r.answer_relevancy,
                "context_recall": r.context_recall,
            })

        return {
            "total_samples": len(self.results),
            "overall_avg": round(overall_avg, 4),
            "summary": summary,
            "details": details,
            "interpretation": self._interpret(summary, overall_avg),
        }

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.generate(), ensure_ascii=False, indent=indent)

    def to_markdown(self) -> str:
        report = self.generate()
        if "message" in report:
            return "# RAG 评测报告\n\n无评测结果。"

        lines = [
            "# RAG 评测报告",
            "",
            f"**总样本数**: {report['total_samples']}",
            f"**综合平均分**: {report['overall_avg']}",
            "",
            "## 指标汇总",
            "",
            "| 指标 | 平均分 | 最低分 | 最高分 | 有效样本 |",
            "|------|--------|--------|--------|----------|",
        ]

        for name, scores in report["summary"].items():
            lines.append(
                f"| {name} | {scores['avg']:.4f} | {scores['min']:.4f} | "
                f"{scores['max']:.4f} | {scores['valid_count']} |"
            )

        lines.extend(["", "## 逐条详情", ""])
        for d in report["details"]:
            lines.append(f"- **#{d['index']}** {d['question']}")
            lines.append(f"  - Context Relevancy: {d['context_relevancy']:.4f}")
            lines.append(f"  - Faithfulness: {d['faithfulness']:.4f}")
            lines.append(f"  - Answer Relevancy: {d['answer_relevancy']:.4f}")
            lines.append(f"  - Context Recall: {d['context_recall']:.4f}")

        lines.extend(["", "## 解读", "", report["interpretation"]])
        return "\n".join(lines)

    @staticmethod
    def _interpret(summary: dict, overall: float) -> str:
        if overall >= 0.8:
            level = "优秀"
            advice = "RAG 系统表现良好，可以投入生产使用。"
        elif overall >= 0.6:
            level = "良好"
            advice = "建议优化检索策略或调整 Chunk 大小以提升相关性和忠实度。"
        elif overall >= 0.4:
            level = "一般"
            advice = "Context Relevance 低时检查文档分块策略；Faithfulness 低时检查 LLM 是否引入了幻觉。"
        else:
            level = "较差"
            advice = "建议从以下方面排查：1) 文档解析质量 2) Embedding 模型选择 3) Prompt 模板设计。"

        return f"综合评级：{level}。{advice}"