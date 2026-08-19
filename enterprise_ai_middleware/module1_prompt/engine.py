import json
import logging
from typing import Any
from openai import OpenAI
from enterprise_ai_middleware import global_config
from enterprise_ai_middleware.module1_prompt.templates import SYSTEM_PROMPT, USER_PROMPT_TEMPLATE

logger = logging.getLogger(__name__)


class PromptEngine:
    """
    企业级 Prompt 引擎。
    负责：System Prompt 注入 → Few-shot 引导 → CoT 推理 → JSON 强制输出。
    避坑：温度设为 0.1 以减少幻觉；使用 response_format 强制 JSON 输出。
    """

    def __init__(self):
        self.client = OpenAI(
            api_key=global_config.openai_api_key,
            base_url=global_config.openai_base_url,
        )
        self.model = global_config.prompt.default_model
        self.temperature = global_config.prompt.temperature
        self.max_tokens = global_config.prompt.max_tokens

    def build_prompt(self, question: str, context: str) -> list[dict[str, str]]:
        """
        构建完整的 Prompt 消息列表。
        Few-shot 示例已内嵌在 System Prompt 中，CoT 推理引导已包含。
        """
        return [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": USER_PROMPT_TEMPLATE.format(
                    context=context,
                    question=question,
                ),
            },
        ]

    def generate(self, question: str, context: str) -> dict[str, Any]:
        """
        发送 Prompt 并解析 JSON 响应。
        包含重试机制：若 JSON 解析失败，最多重试 3 次。
        """
        messages = self.build_prompt(question, context)
        for attempt in range(3):
            try:
                response = self.client.chat.completions.create(
                    model=self.model,
                    messages=messages,
                    temperature=self.temperature,
                    max_tokens=self.max_tokens,
                    response_format={"type": "json_object"},
                )
                content = response.choices[0].message.content or "{}"
                parsed = json.loads(content)
                self._validate_output(parsed)
                return parsed
            except (json.JSONDecodeError, ValueError) as e:
                logger.warning(f"Attempt {attempt + 1}: JSON 解析失败，重试中... ({e})")
                if attempt == 2:
                    return {
                        "answer": content,
                        "confidence": 0.0,
                        "sources": [],
                        "reasoning": f"JSON 解析失败: {str(e)}",
                    }

    def _validate_output(self, output: dict) -> None:
        """
        验证输出字段完整性。
        避坑：LLM 可能遗漏字段，此处做防御性校验。
        """
        required_fields = ["answer", "confidence", "sources", "reasoning"]
        for field in required_fields:
            if field not in output:
                output[field] = "" if field in ("answer", "reasoning") else ([] if field == "sources" else 0.0)
        if not isinstance(output.get("confidence"), (int, float)):
            output["confidence"] = 0.0
        if not isinstance(output.get("sources"), list):
            output["sources"] = []


def build_prompt(question: str, context: str) -> list[dict[str, str]]:
    """便捷函数：直接构建 Prompt 消息列表。"""
    engine = PromptEngine()
    return engine.build_prompt(question, context)