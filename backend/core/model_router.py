"""
多模型动态路由分发器

避坑指南：
1. 不同厂商的 API 格式差异巨大，必须用 adapter 模式
2. API Key 必须从数据库/配置文件动态加载，不能硬编码
3. 支持 OpenAI、Azure、DeepSeek、Ollama、vLLM、阿里云等
"""
import json
import logging
import time
import threading
from pathlib import Path
from typing import Optional
from dataclasses import dataclass, field
from openai import OpenAI

logger = logging.getLogger(__name__)

MODEL_CONFIGS_FILE = Path(__file__).parent.parent.parent / "model_configs.json"

@dataclass
class ModelConfig:
    id: str
    name: str
    provider: str  # openai / azure / deepseek / ollama / vllm / aliyun
    base_url: str
    api_key: str
    model: str
    embedding_model: str = ""
    is_active: bool = False
    extra: dict = field(default_factory=dict)

class ModelRouter:
    """统一模型路由：加载配置 → 创建客户端 → 分发请求"""

    def __init__(self):
        self._configs: dict[str, ModelConfig] = {}
        self._clients: dict[str, OpenAI] = {}
        self._reload()

    def _reload(self):
        self._configs.clear()
        self._clients.clear()
        if MODEL_CONFIGS_FILE.exists():
            try:
                data = json.loads(MODEL_CONFIGS_FILE.read_text(encoding="utf-8"))
                for item in data:
                    cfg = ModelConfig(**{k: item.get(k, "") if k != "extra" else item.get(k, {}) for k in ModelConfig.__dataclass_fields__})
                    self._configs[cfg.id] = cfg
                    if cfg.provider == "deepseek_web":
                        continue
                    if cfg.api_key and cfg.base_url:
                        self._clients[cfg.id] = OpenAI(
                            api_key=cfg.api_key,
                            base_url=cfg.base_url,
                        )
            except Exception as e:
                logger.error(f"模型配置加载失败: {e}")

    def get_active(self) -> Optional[ModelConfig]:
        for cfg in self._configs.values():
            if cfg.is_active:
                return cfg
        return next(iter(self._configs.values()), None) if self._configs else None

    def get_config(self, model_id: str | None = None) -> Optional[ModelConfig]:
        """返回指定模型；未指定时返回当前激活模型。"""
        if model_id:
            return self._configs.get(model_id)
        return self.get_active()

    def get_client(self, model_id: str | None = None) -> OpenAI | None:
        if model_id:
            client = self._clients.get(model_id)
            if client is not None:
                return client
            cfg = self._configs.get(model_id)
            if cfg and cfg.provider == "deepseek_web":
                from backend.core.deepseek_web import get_client as get_web
                return get_web()
            return None
        active = self.get_active()
        if active and active.id in self._clients:
            return self._clients[active.id]
        if active and active.provider == "deepseek_web":
            from backend.core.deepseek_web import get_client as get_web
            return get_web()
        return None

    def list_models(self) -> list[dict]:
        return [
            {
                "id": c.id, "name": c.name, "provider": c.provider,
                "base_url": c.base_url, "model": c.model,
                "embedding_model": c.embedding_model, "is_active": c.is_active,
                "has_key": bool(c.api_key),
            }
            for c in self._configs.values()
        ]

    def add_model(self, cfg: dict) -> str:
        new_id = f"model_{len(self._configs) + 1}"
        cfg["id"] = new_id
        cfg["is_active"] = cfg.get("is_active", False)
        self._configs[new_id] = ModelConfig(**{k: cfg.get(k, "") for k in ModelConfig.__dataclass_fields__})
        self._persist()
        return new_id

    def update_model(self, model_id: str, updates: dict):
        if model_id in self._configs:
            for k, v in updates.items():
                if hasattr(self._configs[model_id], k):
                    setattr(self._configs[model_id], k, v)
            self._persist()

    def delete_model(self, model_id: str):
        self._configs.pop(model_id, None)
        self._clients.pop(model_id, None)
        self._persist()

    def activate(self, model_id: str):
        for c in self._configs.values():
            c.is_active = (c.id == model_id)
        self._persist()

    def reload(self):
        """配置文件被管理 API 修改后刷新内存客户端。"""
        self._reload()

    def _persist(self):
        data = [
            {"id": c.id, "name": c.name, "provider": c.provider, "base_url": c.base_url,
             "api_key": c.api_key, "model": c.model, "embedding_model": c.embedding_model,
             "is_active": c.is_active}
            for c in self._configs.values()
        ]
        MODEL_CONFIGS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

# 全局单例
model_router = ModelRouter()


def get_router() -> ModelRouter:
    return model_router