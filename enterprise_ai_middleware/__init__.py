import os
from dataclasses import dataclass, field


@dataclass
class PromptConfig:
    default_model: str = "gpt-4o"
    temperature: float = 0.1
    max_tokens: int = 2000
    json_enforce: bool = True


@dataclass
class RAGConfig:
    chunk_size: int = 500
    chunk_overlap: int = 50
    embedding_model: str = "text-embedding-3-small"
    top_k_retrieval: int = 20
    top_k_rerank: int = 5
    reranker_model: str = "BAAI/bge-reranker-v2-m3"
    bm25_weight: float = 0.3
    vector_weight: float = 0.7


@dataclass
class EvalConfig:
    ragas_metrics: list[str] = field(default_factory=lambda: [
        "context_relevancy",
        "faithfulness",
        "answer_relevancy",
        "context_recall",
    ])
    eval_llm: str = "gpt-4o-mini"


@dataclass
class FineTuneConfig:
    base_model: str = "unsloth/Qwen2.5-7B-Instruct"
    lora_r: int = 16
    lora_alpha: int = 16
    lora_dropout: float = 0.0
    learning_rate: float = 2e-4
    num_epochs: int = 3
    batch_size: int = 2
    gradient_accumulation_steps: int = 4
    max_seq_length: int = 2048


@dataclass
class AgentConfig:
    tools: list[str] = field(default_factory=lambda: ["mysql_query", "send_email"])
    approval_required: bool = True
    max_iterations: int = 10


@dataclass
class DeployConfig:
    model_path: str = "/models/finetuned-qwen-7b"
    tensor_parallel: int = 1
    gpu_memory_utilization: float = 0.9
    max_model_len: int = 8192
    quantization: str = "awq"
    jwt_secret: str = field(default_factory=lambda: os.getenv("JWT_SECRET", "change-me"))
    rate_limit_per_minute: int = 60


@dataclass
class GlobalConfig:
    openai_api_key: str = field(default_factory=lambda: os.getenv("OPENAI_API_KEY", ""))
    openai_base_url: str = field(default_factory=lambda: os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"))
    prompt: PromptConfig = field(default_factory=PromptConfig)
    rag: RAGConfig = field(default_factory=RAGConfig)
    eval: EvalConfig = field(default_factory=EvalConfig)
    finetune: FineTuneConfig = field(default_factory=FineTuneConfig)
    agent: AgentConfig = field(default_factory=AgentConfig)
    deploy: DeployConfig = field(default_factory=DeployConfig)


global_config = GlobalConfig()