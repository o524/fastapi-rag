import json
import logging
from typing import Any
from pathlib import Path

logger = logging.getLogger(__name__)


class DatasetBuilder:
    """
    SFT 数据集构造器。
    支持 Alpaca 格式和 ShareGPT 格式。

    避坑指南：
    1. ShareGPT 格式是业界主流，推荐使用 Unsloth 的 ShareGPT 格式；
    2. 每条数据必须包含 system prompt，确保模型理解角色设定；
    3. 数据质量 > 数据数量，1000 条高质量数据优于 10000 条噪声数据；
    4. 确保 answer 中不包含幻觉信息，否则微调后的模型会"学会"编造。
    """

    @staticmethod
    def build_from_qa_pairs(
        qa_pairs: list[dict[str, str]],
        system_prompt: str,
        output_path: str,
        format_type: str = "alpaca",
    ) -> None:
        """
        从 QA 对构建数据集。

        qa_pairs: [{"question": "...", "answer": "..."}, ...]
        system_prompt: 系统提示词
        output_path: 输出文件路径
        format_type: "alpaca" 或 "sharegpt"
        """
        if format_type == "alpaca":
            DatasetBuilder._build_alpaca(qa_pairs, system_prompt, output_path)
        elif format_type == "sharegpt":
            DatasetBuilder._build_sharegpt(qa_pairs, system_prompt, output_path)
        else:
            raise ValueError(f"不支持的格式: {format_type}")

    @staticmethod
    def _build_alpaca(
        qa_pairs: list[dict[str, str]],
        system_prompt: str,
        output_path: str,
    ) -> None:
        """
        Alpaca 格式：
        {
          "instruction": "用户问题",
          "input": "",           # 可选附加上下文
          "output": "模型回答",
          "system": "系统提示词"
        }
        """
        records = []
        for pair in qa_pairs:
            records.append({
                "instruction": pair["question"],
                "input": pair.get("context", ""),
                "output": pair["answer"],
                "system": system_prompt,
            })
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            for record in records:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
        logger.info(f"Alpaca 数据集已生成: {output_path} ({len(records)} 条)")

    @staticmethod
    def _build_sharegpt(
        qa_pairs: list[dict[str, str]],
        system_prompt: str,
        output_path: str,
    ) -> None:
        """
        ShareGPT 格式（Unsloth 推荐）：
        {
          "conversations": [
            {"from": "system", "value": "系统提示词"},
            {"from": "human", "value": "用户问题"},
            {"from": "gpt", "value": "模型回答"}
          ]
        }
        """
        records = []
        for pair in qa_pairs:
            conversations = [
                {"from": "system", "value": system_prompt},
                {"from": "human", "value": pair["question"]},
                {"from": "gpt", "value": pair["answer"]},
            ]
            records.append({"conversations": conversations})
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            for record in records:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
        logger.info(f"ShareGPT 数据集已生成: {output_path} ({len(records)} 条)")

    @staticmethod
    def split_train_eval(
        input_path: str,
        train_ratio: float = 0.9,
        train_output: str = "./data/train.jsonl",
        eval_output: str = "./data/eval.jsonl",
    ) -> None:
        """将数据集按比例拆分为训练集和验证集。"""
        with open(input_path, "r", encoding="utf-8") as f:
            records = [json.loads(line) for line in f if line.strip()]

        split_idx = int(len(records) * train_ratio)
        train_records = records[:split_idx]
        eval_records = records[split_idx:]

        for path, data in [(train_output, train_records), (eval_output, eval_records)]:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                for record in data:
                    f.write(json.dumps(record, ensure_ascii=False) + "\n")

        logger.info(f"数据集拆分完成: train={len(train_records)}条, eval={len(eval_records)}条")

    @staticmethod
    def generate_sample_data() -> list[dict[str, str]]:
        """
        生成示例训练数据。
        实际使用时，应从企业知识库中提取真实 QA 对。
        """
        return [
            {
                "question": "设备故障代码E001怎么处理？",
                "answer": (
                    "根据设备维修手册，故障代码E001表示电机过热。处理步骤：\n"
                    "1. 立即停机并断电\n"
                    "2. 检查冷却系统是否正常运转\n"
                    "3. 测量电机绕组温度\n"
                    "4. 若温度超过80°C，更换电机\n\n"
                    "⚠️ 安全警告：处理前必须挂警示牌并确认断电。"
                ),
                "context": "设备维修手册 P23: E001 电机过热故障处理流程",
            },
            {
                "question": "公司年假政策是什么？",
                "answer": (
                    "根据公司员工手册，年假天数按工龄计算：\n"
                    "1. 工龄1-5年：5天/年\n"
                    "2. 工龄5-10年：10天/年\n"
                    "3. 工龄10年以上：15天/年\n\n"
                    "年假需提前一周申请，经部门主管审批后生效。"
                ),
                "context": "员工手册 P12: 年假政策",
            },
            {
                "question": "生产车间安全规范有哪些？",
                "answer": (
                    "生产车间安全规范包括：\n"
                    "1. 进入车间必须佩戴安全帽和防护眼镜\n"
                    "2. 操作设备前必须经过培训并取得操作证\n"
                    "3. 禁止在车间内奔跑、嬉戏\n"
                    "4. 发现安全隐患立即报告班组长\n"
                    "5. 紧急情况按红色按钮停机并疏散\n\n"
                    "违反安全规范将按公司纪律处分条例处理。"
                ),
                "context": "安全操作规程 P5-P8: 车间安全规范",
            },
        ]