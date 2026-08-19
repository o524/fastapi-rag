"""
Unsloth LoRA 微调训练脚本。

使用方式：
    python -m enterprise_ai_middleware.module4_finetune.train

避坑指南：
1. 首次运行 Unsloth 会自动下载模型（约 15GB），确保磁盘空间充足；
2. 在 Windows 上 Unsloth 支持有限，建议在 WSL2/Linux 环境下运行；
3. 7B 模型 LoRA 微调约需 8-12GB 显存（4bit 量化后）；
4. 训练完成后 LoRA 权重仅约 100MB，非常轻量；
5. 如果 OOM，降低 batch_size 或 max_seq_length。
"""

import logging
import yaml
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


def load_config(config_path: str = None) -> dict:
    """加载 YAML 配置文件。"""
    if config_path is None:
        config_path = Path(__file__).parent / "lora_config.yaml"
    with open(config_path, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f)
    return config


def train_lora(config_path: str | None = None) -> None:
    """
    使用 Unsloth 执行 LoRA 微调训练。

    训练流程：
    1. 加载 4bit 量化模型
    2. 注入 LoRA adapter
    3. 加载 ShareGPT 数据集
    4. 配置 SFTTrainer
    5. 训练 & 保存
    """
    try:
        from unsloth import FastLanguageModel, is_bfloat16_supported
        from unsloth.chat_templates import get_chat_template, train_on_responses_only
        from datasets import load_dataset
        from trl import SFTTrainer
        from transformers import TrainingArguments
    except ImportError:
        logger.error(
            "Unsloth 未安装。请执行: pip install unsloth\n"
            "注意：Windows 下建议在 WSL2 中运行。"
        )
        return

    config = load_config(config_path)
    model_cfg = config["model"]
    lora_cfg = config["lora"]
    train_cfg = config["training"]
    data_cfg = config["dataset"]

    # ------------------------------------------------------------------
    # Step 1: 加载 4bit 量化模型
    # 避坑：max_seq_length 不宜过大，否则 OOM；2048 对大多数场景足够
    # ------------------------------------------------------------------
    logger.info(f"加载模型: {model_cfg['base_model']}")
    model, tokenizer = FastLanguageModel.from_pretrained(
        model_name=model_cfg["base_model"],
        max_seq_length=model_cfg["max_seq_length"],
        dtype=None,
        load_in_4bit=model_cfg["load_in_4bit"],
        trust_remote_code=model_cfg["trust_remote_code"],
    )

    # ------------------------------------------------------------------
    # Step 2: 注入 LoRA adapter
    # 避坑：target_modules 必须与模型架构匹配，Qwen 和 LLaMA 不同
    # ------------------------------------------------------------------
    model = FastLanguageModel.get_peft_model(
        model,
        r=lora_cfg["r"],
        lora_alpha=lora_cfg["lora_alpha"],
        lora_dropout=lora_cfg["lora_dropout"],
        target_modules=lora_cfg["target_modules"],
        bias=lora_cfg["bias"],
        use_gradient_checkpointing=lora_cfg["use_gradient_checkpointing"],
        random_state=config["training"]["seed"],
    )

    tokenizer = get_chat_template(
        tokenizer,
        chat_template="qwen",  # 根据模型选择: qwen / llama3 / chatml
    )

    # ------------------------------------------------------------------
    # Step 3: 加载数据集
    # 避坑：ShareGPT 格式的 conversations 字段必须包含 system/human/gpt 三种角色
    # ------------------------------------------------------------------
    logger.info(f"加载数据集: {data_cfg['train_file']}")

    def formatting_prompts_func(examples):
        """将 ShareGPT 格式转换为训练所需的文本格式。"""
        convos = examples["conversations"]
        texts = [tokenizer.apply_chat_template(
            convo, tokenize=False, add_generation_prompt=False
        ) for convo in convos]
        return {"text": texts}

    dataset = load_dataset(
        "json",
        data_files={
            "train": data_cfg["train_file"],
            "eval": data_cfg["eval_file"],
        },
        split={"train": "train", "eval": "eval"},
    )
    dataset = dataset.map(formatting_prompts_func, batched=True)

    # ------------------------------------------------------------------
    # Step 4: 配置 SFTTrainer
    # 避坑：gradient_accumulation_steps 用于模拟更大的 batch_size
    # ------------------------------------------------------------------
    trainer = SFTTrainer(
        model=model,
        tokenizer=tokenizer,
        train_dataset=dataset["train"],
        eval_dataset=dataset["eval"],
        dataset_text_field="text",
        max_seq_length=model_cfg["max_seq_length"],
        args=TrainingArguments(
            output_dir=train_cfg["output_dir"],
            num_train_epochs=train_cfg["num_train_epochs"],
            per_device_train_batch_size=train_cfg["per_device_train_batch_size"],
            gradient_accumulation_steps=train_cfg["gradient_accumulation_steps"],
            learning_rate=train_cfg["learning_rate"],
            lr_scheduler_type=train_cfg["lr_scheduler_type"],
            warmup_ratio=train_cfg["warmup_ratio"],
            weight_decay=train_cfg["weight_decay"],
            optim=train_cfg["optim"],
            fp16=train_cfg["fp16"],
            bf16=train_cfg["bf16"],
            logging_steps=train_cfg["logging_steps"],
            save_steps=train_cfg["save_steps"],
            save_total_limit=train_cfg["save_total_limit"],
            seed=train_cfg["seed"],
            report_to="none",
        ),
    )

    # 只训练 assistant 的回复部分，不训练 user 和 system 的 token
    trainer = train_on_responses_only(
        trainer,
        instruction_part="<|im_start|>user",
        response_part="<|im_start|>assistant",
    )

    # ------------------------------------------------------------------
    # Step 5: 训练 & 保存
    # ------------------------------------------------------------------
    logger.info("开始训练...")
    trainer.train()

    # 保存 LoRA adapter（仅约 100MB）
    model.save_pretrained(train_cfg["output_dir"] + "/lora_adapter")
    tokenizer.save_pretrained(train_cfg["output_dir"] + "/lora_adapter")
    logger.info(f"LoRA adapter 已保存至: {train_cfg['output_dir']}/lora_adapter")

    # 可选：合并为完整模型并导出为 GGUF 格式（用于 Ollama 部署）
    # model.save_pretrained_merged(train_cfg["output_dir"] + "/merged", tokenizer, save_method="merged_16bit")
    # model.save_pretrained_gguf(train_cfg["output_dir"] + "/gguf", tokenizer, quantization_method="q4_k_m")


if __name__ == "__main__":
    train_lora()