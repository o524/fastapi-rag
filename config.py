import os


# ============================================================
# OpenAI / LLM 配置
# ============================================================
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")

# ============================================================
# 数据库与缓存
# ============================================================
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://user:pass@localhost:5432/ragdb")
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379")

# ============================================================
# RAG 参数
# ============================================================
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", "500"))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "50"))
TOP_K = int(os.getenv("TOP_K", "5"))
MAX_CONTEXT_TOKENS = int(os.getenv("MAX_CONTEXT_TOKENS", "4000"))
MAX_HISTORY_TURNS = int(os.getenv("MAX_HISTORY_TURNS", "10"))
TEMPERATURE = float(os.getenv("TEMPERATURE", "0.3"))
RERANK_THRESHOLD = float(os.getenv("RERANK_THRESHOLD", "0.3"))
SIMILARITY_THRESHOLD = float(os.getenv("SIMILARITY_THRESHOLD", "0.2"))

# ============================================================
# 上传与向量
# ============================================================
UPLOAD_DIR = os.getenv("UPLOAD_DIR", "uploads")
VECTOR_DIM = int(os.getenv("VECTOR_DIM", "1536"))
CACHE_TTL = int(os.getenv("CACHE_TTL", "3600"))

# ============================================================
# JWT 认证
# ============================================================
JWT_SECRET = os.getenv("JWT_SECRET", "change-me-in-production-please")
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_HOURS = int(os.getenv("JWT_EXPIRE_HOURS", "24"))
DEFAULT_ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin")
DEFAULT_ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "admin123")

