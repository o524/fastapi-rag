# TechBrain-AI-Middleware — 企业级智能研发中台

基于 **FastAPI + PGVector + Redis + LangGraph** 的**企业级智能研发中台**，专为硬核科技/IoT 研发团队设计。支持特异性岗位角色感知、文档生命周期管理、动态 RAG 知识隔离、Agent 工具编排、LoRA 微调及企业级落地自查。

---

## 功能特性

### 核心业务
- **特异性岗位角色体系**：8 个研发岗位角色（ESP32/HC32/RK3588/QT/Linux驱动/Agent 开发），RAG 检索自动按岗位注入 Metadata Filter 和 System Prompt 话术
- **文档生命周期管理**：完整的状态机（PENDING → PARSING → SUCCESS / FAILED），解析日志、分块数、元数据可追溯
- **标准后台管理闭环**：用户管理（增删改查、启停）、角色分配、登录/登出、JWT 鉴权
- **多格式导出**：后端异步生成 JSON/Markdown/TXT/Word/PDF，前端 Blob 流下载
- **多模型接口池**：管理员可管理多个 OpenAI 兼容接口，用户可设置偏好模型

### 高级 RAG
- **混合检索**：BM25 关键词 + 向量语义检索，可配置权重
- **Query 改写**：自动将模糊问题转化为精确检索查询
- **Rerank 重排序**：bge-reranker-v2-m3 对初步检索结果进行精准重排序
- **动态岗位过滤**：根据用户角色自动追加 PGVector Metadata Filter
- **上下文窗口管理**：智能 Token 计数，防止上下文溢出
- **SSE 流式输出**：实时生成回答，体验流畅

### Agent 编排
- **LangGraph 状态机**：classify_intent → tool_call → approval_check → execute → generate_response
- **岗位专属工具**：ESP32 SDK 查询、Linux 内核源码检索、Jira 任务查询、代码审查、Shell 执行等
- **Human-in-the-loop**：写操作/高风险操作必须经过人工审批
- **多轮对话上下文**：session 记忆管理，支持状态持久化

### 企业级中台
- **6 大模块**：Prompt Engineering → RAG Pipeline → 评测 → 微调 → Agent → 部署
- **RAGAS 自动化评测**：Context Relevancy / Faithfulness / Answer Relevancy / Context Recall
- **LoRA 微调配置**：Unsloth 框架，支持岗位特异性微调（嵌入式C代码规范等）
- **vLLM 部署**：高性能推理引擎，支持 AWQ 量化
- **API 网关**：JWT 鉴权 + Redis 限流 + Token 消耗统计
- **企业级落地自查清单**：57 项检查点，覆盖数据安全/高可用/可观测性/成本控制/合规审计

---

## 特异性岗位角色体系

| 角色 Key | 角色名称 | Metadata Filter | 典型场景 |
|----------|----------|-----------------|----------|
| `esp32_dev` | ESP32 嵌入式开发 | `chip_platform: ESP32, tech_stack: FreeRTOS` | ESP-IDF 开发、GPIO/SPI/I2C 驱动 |
| `hc32_dev` | HC32F4A0 嵌入式开发 | `chip_platform: HC32F4A0, tech_stack: ARM Cortex-M4` | 华大 MCU 外设驱动、CAN 总线 |
| `rk3588_dev` | RK3588/RV1126 嵌入式开发 | `chip_platform: RK3588,RV1126, tech_stack: Linux,NPU` | Rockchip BSP、NPU 推理、MPP 编解码 |
| `qt_dev` | QT 开发 | `tech_stack: Qt,C++` | Qt/C++ 桌面/嵌入式应用、QML |
| `linux_driver_dev` | Linux 驱动开发 | `tech_stack: Linux,Kernel,Driver` | 内核驱动、设备树、DMA/中断 |
| `agent_dev` | Agent 开发 | `tech_stack: LangChain,LangGraph,Agent` | AI Agent 编排、工具调用、RAG Pipeline |
| `admin` | 系统管理员 | 无过滤（全部可见） | 后台管理、用户/文档/配置管理 |
| `user` | 普通用户 | 无过滤 | 基本问答 |

