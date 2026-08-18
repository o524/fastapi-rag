import os


OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")

DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql://user:pass@localhost:5432/ragdb"
)
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379")

CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", "500"))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "50"))
TOP_K = int(os.getenv("TOP_K", "5"))
MAX_CONTEXT_TOKENS = int(os.getenv("MAX_CONTEXT_TOKENS", "4000"))
MAX_HISTORY_TURNS = int(os.getenv("MAX_HISTORY_TURNS", "10"))
TEMPERATURE = float(os.getenv("TEMPERATURE", "0.3"))

SYSTEM_PROMPT = """你是一个专业的企业设备维修助手。请根据提供的文档内容回答用户问题。

规则：
1. 仅根据提供的文档内容回答，不要编造信息
2. 如果文档中没有相关信息，请明确告知用户
3. 回答要结构清晰，涉及步骤时使用编号列表
4. 涉及表格数据时，尽量保留表格格式
5. 引用文档来源时标注页码
6. 涉及安全操作时，必须在开头给出安全警告"""

UPLOAD_DIR = os.getenv("UPLOAD_DIR", "uploads")
VECTOR_DIM = int(os.getenv("VECTOR_DIM", "1536"))
CACHE_TTL = int(os.getenv("CACHE_TTL", "3600"))