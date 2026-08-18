from openai import OpenAI
import config

client = OpenAI(
    api_key=config.OPENAI_API_KEY,
    base_url=config.OPENAI_BASE_URL,
)


def generate_answer(
    question: str,
    context: str,
    history: list[dict] | None = None,
    temperature: float | None = None,
) -> str:
    if temperature is None:
        temperature = config.TEMPERATURE

    messages = [{"role": "system", "content": config.SYSTEM_PROMPT}]

    if history:
        for h in history[-config.MAX_HISTORY_TURNS * 2 :]:
            messages.append({"role": h["role"], "content": h["content"]})

    user_content = f"""参考文档内容：
---
{context}
---

用户问题：{question}

请根据以上文档内容回答问题。"""
    messages.append({"role": "user", "content": user_content})

    response = client.chat.completions.create(
        model=config.OPENAI_MODEL,
        messages=messages,
        temperature=temperature,
        max_tokens=2000,
    )
    return response.choices[0].message.content or ""


def generate_with_stream(
    question: str,
    context: str,
    history: list[dict] | None = None,
    temperature: float | None = None,
):
    if temperature is None:
        temperature = config.TEMPERATURE

    messages = [{"role": "system", "content": config.SYSTEM_PROMPT}]

    if history:
        for h in history[-config.MAX_HISTORY_TURNS * 2 :]:
            messages.append({"role": h["role"], "content": h["content"]})

    user_content = f"""参考文档内容：
---
{context}
---

用户问题：{question}

请根据以上文档内容回答问题。"""
    messages.append({"role": "user", "content": user_content})

    stream = client.chat.completions.create(
        model=config.OPENAI_MODEL,
        messages=messages,
        temperature=temperature,
        max_tokens=2000,
        stream=True,
    )
    for chunk in stream:
        if chunk.choices[0].delta.content:
            yield chunk.choices[0].delta.content