**岗位隔离机制**：
1. 用户登录时携带角色信息（JWT payload 中 `role` 字段）
2. RAG 检索时，`role_rag_bridge.py` 根据角色自动注入 `metadata_filter` 到 PGVector 查询
3. System Prompt 中动态拼接该岗位的专业话术后缀
4. Agent 工具调用时，`load_role_tools()` 按角色加载专属工具集

---

## 项目结构

```
fastapi-rag/
├── main.py                          # FastAPI 服务入口（路由注册、CORS、中间件）
├── config.py                        # 全局配置（含 8 大岗位角色定义、文档状态机）
├── requirements.txt                 # Python 依赖
├── Dockerfile                       # 多阶段构建镜像
├── docker-compose.yaml              # 多服务编排（API + PGVector + Redis）
├── .env.example                     # 环境变量模板
├── .dockerignore                    # Docker 构建排除
├── init-db.sql                      # 数据库初始化脚本
│
├── api/                             # API 路由层
│   ├── auth_routes.py               # 认证 + 岗位角色管理（JWT）
│   ├── rag_routes.py                # RAG 问答 + SSE 流式 + 多格式导出
│   ├── document_routes.py           # 文档上传/解析/状态查询/CRUD
│   └── admin_routes.py              # 系统管理接口
│
├── rag/                             # RAG 核心引擎
│   ├── rag_pipeline.py              # 完整 RAG 流水线（含动态岗位过滤）
│   ├── retriever.py                 # 混合检索（BM25 + 向量）
│   ├── embedding.py                 # OpenAI Embedding
│   ├── generator.py                 # LLM 生成（含 SSE 流式）
│   └── context.py                   # 上下文窗口管理
│
├── document_parser/                 # 文档解析模块
│   ├── pipeline.py                  # 解析流水线（含状态机调度）
│   ├── pdf_parser.py                # PDF 解析（PyMuPDF）
│   ├── table_extractor.py           # 表格提取（pdfplumber）
│   ├── reading_order.py             # 阅读顺序纠正
│   ├── cleaner.py                   # 文本清洗与噪声过滤
│   └── models.py                    # 数据模型
│
├── storage/                         # 存储层
│   ├── models.py                    # SQLAlchemy 模型（User + Document 含状态机）
│   ├── pgvector_store.py            # PGVector 向量存储（含 Metadata Filter）
│   └── redis_cache.py               # Redis 缓存
│
├── static/                          # 前端页面
│   ├── index.html                   # 用户端 — 全宽 CODE 风格聊天界面
│   └── admin.html                   # 管理端 — 仪表盘 + 文档看板 + 用户管理
│
├── tests/                           # 测试
│   └── test_modules_456.py          # 模块 4/5/6 集成测试（30+ 用例）
│
└── enterprise_ai_middleware/        # 企业级 AI 中间件（6 大模块）
    ├── __init__.py                  # 全局配置（GlobalConfig 数据类）
    │
    ├── module1_prompt/              # 模块 1：Prompt Engineering
    │   ├── engine.py                # Prompt 模板引擎
    │   └── templates.py             # Few-shot / CoT 模板库
    │
    ├── module2_rag/                 # 模块 2：高级 RAG Pipeline
    │   ├── pipeline.py              # 高级 RAG 流水线（混合检索+Rerank）
    │   ├── loader.py                # 文档加载器
    │   ├── chunker.py               # 感知分块器
    │   ├── rewriter.py              # Query 改写器
    │   ├── retriever.py             # 混合检索器（BM25+向量）
    │   ├── reranker.py              # 重排序器
    │   └── role_rag_bridge.py       # ★ 岗位角色→RAG 动态过滤桥接
    │
    ├── module3_evaluation/          # 模块 3：RAG 自动化评测
    │   ├── evaluator.py             # RAGAS 评测引擎（4 项指标）
    │   ├── report.py                # 评测报告生成器（JSON+Markdown）
    │   └── auto_eval.py             # 自动化评测运行器（支持定时）
    │
    ├── module4_finetune/            # 模块 4：模型微调
    │   ├── dataset_builder.py       # 数据集构造器（Alpaca/ShareGPT）
    │   ├── train.py                 # LoRA 训练脚本（Unsloth）
    │   ├── lora_config.yaml         # 通用 LoRA 配置
    │   └── lora_config_embedded_c.yaml  # ★ 嵌入式C代码规范 LoRA 配置
    │
    ├── module5_agent/               # 模块 5：Agent 编排
    │   ├── agent.py                 # ★ LangGraph Agent 状态机（角色感知）
    │   ├── tools.py                 # 通用工具注册表
    │   ├── tools_esp32.py           # ★ ESP32 岗位专属工具（4 个）
    │   ├── tools_linux_driver.py    # ★ Linux 驱动岗位专属工具（4 个）
    │   ├── tools_agent_dev.py       # ★ Agent 开发岗位专属工具（4 个）
    │   └── human_loop.py            # Human-in-the-loop 审批管理器
    │
    └── module6_deployment/          # 模块 6：部署与网关
        ├── gateway.py               # ★ API 网关（JWT+限流+Token统计+清单端点）
        ├── auth.py                  # JWT 鉴权模块
        ├── checklist.py             # ★ 企业级落地自查清单（57 项）
        └── vllm_start.sh            # vLLM 启动脚本
```

