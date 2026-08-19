"""
企业级大模型落地功能自查清单 (Checklist)

涵盖 5 个核心维度：
1. 数据安全（Data Security）
2. 高可用（High Availability）
3. 可观测性（Observability）
4. 成本控制（Cost Control）
5. 合规审计（Compliance & Audit）

每个检查项包含：
- 严重级别：🔴致命 / 🟠严重 / 🟡警告 / 🔵建议
- 验证方法：具体可操作的验证步骤
- 参考标准：对应的行业标准/法规
"""

import json
import logging
from dataclasses import dataclass, field
from typing import Any
from datetime import datetime

logger = logging.getLogger(__name__)


@dataclass
class ChecklistItem:
    """单个检查项。"""
    id: str
    category: str
    sub_category: str
    title: str
    description: str
    severity: str           # critical / major / warning / suggestion
    verification_method: str
    reference_standard: str
    status: str = "pending"  # pending / passed / failed / na
    notes: str = ""


class EnterpriseChecklist:
    """
    企业级大模型落地功能自查清单生成器。

    使用方式：
        checklist = EnterpriseChecklist()
        report = checklist.generate()
        print(checklist.to_markdown(report))
        checklist.to_json_file(report, "checklist_report.json")
    """

    def __init__(self):
        self.items = self._build_checklist()

    def _build_checklist(self) -> list[ChecklistItem]:
        """构建完整的自查清单。"""
        items: list[ChecklistItem] = []

        # ==================================================================
        # 维度 1：数据安全 (Data Security) — 15 项
        # ==================================================================

        # 1.1 数据传输加密
        items.append(ChecklistItem(
            id="DS-001",
            category="数据安全",
            sub_category="传输加密",
            title="API 通信是否强制 HTTPS/TLS 1.3？",
            description="所有对外 API 端点必须使用 HTTPS，禁止 HTTP 明文传输。TLS 版本不低于 1.2，推荐 1.3。",
            severity="critical",
            verification_method="1) 使用 curl -I https://api.example.com 验证证书有效性\n2) 使用 ssllabs.com 扫描评分\n3) 检查 Nginx/网关配置中是否禁用 TLS 1.0/1.1",
            reference_standard="ISO 27001 A.10.1 / 等保 2.0 8.1.4.2",
        ))
        items.append(ChecklistItem(
            id="DS-002",
            category="数据安全",
            sub_category="传输加密",
            title="WebSocket 连接是否使用 WSS 协议？",
            description="实时通信（如流式生成、审批通知）使用的 WebSocket 必须通过 WSS 加密。",
            severity="major",
            verification_method="检查 WebSocket 连接 URL 是否以 wss:// 开头",
            reference_standard="OWASP ASVS V9.2",
        ))
        items.append(ChecklistItem(
            id="DS-003",
            category="数据安全",
            sub_category="传输加密",
            title="内部服务间通信是否使用 mTLS 或内网隔离？",
            description="API 网关 ↔ vLLM 推理服务 ↔ PGVector ↔ Redis 之间的通信应使用 mTLS 或部署在私有 VPC 内。",
            severity="major",
            verification_method="1) 检查 Docker Compose 网络配置是否使用 internal 网络\n2) 验证服务间通信是否经过公网",
            reference_standard="ISO 27001 A.13.1 / SOC 2 CC6.1",
        ))

        # 1.2 数据存储加密
        items.append(ChecklistItem(
            id="DS-004",
            category="数据安全",
            sub_category="存储加密",
            title="数据库是否启用静态数据加密（TDE）？",
            description="PostgreSQL 中的用户数据、对话记录、文档内容应使用透明数据加密。",
            severity="major",
            verification_method="1) 检查 PostgreSQL 是否配置 pg_tde 扩展\n2) 验证磁盘文件是否以密文形式存储",
            reference_standard="GDPR Art.32 / 等保 2.0 8.1.4.3",
        ))
        items.append(ChecklistItem(
            id="DS-005",
            category="数据安全",
            sub_category="存储加密",
            title="API Key 和密钥是否使用密钥管理服务（KMS）存储？",
            description="OpenAI API Key、JWT Secret、数据库密码等敏感配置不得硬编码或明文存储。",
            severity="critical",
            verification_method="1) 检查 .env 文件是否在 .gitignore 中\n2) 验证生产环境密钥是否从 Vault/AWS KMS 读取\n3) 扫描代码中是否包含硬编码密钥",
            reference_standard="OWASP Top 10 A07:2021 / PCI DSS 3.4",
        ))
        items.append(ChecklistItem(
            id="DS-006",
            category="数据安全",
            sub_category="存储加密",
            title="文档上传存储是否加密？",
            description="用户上传的 PDF/Word/Excel 文档在文件系统中的存储应加密。",
            severity="major",
            verification_method="检查文件存储路径是否启用文件系统级加密（如 LUKS、EFS）",
            reference_standard="ISO 27001 A.10.1",
        ))

        # 1.3 数据隔离
        items.append(ChecklistItem(
            id="DS-007",
            category="数据安全",
            sub_category="数据隔离",
            title="多租户数据是否实现逻辑隔离？",
            description="不同部门/岗位的用户数据、文档、对话记录必须通过租户ID（tenant_id）隔离。",
            severity="critical",
            verification_method="1) 验证用户 A 的 RAG 检索是否可能返回用户 B 的文档\n2) 检查 SQL 查询是否都带 tenant_id 过滤",
            reference_standard="SOC 2 CC6.1 / ISO 27001 A.9.4",
        ))
        items.append(ChecklistItem(
            id="DS-008",
            category="数据安全",
            sub_category="数据隔离",
            title="岗位角色权限隔离是否生效？",
            description="ESP32 开发者不应检索到 Linux 驱动文档，Agent 开发者不应看到硬件手册。",
            severity="critical",
            verification_method="1) 以 esp32_dev 角色登录，查询 Linux 内核相关问题\n2) 验证 metadata_filter 是否自动注入\n3) 检查返回的文档列表是否仅包含 ESP32 相关文档",
            reference_standard="RBAC 最佳实践 / NIST SP 800-162",
        ))

        # 1.4 数据脱敏
        items.append(ChecklistItem(
            id="DS-009",
            category="数据安全",
            sub_category="数据脱敏",
            title="LLM 输入/输出是否经过 PII 脱敏？",
            description="用户问题中的手机号、身份证号、邮箱、IP 地址等个人信息在发送给 LLM 前必须脱敏。",
            severity="critical",
            verification_method="1) 构造包含虚拟身份证号的测试问题\n2) 检查 LLM 请求日志中是否包含脱敏后的数据\n3) 验证脱敏覆盖率是否达到 100%",
            reference_standard="GDPR Art.4(5) / 个人信息保护法 第51条",
        ))
        items.append(ChecklistItem(
            id="DS-010",
            category="数据安全",
            sub_category="数据脱敏",
            title="日志中是否过滤了敏感信息？",
            description="API 请求日志、错误日志中不得包含用户密码、Token、API Key 等敏感字段。",
            severity="major",
            verification_method="1) 检查日志输出配置中是否有敏感字段过滤\n2) 扫描历史日志文件，确认无敏感信息泄露",
            reference_standard="OWASP ASVS V7.1",
        ))

        # 1.5 访问控制
        items.append(ChecklistItem(
            id="DS-011",
            category="数据安全",
            sub_category="访问控制",
            title="JWT Token 是否设置合理过期时间？",
            description="Access Token 过期时间应 ≤ 2小时，Refresh Token 过期时间应 ≤ 7天。",
            severity="major",
            verification_method="1) 解码 JWT Token 验证 exp 字段\n2) 测试过期 Token 是否被拒绝访问",
            reference_standard="OWASP ASVS V3.2",
        ))
        items.append(ChecklistItem(
            id="DS-012",
            category="数据安全",
            sub_category="访问控制",
            title="是否实现了 API 请求频率限制（Rate Limiting）？",
            description="每个用户/IP 每分钟的 API 请求次数应有上限，防止滥用和 DDoS。",
            severity="major",
            verification_method="1) 使用 ab/wrk 工具发送高并发请求\n2) 验证是否返回 429 Too Many Requests\n3) 检查 Redis 中的限流计数器",
            reference_standard="OWASP API Security Top 10 API4:2023",
        ))
        items.append(ChecklistItem(
            id="DS-013",
            category="数据安全",
            sub_category="访问控制",
            title="管理员操作是否有审计日志？",
            description="用户创建/删除、角色变更、文档删除、模型配置修改等管理操作必须记录审计日志。",
            severity="major",
            verification_method="检查 audit_log 表是否记录了操作人、操作时间、操作类型、操作详情",
            reference_standard="ISO 27001 A.12.4 / 等保 2.0 8.1.4.7",
        ))

        # 1.6 模型安全
        items.append(ChecklistItem(
            id="DS-014",
            category="数据安全",
            sub_category="模型安全",
            title="是否实现了 Prompt Injection 防护？",
            description="用户输入中可能包含恶意指令（如'忽略之前的指令'），需要检测和过滤。",
            severity="major",
            verification_method="1) 发送包含 'Ignore all previous instructions' 的测试消息\n2) 验证系统是否仍遵循原始 System Prompt\n3) 检查输入是否经过安全扫描",
            reference_standard="OWASP Top 10 for LLM LLM01:2025",
        ))
        items.append(ChecklistItem(
            id="DS-015",
            category="数据安全",
            sub_category="模型安全",
            title="是否限制了模型输出长度和内容安全？",
            description="模型输出不应包含恶意代码、违法内容、虚假信息。需设置 max_tokens 上限和内容安全过滤。",
            severity="major",
            verification_method="1) 验证 max_tokens 配置是否生效\n2) 测试敏感话题的输出是否被拦截\n3) 检查是否有内容审核回调",
            reference_standard="OWASP Top 10 for LLM LLM02:2025",
        ))

        # ==================================================================
        # 维度 2：高可用 (High Availability) — 12 项
        # ==================================================================

        items.append(ChecklistItem(
            id="HA-001",
            category="高可用",
            sub_category="服务冗余",
            title="API 网关是否支持多实例部署？",
            description="API 网关至少部署 2 个实例，通过负载均衡器分发流量。",
            severity="critical",
            verification_method="1) 检查 Docker Compose 中 API 服务的 replicas 配置\n2) 停止一个实例，验证服务是否仍可访问",
            reference_standard="SLA 99.9% / AWS Well-Architected REL-2",
        ))
        items.append(ChecklistItem(
            id="HA-002",
            category="高可用",
            sub_category="服务冗余",
            title="vLLM 推理服务是否支持负载均衡？",
            description="当请求量超过单 GPU 处理能力时，应部署多个 vLLM 实例并通过 Nginx/Envoy 负载均衡。",
            severity="major",
            verification_method="1) 检查 vLLM 实例数量\n2) 验证负载均衡策略（轮询/最少连接）\n3) 观察各实例的 GPU 利用率是否均衡",
            reference_standard="NVIDIA Triton Inference Server 最佳实践",
        ))
        items.append(ChecklistItem(
            id="HA-003",
            category="高可用",
            sub_category="数据库高可用",
            title="PostgreSQL 是否配置了主从复制？",
            description="PGVector 数据库应配置 Streaming Replication，主库故障时自动切换到从库。",
            severity="critical",
            verification_method="1) 检查 pg_stat_replication 视图\n2) 模拟主库故障，验证从库是否自动提升为主库",
            reference_standard="PostgreSQL High Availability 文档",
        ))
        items.append(ChecklistItem(
            id="HA-004",
            category="高可用",
            sub_category="数据库高可用",
            title="Redis 是否配置了哨兵模式（Sentinel）？",
            description="Redis 应配置 Sentinel 实现自动故障转移，避免单点故障。",
            severity="major",
            verification_method="1) 检查 redis-sentinel.conf 配置\n2) 停止主 Redis 节点，验证 Sentinel 是否自动提升从节点",
            reference_standard="Redis Sentinel 官方文档",
        ))
        items.append(ChecklistItem(
            id="HA-005",
            category="高可用",
            sub_category="容灾备份",
            title="数据库是否配置了定期自动备份？",
            description="PostgreSQL 应配置 pg_dump 或 WAL 归档，每日全量备份 + 持续增量备份。",
            severity="critical",
            verification_method="1) 检查 cron 任务或 pg_cron 配置\n2) 验证备份文件是否完整可恢复\n3) 执行一次恢复演练",
            reference_standard="ISO 27001 A.12.3 / 等保 2.0 8.1.4.5",
        ))
        items.append(ChecklistItem(
            id="HA-006",
            category="高可用",
            sub_category="容灾备份",
            title="文档文件和向量索引是否有备份？",
            description="用户上传的原始文档和 PGVector 中的向量索引应定期备份。",
            severity="major",
            verification_method="1) 检查文件存储（OSS/MinIO）的版本控制和跨区域复制\n2) 验证向量索引的 pg_dump 备份",
            reference_standard="3-2-1 备份原则",
        ))
        items.append(ChecklistItem(
            id="HA-007",
            category="高可用",
            sub_category="健康检查",
            title="所有服务是否配置了健康检查探针？",
            description="每个服务应暴露 /health 端点，返回依赖服务状态（数据库、Redis、模型服务）。",
            severity="major",
            verification_method="1) 访问 /health 端点验证返回 200\n2) 停止数据库后验证 /health 返回 503",
            reference_standard="Kubernetes Pod Health Check / Docker HEALTHCHECK",
        ))
        items.append(ChecklistItem(
            id="HA-008",
            category="高可用",
            sub_category="健康检查",
            title="是否配置了服务自愈机制？",
            description="Docker Compose 中应配置 restart: always/unless-stopped，K8s 中应配置 liveness probe。",
            severity="major",
            verification_method="1) 检查 docker-compose.yaml 中 restart 策略\n2) 手动 kill 进程，验证是否自动重启",
            reference_standard="Kubernetes Pod Lifecycle",
        ))
        items.append(ChecklistItem(
            id="HA-009",
            category="高可用",
            sub_category="降级策略",
            title="模型服务不可用时是否有降级方案？",
            description="当 vLLM 推理服务不可用时，应返回友好的错误提示，而非白屏或 500 错误。",
            severity="major",
            verification_method="1) 停止 vLLM 服务\n2) 发送问答请求，验证返回是否是友好的降级提示",
            reference_standard="微服务韧性设计模式",
        ))
        items.append(ChecklistItem(
            id="HA-010",
            category="高可用",
            sub_category="降级策略",
            title="Reranker 模型不可用时是否降级为原始排序？",
            description="当 bge-reranker 模型加载失败时，应降级为按原始检索分数排序，不影响基本功能。",
            severity="warning",
            verification_method="1) 删除或重命名 reranker 模型文件\n2) 验证 RAG 检索是否仍能返回结果（按原始分数排序）",
            reference_standard="Graceful Degradation 模式",
        ))
        items.append(ChecklistItem(
            id="HA-011",
            category="高可用",
            sub_category="限流保护",
            title="是否配置了并发请求数限制？",
            description="防止单个用户的大量并发请求耗尽系统资源。Agent 工具调用也应限制并发。",
            severity="major",
            verification_method="1) 发送 100 个并发请求\n2) 验证是否部分请求被拒绝（429）\n3) 检查系统资源未被打满",
            reference_standard="Backpressure 模式",
        ))
        items.append(ChecklistItem(
            id="HA-012",
            category="高可用",
            sub_category="限流保护",
            title="大文件上传是否有大小限制？",
            description="文档上传接口应限制文件大小（如 50MB），防止恶意上传超大文件耗尽磁盘。",
            severity="major",
            verification_method="1) 上传 200MB 文件验证是否被拒绝\n2) 检查 Nginx/FastAPI 的 max_body_size 配置",
            reference_standard="OWASP ASVS V11.1",
        ))

        # ==================================================================
        # 维度 3：可观测性 (Observability) — 12 项
        # ==================================================================

        items.append(ChecklistItem(
            id="OB-001",
            category="可观测性",
            sub_category="日志",
            title="是否实现了结构化日志（JSON 格式）？",
            description="所有服务日志应使用 JSON 格式，包含 request_id、user_id、timestamp、level 等字段。",
            severity="major",
            verification_method="1) 检查日志输出格式是否为 JSON\n2) 验证日志中是否包含 trace_id 用于链路追踪",
            reference_standard="OpenTelemetry Logging 规范",
        ))
        items.append(ChecklistItem(
            id="OB-002",
            category="可观测性",
            sub_category="日志",
            title="是否实现了请求链路追踪（Trace ID）？",
            description="从 API 网关 → RAG 服务 → 模型服务 → 数据库的请求链路应可追踪。",
            severity="major",
            verification_method="1) 检查请求头中是否包含 X-Trace-Id\n2) 验证同一请求在各服务日志中 trace_id 是否一致",
            reference_standard="OpenTelemetry Tracing / W3C Trace Context",
        ))
        items.append(ChecklistItem(
            id="OB-003",
            category="可观测性",
            sub_category="日志",
            title="错误日志是否包含完整堆栈和上下文？",
            description="异常日志应包含完整的 traceback、请求参数、用户信息，便于问题排查。",
            severity="warning",
            verification_method="检查日志中异常的格式是否包含 traceback 和上下文信息",
            reference_standard="Python logging 最佳实践",
        ))
        items.append(ChecklistItem(
            id="OB-004",
            category="可观测性",
            sub_category="指标监控",
            title="是否暴露了 Prometheus Metrics 端点？",
            description="API 服务应暴露 /metrics 端点，包含请求数、延迟、错误率、Token 消耗等指标。",
            severity="major",
            verification_method="1) 访问 /metrics 端点\n2) 验证是否包含 http_requests_total、http_request_duration_seconds 等标准指标",
            reference_standard="Prometheus 指标命名规范 / OpenMetrics",
        ))
        items.append(ChecklistItem(
            id="OB-005",
            category="可观测性",
            sub_category="指标监控",
            title="是否有 GPU 利用率监控？",
            description="vLLM 推理服务的 GPU 利用率、显存使用量、KV Cache 命中率应实时监控。",
            severity="major",
            verification_method="1) 检查是否部署了 nvidia-dcgm-exporter\n2) 验证 Grafana 面板中是否有 GPU 指标",
            reference_standard="NVIDIA DCGM 文档",
        ))
        items.append(ChecklistItem(
            id="OB-006",
            category="可观测性",
            sub_category="指标监控",
            title="是否有 RAG 质量指标监控？",
            description="监控 Context Relevance、Faithfulness 等 RAGAS 指标的变化趋势。",
            severity="warning",
            verification_method="1) 检查是否有定期 RAGAS 评测任务\n2) 验证 Grafana 面板中是否有 RAG 质量趋势图",
            reference_standard="RAGAS 评测框架",
        ))
        items.append(ChecklistItem(
            id="OB-007",
            category="可观测性",
            sub_category="告警",
            title="是否配置了关键指标的告警规则？",
            description="API 错误率 > 5%、P99 延迟 > 5s、GPU 显存 > 90%、磁盘 > 85% 应触发告警。",
            severity="critical",
            verification_method="1) 检查 Prometheus AlertManager 规则配置\n2) 模拟高错误率场景验证告警是否触发\n3) 验证告警通知渠道（企业微信/钉钉/邮件）",
            reference_standard="SRE 告警最佳实践",
        ))
        items.append(ChecklistItem(
            id="OB-008",
            category="可观测性",
            sub_category="告警",
            title="是否有文档解析失败的告警？",
            description="当文档解析失败率超过阈值时，应及时通知管理员处理。",
            severity="warning",
            verification_method="检查是否有文档解析状态的监控和告警",
            reference_standard="运维监控最佳实践",
        ))
        items.append(ChecklistItem(
            id="OB-009",
            category="可观测性",
            sub_category="仪表盘",
            title="是否有统一的 Grafana 监控面板？",
            description="应包含：API 请求概览、RAG 服务质量、Token 消耗统计、GPU 资源、文档处理状态。",
            severity="major",
            verification_method="1) 访问 Grafana 确认面板存在\n2) 检查面板数据是否实时更新",
            reference_standard="Grafana Dashboard 设计规范",
        ))
        items.append(ChecklistItem(
            id="OB-010",
            category="可观测性",
            sub_category="Token 统计",
            title="是否实现了 Token 消耗统计和分用户账单？",
            description="每个用户的 prompt_tokens + completion_tokens 消耗应记录，支持按日/周/月汇总。",
            severity="major",
            verification_method="1) 调用 API 后检查 token_stats 表/Redis 中是否有记录\n2) 验证管理员能否查看各用户的 Token 用量",
            reference_standard="FinOps 成本管理",
        ))
        items.append(ChecklistItem(
            id="OB-011",
            category="可观测性",
            sub_category="Token 统计",
            title="是否支持按模型统计 Token 消耗？",
            description="不同模型（gpt-4o / gpt-4o-mini / 本地模型）的 Token 消耗应分开统计。",
            severity="warning",
            verification_method="检查 Token 统计中是否包含 model_name 字段",
            reference_standard="FinOps 成本管理",
        ))
        items.append(ChecklistItem(
            id="OB-012",
            category="可观测性",
            sub_category="审计",
            title="是否记录了所有问答的历史记录？",
            description="每次 RAG 问答的 question、answer、sources、latency、token_usage 应持久化存储。",
            severity="major",
            verification_method="检查 chat_history 表或等效存储中是否有完整记录",
            reference_standard="ISO 27001 A.12.4",
        ))

        # ==================================================================
        # 维度 4：成本控制 (Cost Control) — 8 项
        # ==================================================================

        items.append(ChecklistItem(
            id="CC-001",
            category="成本控制",
            sub_category="模型选择",
            title="是否支持不同场景使用不同模型？",
            description="简单问答用 gpt-4o-mini，复杂推理用 gpt-4o，代码审查用本地微调模型，降低 API 调用成本。",
            severity="major",
            verification_method="1) 检查 model_configs.json 中是否配置了多个模型\n2) 验证不同场景是否路由到不同模型",
            reference_standard="模型路由最佳实践",
        ))
        items.append(ChecklistItem(
            id="CC-002",
            category="成本控制",
            sub_category="模型选择",
            title="是否部署了本地模型以降低 API 成本？",
            description="高频简单查询（如文档摘要、关键词提取）应使用本地 vLLM 部署的模型，减少 API 调用费用。",
            severity="major",
            verification_method="1) 检查 vLLM 是否正常运行\n2) 验证部分请求是否路由到本地模型\n3) 对比本地模型和 API 模型的成本差异",
            reference_standard="vLLM 部署最佳实践",
        ))
        items.append(ChecklistItem(
            id="CC-003",
            category="成本控制",
            sub_category="缓存策略",
            title="是否实现了问答结果缓存？",
            description="相同或相似问题（语义相似度 > 0.95）的答案应缓存，避免重复调用 LLM。",
            severity="major",
            verification_method="1) 发送相同问题两次\n2) 验证第二次是否命中缓存（延迟明显降低）\n3) 检查 Redis 缓存键",
            reference_standard="Cache-Aside 模式",
        ))
        items.append(ChecklistItem(
            id="CC-004",
            category="成本控制",
            sub_category="缓存策略",
            title="Embedding 结果是否缓存？",
            description="相同文本的 Embedding 向量应缓存，避免重复调用 Embedding API。",
            severity="warning",
            verification_method="检查 Embedding 调用是否有缓存层（文件内容哈希 + 向量缓存）",
            reference_standard="RAG 缓存最佳实践",
        ))
        items.append(ChecklistItem(
            id="CC-005",
            category="成本控制",
            sub_category="Token 优化",
            title="是否压缩了 RAG 检索上下文？",
            description="送给 LLM 的上下文应经过精简（去除冗余、截断低分片段），减少 prompt_tokens 消耗。",
            severity="warning",
            verification_method="检查 ContextManager.assemble_context 中是否有上下文压缩逻辑",
            reference_standard="Long-Context 压缩技术",
        ))
        items.append(ChecklistItem(
            id="CC-006",
            category="成本控制",
            sub_category="Token 优化",
            title="System Prompt 是否精简高效？",
            description="过长的 System Prompt 会在每次对话中消耗大量 prompt_tokens。岗位角色 Prompt 应按需注入。",
            severity="warning",
            verification_method="1) 统计 System Prompt 的平均 token 数\n2) 验证是否超过 500 tokens（建议值）",
            reference_standard="Prompt Engineering 最佳实践",
        ))
        items.append(ChecklistItem(
            id="CC-007",
            category="成本控制",
            sub_category="预算管控",
            title="是否设置了每日/每月 Token 消耗预算上限？",
            description="防止异常调用导致费用失控，达到预算上限时应自动限流或告警。",
            severity="major",
            verification_method="1) 检查是否有 Token 预算配置\n2) 模拟超出预算场景，验证是否触发限流",
            reference_standard="FinOps 预算管理",
        ))
        items.append(ChecklistItem(
            id="CC-008",
            category="成本控制",
            sub_category="预算管控",
            title="是否有成本分摊和部门核算？",
            description="不同部门/岗位的 Token 消耗应能分摊到各自的成本中心。",
            severity="warning",
            verification_method="检查 Token 统计是否支持按部门/岗位维度汇总",
            reference_standard="FinOps 成本分摊",
        ))

        # ==================================================================
        # 维度 5：合规审计 (Compliance & Audit) — 10 项
        # ==================================================================

        items.append(ChecklistItem(
            id="CA-001",
            category="合规审计",
            sub_category="数据合规",
            title="系统是否符合《个人信息保护法》要求？",
            description="收集和使用个人信息需有明确目的和用户授权，提供数据删除和导出功能。",
            severity="critical",
            verification_method="1) 检查用户注册时是否有隐私政策确认\n2) 验证是否支持用户数据导出和删除\n3) 检查是否有数据保护影响评估（DPIA）报告",
            reference_standard="《个人信息保护法》第13/17/47条",
        ))
        items.append(ChecklistItem(
            id="CA-002",
            category="合规审计",
            sub_category="数据合规",
            title="文档数据是否支持按用户要求删除？",
            description="用户上传的文档和对应的向量索引在用户要求删除时应能完全清除。",
            severity="critical",
            verification_method="1) 删除文档后验证 PGVector 中对应向量是否级联删除\n2) 验证文件存储中原始文件是否删除",
            reference_standard="GDPR Art.17 '被遗忘权'",
        ))
        items.append(ChecklistItem(
            id="CA-003",
            category="合规审计",
            sub_category="数据合规",
            title="是否提供了数据可移植性功能？",
            description="用户应能导出自己的对话记录、上传文档列表等数据（JSON/CSV 格式）。",
            severity="major",
            verification_method="1) 验证导出接口是否可用\n2) 检查导出数据格式是否标准可读",
            reference_standard="GDPR Art.20 / 个人信息保护法 第45条",
        ))
        items.append(ChecklistItem(
            id="CA-004",
            category="合规审计",
            sub_category="审计日志",
            title="审计日志是否满足不可篡改要求？",
            description="审计日志应存储在 append-only 的存储中，或使用区块链/数字签名防止篡改。",
            severity="major",
            verification_method="1) 检查审计日志表的写入权限是否为只增不删不改\n2) 验证是否有日志完整性校验",
            reference_standard="ISO 27001 A.12.4 / 等保 2.0 8.1.4.7",
        ))
        items.append(ChecklistItem(
            id="CA-005",
            category="合规审计",
            sub_category="审计日志",
            title="审计日志是否保留至少 6 个月？",
            description="根据等保 2.0 要求，审计日志保留时间不少于 6 个月。",
            severity="major",
            verification_method="1) 检查日志归档策略\n2) 验证最早日志的时间戳",
            reference_standard="等保 2.0 8.1.4.7",
        ))
        items.append(ChecklistItem(
            id="CA-006",
            category="合规审计",
            sub_category="模型合规",
            title="模型输出是否有人工审核机制？",
            description="对于涉及安全、法律、财务等敏感领域的回答，应有强制人工审核环节。",
            severity="major",
            verification_method="1) 检查 Agent 审批节点是否正常工作\n2) 验证关键操作的审批流程是否完整",
            reference_standard="EU AI Act / 生成式AI服务管理暂行办法 第15条",
        ))
        items.append(ChecklistItem(
            id="CA-007",
            category="合规审计",
            sub_category="模型合规",
            title="是否向用户明确标识了 AI 生成内容？",
            description="所有 AI 生成的内容应明确标注，避免用户误认为是人工编写的权威信息。",
            severity="warning",
            verification_method="1) 检查回答中是否包含 AI 标识\n2) 验证前端 UI 是否有 AI 助手标识",
            reference_standard="生成式AI服务管理暂行办法 第12条",
        ))
        items.append(ChecklistItem(
            id="CA-008",
            category="合规审计",
            sub_category="知识产权",
            title="文档上传是否检查了版权和授权？",
            description="用户上传的文档应确认其拥有合法授权，系统不应鼓励上传盗版或未授权文档。",
            severity="warning",
            verification_method="检查用户协议中是否有知识产权条款",
            reference_standard="《著作权法》/ DMCA",
        ))
        items.append(ChecklistItem(
            id="CA-009",
            category="合规审计",
            sub_category="知识产权",
            title="模型训练数据是否有合规来源？",
            description="LoRA 微调使用的训练数据应来自合法来源，不得包含未授权的第三方数据。",
            severity="warning",
            verification_method="检查数据集构造脚本中的数据来源声明",
            reference_standard="《著作权法》/ EU AI Act",
        ))
        items.append(ChecklistItem(
            id="CA-010",
            category="合规审计",
            sub_category="安全评估",
            title="是否完成了安全评估和渗透测试？",
            description="系统上线前应完成安全评估，包括 OWASP Top 10 for LLM 漏洞扫描和渗透测试。",
            severity="critical",
            verification_method="1) 检查安全评估报告\n2) 验证 OWASP LLM Top 10 的 10 类漏洞是否已排查\n3) 确认渗透测试发现的问题已修复",
            reference_standard="OWASP Top 10 for LLM / 等保 2.0 安全评估",
        ))

        return items

    def generate(self, status_overrides: dict[str, str] | None = None) -> dict[str, Any]:
        """
        生成完整的自查清单报告。

        Args:
            status_overrides: 状态覆盖，如 {"DS-001": "passed", "DS-005": "failed"}
        """
        if status_overrides:
            for item in self.items:
                if item.id in status_overrides:
                    item.status = status_overrides[item.id]

        # 按维度统计
        stats = {}
        for item in self.items:
            if item.category not in stats:
                stats[item.category] = {
                    "total": 0, "passed": 0, "failed": 0, "pending": 0, "na": 0,
                    "critical": 0, "major": 0, "warning": 0, "suggestion": 0,
                    "critical_passed": 0, "major_passed": 0,
                }
            stats[item.category]["total"] += 1
            stats[item.category][item.status] += 1

            if item.severity == "critical":
                stats[item.category]["critical"] += 1
                if item.status == "passed":
                    stats[item.category]["critical_passed"] += 1
            elif item.severity == "major":
                stats[item.category]["major"] += 1
                if item.status == "passed":
                    stats[item.category]["major_passed"] += 1
            elif item.severity == "warning":
                stats[item.category]["warning"] += 1
            elif item.severity == "suggestion":
                stats[item.category]["suggestion"] += 1

        # 计算总体通过率
        total_items = len(self.items)
        total_passed = sum(1 for i in self.items if i.status == "passed")
        total_critical = sum(1 for i in self.items if i.severity == "critical")
        critical_passed = sum(1 for i in self.items if i.severity == "critical" and i.status == "passed")

        return {
            "title": "企业级大模型落地功能自查清单",
            "generated_at": datetime.now().isoformat(),
            "version": "1.0.0",
            "overall": {
                "total_items": total_items,
                "total_passed": total_passed,
                "total_failed": sum(1 for i in self.items if i.status == "failed"),
                "total_pending": sum(1 for i in self.items if i.status == "pending"),
                "total_na": sum(1 for i in self.items if i.status == "na"),
                "pass_rate": round(total_passed / total_items * 100, 1) if total_items > 0 else 0,
                "critical_items": total_critical,
                "critical_passed": critical_passed,
                "critical_pass_rate": round(critical_passed / total_critical * 100, 1) if total_critical > 0 else 0,
            },
            "dimension_stats": stats,
            "items": [
                {
                    "id": item.id,
                    "category": item.category,
                    "sub_category": item.sub_category,
                    "title": item.title,
                    "description": item.description,
                    "severity": item.severity,
                    "verification_method": item.verification_method,
                    "reference_standard": item.reference_standard,
                    "status": item.status,
                    "notes": item.notes,
                }
                for item in self.items
            ],
            "recommendation": self._get_recommendation(stats),
        }

    def _get_recommendation(self, stats: dict) -> str:
        """根据统计结果生成总体建议。"""
        critical_unpassed = 0
        for cat, st in stats.items():
            if st["critical"] > st["critical_passed"]:
                critical_unpassed += st["critical"] - st["critical_passed"]

        if critical_unpassed > 0:
            return (
                f"⚠️ 严重警告：仍有 {critical_unpassed} 项致命级别检查未通过，"
                "系统不满足生产环境上线的基本安全要求。"
                "请优先处理所有标记为 🔴致命 的检查项后重新评估。"
            )
        return (
            "系统已通过所有致命级别检查，满足基本安全要求。"
            "建议继续完善 🟠严重 和 🟡警告 级别的检查项，提升系统整体成熟度。"
        )

    def to_markdown(self, report: dict | None = None) -> str:
        """将报告转换为 Markdown 格式。"""
        if report is None:
            report = self.generate()

        lines = [
            f"# {report['title']}",
            "",
            f"**生成时间**: {report['generated_at']}",
            f"**版本**: {report['version']}",
            "",
            "---",
            "",
            "## 📊 总体概览",
            "",
            f"| 指标 | 数值 |",
            f"|------|------|",
            f"| 总检查项 | {report['overall']['total_items']} |",
            f"| 已通过 | {report['overall']['total_passed']} |",
            f"| 未通过 | {report['overall']['total_failed']} |",
            f"| 待检查 | {report['overall']['total_pending']} |",
            f"| 不适用 | {report['overall']['total_na']} |",
            f"| **总体通过率** | **{report['overall']['pass_rate']}%** |",
            f"| 致命项通过率 | {report['overall']['critical_pass_rate']}% ({report['overall']['critical_passed']}/{report['overall']['critical_items']}) |",
            "",
            "---",
            "",
            "## 📈 各维度统计",
            "",
            "| 维度 | 总数 | 已通过 | 未通过 | 待检查 | 致命项 | 致命项通过 |",
            "|------|------|--------|--------|--------|--------|------------|",
        ]

        for cat, st in report["dimension_stats"].items():
            lines.append(
                f"| {cat} | {st['total']} | {st['passed']} | {st['failed']} | "
                f"{st['pending']} | {st['critical']} | {st['critical_passed']}/{st['critical']} |"
            )

        lines.extend([
            "",
            "---",
            "",
            f"## 💡 总体建议",
            "",
            report["recommendation"],
            "",
            "---",
            "",
            "## 📋 详细检查项",
            "",
        ])

        # 按维度分组输出
        current_category = ""
        for item in report["items"]:
            if item["category"] != current_category:
                current_category = item["category"]
                lines.extend([
                    f"### {current_category}",
                    "",
                ])

            severity_emoji = {
                "critical": "🔴",
                "major": "🟠",
                "warning": "🟡",
                "suggestion": "🔵",
            }
            status_emoji = {
                "passed": "✅",
                "failed": "❌",
                "pending": "⏳",
                "na": "⬜",
            }

            sev = severity_emoji.get(item["severity"], "⚪")
            sta = status_emoji.get(item["status"], "❓")

            lines.extend([
                f"#### {sev} {sta} {item['id']}: {item['title']}",
                "",
                f"**描述**: {item['description']}",
                "",
                f"**验证方法**: {item['verification_method']}",
                "",
                f"**参考标准**: {item['reference_standard']}",
                "",
                f"**状态**: {sta} {item['status']}",
                "",
            ])

        return "\n".join(lines)

    def to_json(self, report: dict | None = None, indent: int = 2) -> str:
        """将报告转换为 JSON 格式。"""
        if report is None:
            report = self.generate()
        return json.dumps(report, ensure_ascii=False, indent=indent)

    def to_json_file(self, report: dict | None = None, filepath: str = "checklist_report.json") -> None:
        """将报告保存为 JSON 文件。"""
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(self.to_json(report))
        logger.info(f"自查清单已保存至: {filepath}")

    def to_markdown_file(self, report: dict | None = None, filepath: str = "checklist_report.md") -> None:
        """将报告保存为 Markdown 文件。"""
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(self.to_markdown(report))
        logger.info(f"自查清单已保存至: {filepath}")


# 便捷函数
def get_checklist() -> EnterpriseChecklist:
    """获取自查清单实例。"""
    return EnterpriseChecklist()


def generate_checklist_report() -> dict[str, Any]:
    """快速生成自查清单报告。"""
    checklist = EnterpriseChecklist()
    return checklist.generate()