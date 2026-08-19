"""
工具注册表。
Agent 可调用的外部工具定义。

避坑指南：
1. 工具的 description 直接影响 LLM 的选择准确性，必须写清楚参数和返回值；
2. 写操作类工具（如发送邮件）必须标记 requires_approval=True；
3. 数据库查询类工具必须限制返回行数，防止大结果集撑爆 context；
4. 工具函数必须包含完整的异常处理，不应让异常传播到 Agent 层。
"""

import json
import logging
from typing import Any, Callable
from dataclasses import dataclass, field
from enterprise_ai_middleware import global_config

logger = logging.getLogger(__name__)


@dataclass
class ToolDefinition:
    """工具定义"""
    name: str
    description: str
    parameters: dict                        # JSON Schema 格式的参数定义
    func: Callable
    requires_approval: bool = False          # 是否需人工审批
    max_output_length: int = 2000


TOOL_REGISTRY: dict[str, ToolDefinition] = {}


def register_tool(
    name: str,
    description: str,
    parameters: dict,
    requires_approval: bool = False,
    max_output_length: int = 2000,
) -> Callable:
    """装饰器：注册工具到全局注册表。"""
    def decorator(func: Callable) -> Callable:
        TOOL_REGISTRY[name] = ToolDefinition(
            name=name,
            description=description,
            parameters=parameters,
            func=func,
            requires_approval=requires_approval,
            max_output_length=max_output_length,
        )
        return func
    return decorator


# ------------------------------------------------------------------
# 工具 1：查询 MySQL 数据库
# 避坑：只允许 SELECT，禁止 INSERT/UPDATE/DELETE（写操作需走审批流程）
# ------------------------------------------------------------------
MySQLQueryParams = {
    "type": "object",
    "properties": {
        "sql": {
            "type": "string",
            "description": "SELECT 查询语句，只允许只读操作。LIMIT 默认 100。",
        },
        "database": {
            "type": "string",
            "description": "数据库名称，如 'equipment_db' 或 'hr_db'",
        },
    },
    "required": ["sql", "database"],
}


@register_tool(
    name="mysql_query",
    description="查询 MySQL 数据库。只允许 SELECT 只读操作。用于查询设备信息、维修记录、员工信息等。",
    parameters=MySQLQueryParams,
    requires_approval=False,
)
def mysql_query(sql: str, database: str = "equipment_db") -> str:
    """
    执行 MySQL 只读查询。
    生产环境应从连接池获取连接，此处为示例简化。
    """
    import re
    sql_clean = sql.strip().rstrip(";")
    if not re.match(r"^\s*SELECT\b", sql_clean, re.IGNORECASE):
        return json.dumps({"error": "只允许 SELECT 只读查询"})
    if "LIMIT" not in sql_clean.upper():
        sql_clean += " LIMIT 100"

    try:
        import pymysql
        conn = pymysql.connect(
            host="localhost",
            port=3306,
            user="readonly_user",
            password="readonly_pass",
            database=database,
            charset="utf8mb4",
            connect_timeout=5,
        )
        cursor = conn.cursor()
        cursor.execute(sql_clean)
        columns = [desc[0] for desc in cursor.description]
        rows = cursor.fetchall()
        conn.close()

        result = [dict(zip(columns, row)) for row in rows]
        return json.dumps({
            "columns": columns,
            "row_count": len(result),
            "data": result,
        }, ensure_ascii=False, default=str)
    except Exception as e:
        logger.error(f"MySQL 查询失败: {e}")
        return json.dumps({"error": str(e)})


# ------------------------------------------------------------------
# 工具 2：发送企业邮件
# 避坑：必须标记 requires_approval=True，防止 Agent 自动发送错误邮件
# ------------------------------------------------------------------
SendEmailParams = {
    "type": "object",
    "properties": {
        "to": {
            "type": "array",
            "items": {"type": "string"},
            "description": "收件人邮箱列表",
        },
        "subject": {
            "type": "string",
            "description": "邮件主题",
        },
        "body": {
            "type": "string",
            "description": "邮件正文（支持 Markdown）",
        },
        "cc": {
            "type": "array",
            "items": {"type": "string"},
            "description": "抄送人邮箱列表",
        },
    },
    "required": ["to", "subject", "body"],
}


@register_tool(
    name="send_email",
    description="发送企业邮件。执行前需要人工审批确认。",
    parameters=SendEmailParams,
    requires_approval=True,
)
def send_email(to: list[str], subject: str, body: str, cc: list[str] | None = None) -> str:
    """
    发送邮件。
    实际生产环境应接入企业邮件系统（SMTP/Exchange API）。
    """
    try:
        import smtplib
        from email.mime.text import MIMEText
        from email.mime.multipart import MIMEMultipart

        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = "noreply@company.com"
        msg["To"] = ", ".join(to)
        if cc:
            msg["Cc"] = ", ".join(cc)

        msg.attach(MIMEText(body, "html", "utf-8"))

        with smtplib.SMTP("smtp.company.com", 587, timeout=10) as server:
            server.starttls()
            server.login("noreply@company.com", "password")
            server.send_message(msg)

        return json.dumps({"status": "sent", "to": to, "subject": subject})
    except Exception as e:
        logger.error(f"邮件发送失败: {e}")
        return json.dumps({"error": str(e)})


# ------------------------------------------------------------------
# 工具 3：查询知识库（RAG 检索）
# ------------------------------------------------------------------
SearchKnowledgeParams = {
    "type": "object",
    "properties": {
        "query": {
            "type": "string",
            "description": "搜索查询词",
        },
        "top_k": {
            "type": "integer",
            "description": "返回结果数量，默认 5",
        },
    },
    "required": ["query"],
}


@register_tool(
    name="search_knowledge",
    description="搜索企业内部知识库，返回相关文档片段。用于查找制度、手册、规范等。",
    parameters=SearchKnowledgeParams,
    requires_approval=False,
)
def search_knowledge(query: str, top_k: int = 5) -> str:
    """搜索企业知识库。"""
    try:
        from enterprise_ai_middleware.module2_rag.retriever import HybridRetriever
        retriever = HybridRetriever()
        results = retriever.retrieve(query)
        formatted = []
        for r in results[:top_k]:
            formatted.append({
                "content": r["content"][:500],
                "source": r.get("document_name", "unknown"),
                "page": r.get("page_number", 0),
                "score": round(r.get("score", 0), 4),
            })
        return json.dumps({"results": formatted}, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"error": str(e)})


def get_openai_tool_definitions() -> list[dict]:
    """将工具注册表转换为 OpenAI Function Calling 格式。"""
    tools = []
    for name, tool in TOOL_REGISTRY.items():
        tools.append({
            "type": "function",
            "function": {
                "name": name,
                "description": tool.description,
                "parameters": tool.parameters,
            },
        })
    return tools