---

## 技术栈

| 组件 | 技术 | 说明 |
|------|------|------|
| Web 框架 | FastAPI 0.115 | 高性能异步 Web 框架 |
| 向量数据库 | PGVector (PostgreSQL 16) | 向量相似度检索 + Metadata Filter + 全文搜索 |
| 缓存 | Redis 7 Alpine | Embedding 缓存 + 查询结果缓存 + 会话管理 |
| LLM | OpenAI 兼容 API | 支持 GPT-4o / DeepSeek / Qwen / vLLM / Ollama 等 |
| Embedding | OpenAI text-embedding-3-small | 1536 维向量 |
| 文档解析 | PyMuPDF + pdfplumber | PDF 表格提取 + 阅读顺序纠正 |
| 认证 | JWT (HS256) | 用户登录 + 角色鉴权（含岗位角色） |
| Agent | LangGraph | 状态机编排 + 工具调用 + Human-in-the-loop |
| 微调 | Unsloth + LoRA | Qwen2.5-7B 高效微调 |
| 评测 | RAGAS | 4 项核心指标自动化评测 |
| 推理 | vLLM | 高性能推理引擎 + AWQ 量化 |
| 容器化 | Docker + Docker Compose | 多阶段构建 + 健康检查 + 资源限制 |

---

## 快速开始

### 环境要求

- Python 3.11+
- Docker Desktop 4.0+
- OpenAI API Key（或兼容服务）

### 1. 配置环境变量

```bash
copy .env.example .env
```

编辑 `.env`，填入你的 API Key：

```
OPENAI_API_KEY=sk-your-api-key
```

### 2. 一键启动（Docker）

```bash
docker compose up -d
```

启动后访问：

| 地址 | 说明 |
|------|------|
| http://localhost:8000/ui | **用户端** — 智能问答聊天界面 |
| http://localhost:8000/admin | **管理端** — 文档看板/用户管理/系统配置 |
| http://localhost:8000/docs | Swagger API 文档 |
| http://localhost:8000/health | 健康检查 |

**默认管理员账号**：`admin` / `admin123`

### 3. 本地开发

```bash
pip install -r requirements.txt
docker compose up -d db redis      # 仅启动数据库和缓存
uvicorn main:app --reload --port 8000
```

另开终端启动异步解析 Worker（文档上传接口返回 `pending` 后由 Worker 完成解析）：

```bash
celery -A tasks.celery_app:celery_app worker --loglevel=INFO --pool=solo
# Windows 需在第三个终端单独启动定时恢复调度：
celery -A tasks.celery_app:celery_app beat --loglevel=INFO
```

