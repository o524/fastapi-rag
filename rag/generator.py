from openai import OpenAI
from contextvars import ContextVar
import config
from backend.core.llm_gateway import LLMGateway, Usage

client = OpenAI(api_key=config.OPENAI_API_KEY, base_url=config.OPENAI_BASE_URL)
gateway = LLMGateway()
_last_usage: ContextVar[Usage] = ContextVar("last_llm_usage", default=Usage())


def get_last_usage() -> Usage:
    return _last_usage.get()


def reload_default_client() -> None:
    global client
    client = OpenAI(api_key=config.OPENAI_API_KEY, base_url=config.OPENAI_BASE_URL)


def _get_client(model_id: str | None = None):
    try:
        from backend.core.model_router import get_router
        router = get_router()
        router.reload()
        c = router.get_client(model_id)
        if c:
            return c
        if model_id:
            raise RuntimeError("所选模型尚未配置 API Key 或 Base URL，请在管理端完成配置")
    except RuntimeError:
        raise
    except Exception as exc:
        raise RuntimeError(f"模型配置加载失败: {exc}") from exc
    return client


def _get_model_name(model_id: str | None = None) -> str:
    try:
        from backend.core.model_router import get_router
        router = get_router()
        router.reload()
        cfg = router.get_config(model_id)
        if cfg:
            return cfg.model
    except Exception:
        pass
    return config.OPENAI_MODEL


def _get_provider_id(model_id: str | None = None) -> str:
    try:
        from backend.core.model_router import get_router
        cfg = get_router().get_config(model_id)
        return cfg.id if cfg else "default"
    except Exception:
        return "default"


def generate_answer(
    question: str,
    context: str,
    history: list[dict] | None = None,
    temperature: float | None = None,
    system_prompt: str | None = None,
    model_id: str | None = None,
    actor_id: str = "",
) -> str:
    """
    生成回答 — 支持自定义 system_prompt（用于岗位角色话术注入）
    """
    if temperature is None:
        temperature = config.TEMPERATURE

    final_prompt = system_prompt if system_prompt else config.SYSTEM_PROMPT
    messages = [{"role": "system", "content": final_prompt}]

    if history:
        for h in history[-config.MAX_HISTORY_TURNS * 2 :]:
            messages.append({"role": h["role"], "content": h["content"]})

    user_content = _build_user_content(question, context)
    messages.append({"role": "user", "content": user_content})

    c = _get_client(model_id)
    if c is None:
        raise RuntimeError("所选模型尚未配置 API Key 或 Base URL，请在管理端完成配置")
    model = _get_model_name(model_id)
    result = gateway.complete(
        client=c,
        provider_id=_get_provider_id(model_id),
        actor_id=actor_id,
        model=model,
        messages=messages,
        temperature=temperature,
        max_tokens=2000,
    )
    _last_usage.set(result.usage)
    return result.content


def generate_with_stream(
    question: str,
    context: str,
    history: list[dict] | None = None,
    temperature: float | None = None,
    system_prompt: str | None = None,
    model_id: str | None = None,
    actor_id: str = "",
):
    if temperature is None:
        temperature = config.TEMPERATURE

    final_prompt = system_prompt if system_prompt else config.SYSTEM_PROMPT
    messages = [{"role": "system", "content": final_prompt}]

    if history:
        for h in history[-config.MAX_HISTORY_TURNS * 2 :]:
            messages.append({"role": h["role"], "content": h["content"]})

    user_content = _build_user_content(question, context)
    messages.append({"role": "user", "content": user_content})

    c = _get_client(model_id)
    if c is None:
        raise RuntimeError("所选模型尚未配置 API Key 或 Base URL，请在管理端完成配置")
    model = _get_model_name(model_id)
    for text, usage in gateway.stream(
        client=c,
        provider_id=_get_provider_id(model_id),
        actor_id=actor_id,
        model=model,
        messages=messages,
        temperature=temperature,
        max_tokens=2000,
    ):
        if usage:
            _last_usage.set(usage)
        if text:
            yield text


def _build_user_content(question: str, context: str) -> str:
    if context.strip():
        return f"""企业知识库参考资料：
---
{context}
---
用户问题：{question}

请判断资料相关程度并按系统提示的分级策略回答。使用通用知识补充时必须明确标注。"""
    return f"""当前企业知识库没有检索到与问题直接相关的资料。

用户问题：{question}

若属于通用技术或普通对话，请正常回答并标注“基于通用知识”；若依赖企业私有参数，请具体说明缺少的信息。不要机械回复“文档中没有相关信息”。"""
