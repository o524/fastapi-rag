"""Resilient gateway around OpenAI-compatible chat providers."""
from __future__ import annotations

import logging
import random
import time
from dataclasses import dataclass
from typing import Iterator

from openai import APIConnectionError, APITimeoutError, RateLimitError

from storage.redis_cache import get_redis

logger = logging.getLogger(__name__)
TRANSIENT_ERRORS = (APIConnectionError, APITimeoutError, RateLimitError)


class LLMUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


@dataclass(frozen=True)
class Completion:
    content: str
    usage: Usage
    model: str
    latency_ms: int


class LLMGateway:
    def __init__(self, timeout_seconds: float = 45.0, max_retries: int = 3) -> None:
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries

    def _guard(self, provider_id: str, actor_id: str) -> None:
        redis = get_redis()
        if not redis:
            return
        if redis.get(f"llm:circuit:{provider_id}"):
            raise LLMUnavailable("模型服务暂时熔断，请稍后重试")
        bucket = int(time.time() // 60)
        key = f"llm:rate:{actor_id or 'anonymous'}:{bucket}"
        count = redis.incr(key)
        if count == 1:
            redis.expire(key, 70)
        if count > 60:
            raise LLMUnavailable("模型请求过于频繁，请稍后重试")

    def _failure(self, provider_id: str) -> None:
        redis = get_redis()
        if not redis:
            return
        key = f"llm:failures:{provider_id}"
        failures = redis.incr(key)
        redis.expire(key, 60)
        if failures >= 5:
            redis.setex(f"llm:circuit:{provider_id}", 30, "open")

    def complete(self, *, client, provider_id: str, actor_id: str, model: str,
                 messages: list[dict], temperature: float, max_tokens: int) -> Completion:
        self._guard(provider_id, actor_id)
        started = time.perf_counter()
        for attempt in range(self.max_retries + 1):
            try:
                response = client.chat.completions.create(
                    model=model, messages=messages, temperature=temperature,
                    max_tokens=max_tokens, timeout=self.timeout_seconds,
                )
                raw = response.usage
                usage = Usage(
                    prompt_tokens=getattr(raw, "prompt_tokens", 0) or 0,
                    completion_tokens=getattr(raw, "completion_tokens", 0) or 0,
                    total_tokens=getattr(raw, "total_tokens", 0) or 0,
                )
                redis = get_redis()
                if redis:
                    redis.delete(f"llm:failures:{provider_id}")
                return Completion(
                    response.choices[0].message.content or "", usage,
                    getattr(response, "model", model),
                    int((time.perf_counter() - started) * 1000),
                )
            except TRANSIENT_ERRORS as exc:
                self._failure(provider_id)
                if attempt >= self.max_retries:
                    raise LLMUnavailable("模型服务暂时不可用") from exc
                time.sleep(min(8.0, 0.5 * 2**attempt) + random.uniform(0, 0.25))
        raise LLMUnavailable("模型服务暂时不可用")

    def stream(self, *, client, provider_id: str, actor_id: str, model: str,
               messages: list[dict], temperature: float, max_tokens: int) -> Iterator[tuple[str, Usage | None]]:
        self._guard(provider_id, actor_id)
        try:
            response = client.chat.completions.create(
                model=model, messages=messages, temperature=temperature,
                max_tokens=max_tokens, stream=True,
                stream_options={"include_usage": True}, timeout=self.timeout_seconds,
            )
            for chunk in response:
                raw = getattr(chunk, "usage", None)
                if raw:
                    yield "", Usage(
                        getattr(raw, "prompt_tokens", 0) or 0,
                        getattr(raw, "completion_tokens", 0) or 0,
                        getattr(raw, "total_tokens", 0) or 0,
                    )
                elif chunk.choices and chunk.choices[0].delta.content:
                    yield chunk.choices[0].delta.content, None
        except TRANSIENT_ERRORS as exc:
            self._failure(provider_id)
            logger.exception("Streaming model call failed: provider=%s", provider_id)
            raise LLMUnavailable("模型流式输出失败") from exc