生产部署使用 `docker compose up -d` 时会同时启动 `api/db/redis/worker`。解析失败可在管理端查看完整堆栈、调整 Chunk 参数并重试。

新增生产闭环接口：

- `GET /document/list?page=1&page_size=20`：分页文档列表
- `PUT /document/{id}`：编辑名称和 Metadata，并增量同步向量元数据
- `GET /document/{id}/parse-jobs`：解析任务、阶段、错误堆栈
- `POST /document/{id}/reparse`：携带新解析参数重新投递
- `PATCH /conversations/{session}/messages/{id}`：修改历史问题并重生成
- `POST /conversations/{session}/messages/{id}/regenerate`：回答重生成
- `PUT /messages/{id}/feedback`：赞踩和 Bad Case 反馈
- `GET /admin/bad-cases`：Bad Case 看板
- `GET /admin/integrity/checklist`：系统完整性检查

---

## 外部模型接入

本系统兼容所有 OpenAI API 协议的服务，只需配置 `OPENAI_BASE_URL` 和 `OPENAI_API_KEY`。

| 服务 | Base URL 示例 | 说明 |
|------|---------------|------|
| **OpenAI 官方** | `https://api.openai.com/v1` | GPT-4o、GPT-4o-mini |
| **Azure OpenAI** | `https://{resource}.openai.azure.com/openai/...` | 企业合规部署 |
| **DeepSeek** | `https://api.deepseek.com/v1` | 高性价比，128K 上下文 |
| **Ollama 本地** | `http://localhost:11434/v1` | 数据不出内网，零成本 |
| **vLLM 本地** | `http://localhost:8000/v1` | 高性能推理引擎 |
| **中转 API** | `https://api.example-proxy.com/v1` | 国内免代理访问 |

### 配置步骤

1. 打开管理端 `http://localhost:8000/admin`
2. 进入"系统设置"面板
3. 填写 `OPENAI_BASE_URL` 和 `OPENAI_API_KEY`
4. 选择对话模型和 Embedding 模型
5. 保存并重启服务

### Ollama 本地部署示例

```bash
ollama pull qwen2.5:7b
# 配置 .env
OPENAI_BASE_URL=http://localhost:11434/v1
OPENAI_API_KEY=ollama
OPENAI_MODEL=qwen2.5:7b
```

---

## API 接口

### 认证与用户管理

| 方法 | 路径 | 说明 |
|------|------|------|
| `POST` | `/auth/login` | 登录获取 Token（含岗位角色） |
| `GET` | `/auth/me` | 获取当前用户信息 |
| `POST` | `/auth/users` | 创建用户（admin） |
| `GET` | `/auth/users` | 用户列表（admin） |
| `PUT` | `/auth/users/{id}` | 更新用户（含角色变更） |
| `DELETE` | `/auth/users/{id}` | 删除用户（admin） |
| `GET` | `/auth/roles` | 获取所有岗位角色列表 |

### RAG 问答

| 方法 | 路径 | 说明 |
|------|------|------|
| `POST` | `/rag/query` | 问答查询（自动注入岗位 Metadata Filter） |
| `POST` | `/rag/query/stream` | SSE 流式问答 |
| `GET` | `/rag/history/{session_id}` | 会话历史 |
| `DELETE` | `/rag/history/{session_id}` | 清除会话 |
| `GET` | `/rag/export/{session_id}?format=json` | 导出会话（json/md/txt/word/pdf） |
| `POST` | `/rag/search` | 全文搜索文档 |

### 文档管理（含状态机）

| 方法 | 路径 | 说明 |
|------|------|------|
| `POST` | `/document/upload` | 上传 PDF（状态 → PENDING） |
| `GET` | `/document/list` | 文档列表（含解析状态、分块数、日志） |
| `GET` | `/document/{id}` | 文档详情（含元数据、解析日志） |
| `POST` | `/document/{id}/reparse` | 重新解析文档 |
| `DELETE` | `/document/{id}` | 删除文档及向量索引 |

