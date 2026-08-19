import logging
from openai import OpenAI
from enterprise_ai_middleware import global_config

logger = logging.getLogger(__name__)


class QueryRewriter:
    """
    查询改写引擎。
    使用 LLM 将模糊/口语化问题改写为精准检索查询，并生成多个搜索变体。
    避坑：改写后的查询应保持原意，不应引入幻觉信息。
    """

    REWRITE_PROMPT = """你是一个查询改写助手。将用户的问题改写为更适合检索的查询语句。

规则：
1. 补充缺失的上下文和术语全称
2. 将口语化表达转为正式书面语
3. 生成 3 个不同角度的搜索变体
4. 输出严格的 JSON 格式

输入问题：{question}

输出格式：
{{
  "rewritten": "改写后的主查询",
  "variants": ["变体1", "变体2", "变体3"]
}}"""

    def __init__(self):
        self.client = OpenAI(
            api_key=global_config.openai_api_key,
            base_url=global_config.openai_base_url,
        )

    def rewrite(self, question: str) -> dict:
        """
        改写用户问题，返回主查询 + 多个搜索变体。
        用于提高检索召回率。
        """
        try:
            response = self.client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "user", "content": self.REWRITE_PROMPT.format(question=question)}
                ],
                temperature=0.1,
                max_tokens=300,
                response_format={"type": "json_object"},
            )
            import json
            content = response.choices[0].message.content or "{}"
            result = json.loads(content)
            return {
                "rewritten": result.get("rewritten", question),
                "variants": result.get("variants", [question]),
            }
        except Exception as e:
            logger.warning(f"查询改写失败，使用原始问题: {e}")
            return {"rewritten": question, "variants": [question]}