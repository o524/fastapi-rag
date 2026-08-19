"""
自动化 RAGAS 评测脚本。

功能：
1. 从数据库中自动采样评测数据
2. 执行 RAGAS 评测（Context Relevance / Faithfulness / Answer Relevancy / Context Recall）
3. 生成评测报告（JSON + Markdown）
4. 支持定时运行（cron / Airflow）

使用方式：
    python -m enterprise_ai_middleware.module3_evaluation.auto_eval --sample-size 50

避坑指南：
1. 评测 LLM 的质量直接影响评测结果，建议使用 gpt-4o 做评判；
2. 采样数据应覆盖所有岗位角色，确保评测结果有代表性；
3. 评测结果应存储到数据库，便于追踪质量趋势；
4. 每次评测前应清理旧缓存，确保使用最新模型。
"""

import json
import logging
import argparse
from pathlib import Path
from datetime import datetime
from typing import Any

from enterprise_ai_middleware import global_config
from enterprise_ai_middleware.module3_evaluation.evaluator import (
    RAGEvaluator,
    EvalSample,
    EvalResult,
)
from enterprise_ai_middleware.module3_evaluation.report import EvaluationReport

logger = logging.getLogger(__name__)


class AutoEvalRunner:
    """
    自动化评测运行器。

    流程：
    1. 采样评测数据
    2. 逐条执行 RAG 查询获取 answer + contexts
    3. 使用 RAGAS 评测
    4. 生成报告
    """

    def __init__(self, sample_size: int = 50):
        self.sample_size = sample_size
        self.evaluator = RAGEvaluator()

    def run(self, output_dir: str = "./eval_results") -> dict[str, Any]:
        """
        执行完整的自动化评测。

        Args:
            output_dir: 评测结果输出目录

        Returns:
            评测报告 dict
        """
        logger.info(f"开始自动化评测，采样数量: {self.sample_size}")

        # Step 1: 采样评测数据
        samples = self._sample_eval_data()
        if not samples:
            logger.warning("无可用评测数据，生成示例数据")
            samples = self._generate_sample_data()

        logger.info(f"采样完成，共 {len(samples)} 条数据")

        # Step 2: 执行 RAGAS 评测
        results = self.evaluator.evaluate(samples)
        logger.info(f"评测完成，共 {len(results)} 条结果")

        # Step 3: 生成报告
        report = EvaluationReport(results=results)
        report_data = report.generate()

        # Step 4: 保存结果
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

        # 保存 JSON 报告
        json_path = output_path / f"eval_report_{timestamp}.json"
        with open(json_path, "w", encoding="utf-8") as f:
            f.write(report.to_json())
        logger.info(f"JSON 报告已保存: {json_path}")

        # 保存 Markdown 报告
        md_path = output_path / f"eval_report_{timestamp}.md"
        with open(md_path, "w", encoding="utf-8") as f:
            f.write(report.to_markdown())
        logger.info(f"Markdown 报告已保存: {md_path}")

        # 保存最新报告的软链接
        latest_json = output_path / "latest_report.json"
        latest_md = output_path / "latest_report.md"
        with open(latest_json, "w", encoding="utf-8") as f:
            f.write(report.to_json())
        with open(latest_md, "w", encoding="utf-8") as f:
            f.write(report.to_markdown())

        return report_data

    def _sample_eval_data(self) -> list[EvalSample]:
        """
        从数据库采样评测数据。

        优先从 chat_history 表中采样高质量的问答对。
        生产环境应从数据库读取，此处提供示例逻辑。
        """
        samples: list[EvalSample] = []

        try:
            # 尝试从数据库加载
            from storage.redis_cache import redis_client
            cache_key = "eval:samples:latest"
            cached = redis_client.get(cache_key) if redis_client else None
            if cached:
                data = json.loads(cached)
                for item in data:
                    samples.append(EvalSample(
                        question=item["question"],
                        answer=item["answer"],
                        contexts=item.get("contexts", []),
                        ground_truth=item.get("ground_truth", ""),
                    ))
                logger.info(f"从缓存加载了 {len(samples)} 条评测数据")
                return samples[:self.sample_size]
        except Exception as e:
            logger.warning(f"从缓存加载评测数据失败: {e}")

        return samples

    def _generate_sample_data(self) -> list[EvalSample]:
        """
        生成示例评测数据。

        覆盖多个岗位角色，确保评测覆盖全面。
        """
        samples = [
            # ESP32 嵌入式开发
            EvalSample(
                question="ESP32 的 GPIO34 可以配置为输出模式吗？",
                answer="根据 ESP32 技术参考手册，GPIO34-39 仅支持输入模式，不能配置为输出。"
                       "如果尝试将 GPIO34 配置为输出，会导致 GPIO 矩阵异常，可能损坏芯片。"
                       "建议使用 GPIO32 或 GPIO33 替代。",
                contexts=[
                    "ESP32 技术参考手册 P45: GPIO34-39 为仅输入引脚（Input Only），"
                    "不具备输出驱动能力。这些引脚内部无上拉/下拉电阻。",
                    "ESP32 数据手册 P12: GPIO 引脚功能表。GPIO0-31 支持输入/输出/ADC/DAC 等多种功能。",
                ],
                ground_truth="GPIO34-39 仅支持输入模式，不能配置为输出。",
            ),
            EvalSample(
                question="FreeRTOS 中 xTaskCreate 的栈大小参数单位是什么？",
                answer="xTaskCreate 的 usStackDepth 参数单位是「字」（word），不是字节。"
                       "在 ESP32 上，1 字 = 4 字节。因此 usStackDepth=2048 表示分配 8KB 栈空间。"
                       "建议 ESP32 上每个任务至少分配 2048 字（8KB）。",
                contexts=[
                    "FreeRTOS API 参考: xTaskCreate(TaskFunction_t, const char*, uint32_t usStackDepth, ...)"
                    "usStackDepth 的单位是字（word），而非字节。",
                ],
                ground_truth="usStackDepth 单位是字（word），ESP32 上 1 字 = 4 字节。",
            ),
            # Linux 驱动开发
            EvalSample(
                question="Linux 内核驱动中 request_irq 的中断处理函数能调用 mutex_lock 吗？",
                answer="不能。中断上下文（包括 request_irq 注册的中断处理函数）中禁止睡眠。"
                       "mutex_lock 可能导致睡眠，因此不能在中断处理函数中使用。"
                       "应使用 spin_lock 或 spin_lock_irqsave 替代。"
                       "如果需要睡眠操作，应使用 threaded IRQ（request_threaded_irq）。",
                contexts=[
                    "Linux 内核文档: 中断处理函数运行在中断上下文中，不能调用可能导致睡眠的函数，"
                    "包括 mutex_lock、kmalloc(GFP_KERNEL)、copy_from_user 等。",
                ],
                ground_truth="中断上下文中禁止使用 mutex_lock，应使用 spin_lock 或 request_threaded_irq。",
            ),
            EvalSample(
                question="RK3588 的 DMA 缓冲区应该对齐到多少字节？",
                answer="RK3588 基于 ARM Cortex-A76/A55，其 cache line 为 64 字节。"
                       "因此 DMA 缓冲区应至少对齐到 64 字节（L1_CACHE_BYTES）。"
                       "使用 dma_alloc_coherent 分配的内存已自动对齐，无需手动处理。"
                       "如果使用 kmalloc 分配，应使用 ARCH_DMA_MINALIGN 宏确保对齐。",
                contexts=[
                    "RK3588 TRM: Cortex-A76 的 L1 cache line 为 64 字节。"
                    "DMA 操作必须确保缓冲区与 cache line 对齐，否则可能导致数据损坏。",
                ],
                ground_truth="RK3588 的 cache line 为 64 字节，DMA 缓冲区应对齐到 64 字节。",
            ),
            # Agent 开发
            EvalSample(
                question="Agent 工具调用中如何防止死循环？",
                answer="防止 Agent 死循环的方法：\n"
                       "1. 设置 max_iterations 上限（如 10 次）\n"
                       "2. 每次工具调用后检查 token 用量\n"
                       "3. 对相同工具+相同参数的重复调用进行检测和限制\n"
                       "4. 使用 LangGraph 的 interrupt 机制在必要时中断执行\n"
                       "5. 设置全局超时时间",
                contexts=[
                    "LangGraph 文档: 使用 interrupt() 函数可以在任何节点中断 Agent 执行，"
                    "等待人工干预。结合 MemorySaver 可以实现状态持久化和恢复。",
                ],
                ground_truth="设置 max_iterations、token 用量检查、重复调用检测、LangGraph interrupt、全局超时。",
            ),
            EvalSample(
                question="什么是 Human-in-the-loop？",
                answer="Human-in-the-loop（HITL）是指在 AI Agent 自动执行任务的过程中，"
                       "在关键节点插入人工审批和决策环节。\n"
                       "典型场景：\n"
                       "1. 写操作（发送邮件、修改数据库）需人工确认\n"
                       "2. 高风险操作（删除文件、执行 Shell 命令）需审批\n"
                       "3. AI 不确定时请求人工指导\n"
                       "实现方式：LangGraph 的 interrupt 机制 + 审批管理器。",
                contexts=[
                    "LangGraph 文档: Human-in-the-loop 通过 interrupt() 函数实现，"
                    "在需要人工决策的节点暂停执行，等待外部输入后继续。",
                ],
                ground_truth="HITL 是在 AI Agent 关键节点插入人工审批/决策的机制。",
            ),
        ]

        return samples[:self.sample_size]

    def evaluate_single(self, question: str, answer: str, contexts: list[str]) -> EvalResult:
        """评测单条问答。"""
        return self.evaluator.evaluate_single(question, answer, contexts)