### 系统管理

| 方法 | 路径 | 说明 |
|------|------|------|
| `GET` | `/health` | 健康检查 |
| `GET` | `/admin/status` | 系统状态（DB/Redis/向量数） |
| `PUT` | `/admin/config` | 更新系统配置 |
| `POST` | `/admin/cache/clear` | 清除缓存 |
| `GET` | `/admin/stats` | 统计信息 |
| `GET` | `/v1/checklist` | 企业级自查清单（JSON，管理员） |
| `GET` | `/v1/checklist/markdown` | 企业级自查清单（Markdown，管理员） |
| `GET` | `/v1/roles` | 列出所有岗位角色 |
| `GET` | `/v1/roles/{role}/filter` | 获取角色 RAG 过滤配置 |

---

## 文档生命周期状态机

```
PENDING ────→ PARSING ────→ SUCCESS
                 │
                 └──→ FAILED（含错误日志）
```

| 状态 | 说明 | 用户可见 |
|------|------|----------|
| `pending` | 已上传，等待解析 | ✅ 前端显示"等待解析" |
| `parsing` | 正在解析中 | ✅ 前端显示进度动画 |
| `success` | 解析成功 | ✅ 显示分块数、可检索 |
| `failed` | 解析失败 | ✅ 显示错误日志，支持重新解析 |

前端文档看板通过轮询（或 WebSocket）实时更新状态，解析失败时展示详细错误日志，支持一键重新解析。

---

## 企业级 AI 中间件 6 大模块

| 模块 | 目录 | 核心能力 |
|------|------|----------|
| **模块 1** | `module1_prompt/` | Prompt 模板引擎、Few-shot 示例库、CoT 推理链、JSON 强制输出 |
| **模块 2** | `module2_rag/` | 文档加载 → 感知分块 → Query 改写 → BM25+向量混合检索 → Rerank 重排序 → ★岗位角色动态过滤 |
| **模块 3** | `module3_evaluation/` | RAGAS 评测（4 项指标）、Markdown 报告生成、★自动化定时评测 |
| **模块 4** | `module4_finetune/` | Unsloth LoRA 微调、★岗位特异性配置（嵌入式C规范）、数据集构造 |
| **模块 5** | `module5_agent/` | ★LangGraph 状态机、★岗位专属工具集、Human-in-the-loop 审批 |
| **模块 6** | `module6_deployment/` | vLLM 部署、JWT 网关、Redis 限流、Token 统计、★57 项落地自查清单 |

---

## 集成测试

```bash
cd G:\WYB\ai_open\fastapi-rag
python tests/test_modules_456.py
```

覆盖 30+ 测试用例：

| 测试类 | 覆盖范围 |
|--------|----------|
| `TestModule4Finetune` | LoRA 配置加载、嵌入式C配置、数据集构造、数据集拆分 |
| `TestModule4Evaluation` | 评测样本/结果创建、报告生成、自动评测运行器 |
| `TestModule5Tools` | ESP32 SDK 查询、引脚检查、日志解析；Linux 内核检索、设备树解析、dmesg 分析；Jira 查询、代码审查 |
| `TestModule5Agent` | 角色 Agent 创建、工具映射、System Prompt 构建、审批流程、工具注册表 |
| `TestModule6Auth` | JWT 创建/验证/刷新、Token 类型校验 |
| `TestModule6Checklist` | 清单项数量（57）、维度覆盖、严重级别分布、Markdown/JSON 输出 |
| `TestModule6Gateway` | 内存限流器 |
| `TestRoleRAGBridge` | 单角色/多角色 Metadata Filter、未知角色降级 |

---

## 企业级落地自查清单

> 完整清单已生成至 `checklist_report.md`，共 **57 项检查点**，覆盖 5 个维度。