# ============================================================
# ★ 特异性研发岗位角色定义
# 避坑指南：
# 1. 每个角色绑定一个 metadata_filter，用于 RAG 检索时按芯片/技术栈过滤
# 2. 每个角色有独立的 system_prompt 后缀，注入专业话术
# 3. 角色枚举必须与数据库 User.role 字段保持一致
# ============================================================
ROLE_DEFINITIONS = {
    "admin": {
        "name": "系统管理员",
        "description": "全部权限，可管理用户、文档、系统配置",
        "metadata_filter": {},
        "prompt_suffix": "",
    },
    "esp32_dev": {
        "name": "ESP32 嵌入式开发",
        "description": "ESP32 系列芯片固件开发、FreeRTOS、ESP-IDF",
        "metadata_filter": {"chip_platform": "ESP32", "tech_stack": "FreeRTOS"},
        "prompt_suffix": (
            "你正在协助一位 ESP32 嵌入式开发工程师。请使用 ESP-IDF 编程规范、"
            "FreeRTOS 任务管理术语，优先引用 ESP32 技术参考手册中的内容。"
            "涉及 GPIO、I2C、SPI、Wi-Fi/BLE 协议栈时，请给出 ESP32 特有的 API 调用示例。"
        ),
    },
    "hc32_dev": {
        "name": "HC32F4A0 嵌入式开发",
        "description": "华大 HC32F4A0 系列 MCU 开发",
        "metadata_filter": {"chip_platform": "HC32F4A0", "tech_stack": "ARM Cortex-M4"},
        "prompt_suffix": (
            "你正在协助一位 HC32F4A0 嵌入式开发工程师。请使用华大半导体 HC32F4A0 "
            "的寄存器定义和外设库函数名称，优先引用 HC32F4A0 数据手册和用户手册。"
            "涉及定时器、ADC、DMA、CAN 总线时，请给出 HC32F4A0 特有的配置代码。"
        ),
    },
    "rk3588_dev": {
        "name": "RK3588/RV1126 嵌入式开发",
        "description": "瑞芯微 RK3588/RV1126 平台开发、Linux BSP、NPU 推理",
        "metadata_filter": {"chip_platform": "RK3588,RV1126", "tech_stack": "Linux,NPU"},
        "prompt_suffix": (
            "你正在协助一位瑞芯微平台嵌入式开发工程师。请使用 RK3588/RV1126 的 "
            "TRM 术语、RGA 加速、MPP 编解码框架、RKNN NPU 推理 API。"
            "涉及 DRM、V4L2、ALSA 时，请给出 Rockchip BSP 特有的配置方法。"
        ),
    },
    "qt_dev": {
        "name": "QT 开发",
        "description": "Qt/C++ 桌面与嵌入式应用开发",
        "metadata_filter": {"tech_stack": "Qt,C++"},
        "prompt_suffix": (
            "你正在协助一位 Qt 开发工程师。请使用 Qt 框架的类名、信号槽机制、"
            "QML 组件名称，优先引用 Qt 官方文档。涉及跨平台编译、"
            "CMake/qmake 构建系统时，请给出 Qt 特有的配置。"
        ),
    },
    "linux_driver_dev": {
        "name": "Linux 驱动开发",
        "description": "Linux 内核驱动、设备树、字符/块设备驱动开发",
        "metadata_filter": {"tech_stack": "Linux,Kernel,Driver"},
        "prompt_suffix": (
            "你正在协助一位 Linux 驱动开发工程师。请使用 Linux 内核编码规范、"
            "设备树语法、内核 API（如 kmalloc、request_irq、ioremap），"
            "优先引用 Linux 内核文档和 LDD3。涉及中断、DMA、sysfs 时，"
            "请给出内核态的标准实现模式。"
        ),
    },
    "agent_dev": {
        "name": "Agent 开发",
        "description": "AI Agent、LangChain/LangGraph、工具调用与编排",
        "metadata_filter": {"tech_stack": "LangChain,LangGraph,Agent"},
        "prompt_suffix": (
            "你正在协助一位 AI Agent 开发工程师。请使用 LangChain/LangGraph 的"
            "组件名称（Agent、Tool、Memory、Chain），优先引用 LangChain 官方文档。"
            "涉及 Function Calling、RAG、Multi-Agent 协作时，请给出 Python 实现示例。"
        ),
    },
    "user": {
        "name": "普通用户",
        "description": "基本问答权限，无特定岗位过滤",
        "metadata_filter": {},
        "prompt_suffix": "",
    },
    "viewer": {
        "name": "只读用户",
        "description": "仅可问答，不可上传文档",
        "metadata_filter": {},
        "prompt_suffix": "",
    },
}

# 所有有效角色名列表
VALID_ROLES = list(ROLE_DEFINITIONS.keys())

# ============================================================
# 文档解析状态机
# PENDING → PARSING → SUCCESS / FAILED
# ============================================================
DOC_STATUS = {
    "PENDING": "pending",
    "PARSING": "parsing",
    "SUCCESS": "success",
    "FAILED": "failed",
}

# ============================================================
# 默认 System Prompt（基础模板，角色后缀会动态拼接）
# ============================================================
SYSTEM_PROMPT_BASE = """你是 TechBrain 企业技术研发助手。

请根据资料相关程度分级回答：
1. 资料高度相关：以资料为主直接、完整回答，并标注真实来源。
2. 资料部分相关：先回答资料可确认内容；未覆盖部分可用通用工程知识补充，但必须标注“通用知识补充”。
3. 资料不相关但属于通用技术问题：可以正常回答，并说明“以下基于通用知识，不是当前知识库文档结论”。
4. 只有问题依赖企业私有参数、缺少关键输入会明显误导，或涉及危险越权操作时才拒绝；拒绝时说明缺少什么以及如何继续排查。

要求：
- 不得伪造企业事实、引用、芯片参数或测试结果；不确定内容明确提示验证。
- 用户询问“你是谁”“介绍自己”等普通问题时直接回答，不要求知识库必须有资料。
- 步骤使用编号，代码注明平台和版本，安全操作给出警告。"""

SYSTEM_PROMPT = SYSTEM_PROMPT_BASE