def main():
    """命令行入口。"""
    parser = argparse.ArgumentParser(description="RAGAS 自动化评测")
    parser.add_argument(
        "--sample-size",
        type=int,
        default=50,
        help="评测采样数量（默认 50）",
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        default="./eval_results",
        help="评测结果输出目录",
    )
    parser.add_argument(
        "--single",
        type=str,
        nargs=3,
        metavar=("QUESTION", "ANSWER", "CONTEXTS_JSON"),
        help="评测单条问答: --single '问题' '答案' '[\"上下文1\",\"上下文2\"]'",
    )

    args = parser.parse_args()

    if args.single:
        question, answer, contexts_json = args.single
        contexts = json.loads(contexts_json)
        evaluator = RAGEvaluator()
        result = evaluator.evaluate_single(question, answer, contexts)
        print(f"Question: {result.question}")
        print(f"Context Relevancy: {result.context_relevancy:.4f}")
        print(f"Faithfulness: {result.faithfulness:.4f}")
        print(f"Answer Relevancy: {result.answer_relevancy:.4f}")
        print(f"Context Recall: {result.context_recall:.4f}")
    else:
        runner = AutoEvalRunner(sample_size=args.sample_size)
        report = runner.run(output_dir=args.output_dir)
        print(f"\n评测完成！")
        print(f"总样本数: {report['total_samples']}")
        print(f"综合平均分: {report['overall_avg']}")
        print(f"解读: {report.get('interpretation', '')}")


if __name__ == "__main__":
    main()