| 维度 | 检查项数 | 致命项 | 严重项 | 核心关注点 |
|------|----------|--------|--------|------------|
| **数据安全** | 15 | 5 | 6 | HTTPS/TLS、Prompt Injection 防护、API Key 管理、静态加密、访问控制 |
| **高可用** | 12 | 3 | 7 | 多实例负载均衡、数据库主从、断路器、降级策略、数据备份 |
| **可观测性** | 12 | 1 | 7 | 分布式链路追踪、Token 用量监控、告警规则、日志聚合、Dashboard |
| **成本控制** | 8 | 0 | 5 | Token 成本监控、缓存策略、模型选择策略、RAG 缓存命中率 |
| **合规审计** | 10 | 3 | 5 | 隐私保护、数据删除权、审计日志不可篡改、AI 内容标识、安全评估 |

调用方式：
```python
from enterprise_ai_middleware.module6_deployment.checklist import EnterpriseChecklist

checklist = EnterpriseChecklist()
report = checklist.generate()                          # JSON 报告
md = checklist.to_markdown(report)                     # Markdown 报告
checklist.to_json_file(report, "checklist.json")       # 保存 JSON
checklist.to_markdown_file(report, "checklist.md")     # 保存 Markdown
```

---

## 环境变量

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `OPENAI_API_KEY` | - | API Key（必填） |
| `OPENAI_BASE_URL` | `https://api.openai.com/v1` | 模型服务地址 |
| `OPENAI_MODEL` | `gpt-4o-mini` | 对话模型 |
| `EMBEDDING_MODEL` | `text-embedding-3-small` | Embedding 模型 |
| `DATABASE_URL` | `postgresql://user:pass@localhost:5432/ragdb` | PGVector 连接 |
| `REDIS_URL` | `redis://localhost:6379/0` | Redis 连接 |
| `CHUNK_SIZE` | `500` | 文档分块大小 |
| `CHUNK_OVERLAP` | `50` | 分块重叠量 |
| `TOP_K` | `5` | 检索返回数量 |
| `MAX_CONTEXT_TOKENS` | `4000` | 上下文最大 token |
| `TEMPERATURE` | `0.3` | LLM 温度 |
| `JWT_SECRET` | `change-me...` | JWT 签名密钥（生产必改） |
| `JWT_EXPIRE_HOURS` | `24` | Token 有效期 |
| `ADMIN_USERNAME` | `admin` | 默认管理员 |
| `ADMIN_PASSWORD` | `admin123` | 默认密码（生产必改） |
| `LOG_LEVEL` | `INFO` | 日志级别 |

---

## Docker Compose 服务

| 服务 | 镜像 | 端口 | 内存限制 |
|------|------|------|----------|
| `api` | 本地构建（Dockerfile） | 8000 | - |
| `db` | `pgvector/pgvector:pg16` | 5432 | 2G |
| `redis` | `redis:7-alpine` | 6379 | 512M |

---

## 常用命令

```bash
docker compose up -d              # 启动全部服务
docker compose up -d db redis     # 仅启动数据库和缓存
docker compose ps                 # 查看服务状态
docker compose logs -f api        # 查看 API 日志
docker compose restart api        # 重启 API
docker compose down               # 停止所有服务
docker compose down -v            # 停止并清理数据卷
```

---

## vLLM 生产部署

> **前提条件**：Linux + NVIDIA GPU (CUDA 12.x) + 显存 >= 16 GB。
> Windows 用户需通过 WSL2（带 GPU 直通）或远程 Linux 服务器部署。
> **无 GPU 环境**：可改用 CPU 推理（vllm_start.sh 中注释的备选方案），或直接使用 OpenAI / 兼容 API。

```bash
# Linux / WSL2 环境下启动 vLLM 推理服务
bash enterprise_ai_middleware/module6_deployment/vllm_start.sh

# 或手动启动
python -m vllm.entrypoints.openai.api_server \
    --model /models/finetuned-qwen-7b \
    --tensor-parallel-size 1 \
    --gpu-memory-utilization 0.9 \
    --max-model-len 8192 \
    --quantization awq \
    --port 8001

```

## License

MIT
