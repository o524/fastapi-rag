"""
基于 LangGraph 的企业级 Agent 状态机。

核心特性：
1. 岗位角色感知：根据用户角色（ESP32_DEV / LINUX_DRIVER_DEV / AGENT_DEV）自动加载专属工具集
2. LangGraph 状态图：包含 TOOL_CALL → APPROVAL_CHECK → EXECUTE → RESPOND 完整流程
3. Human-in-the-loop：写操作类工具必须经过人工审批节点
4. 多轮对话上下文：支持 session 记忆管理

LangGraph 状态节点：
    START → classify_intent → [tool_call] → approval_check → execute_tool → generate_response → END
                            → [direct_answer] → generate_response → END

避坑指南：
1. max_iterations 硬限制防止 Agent 陷入死循环（默认 10 次）；
2. 每次工具调用后检查 token 用量，防止超限；
3. 工具执行异常时不应中断 Agent，应返回错误信息让 LLM 自行处理；
4. 审批节点在同步模式下使用轮询，生产环境应改为异步回调（WebSocket/消息队列）；
5. LangGraph 的 checkpoint 可用于状态持久化，服务重启后恢复对话。
"""

import json
import logging
from typing import Any, TypedDict, Literal, Annotated
from openai import OpenAI

from enterprise_ai_middleware import global_config
from enterprise_ai_middleware.module5_agent.tools import (
    TOOL_REGISTRY,
    get_openai_tool_definitions,
    register_tool,
)
from enterprise_ai_middleware.module5_agent.human_loop import (
    approval_manager,
    ApprovalStatus,
)

logger = logging.getLogger(__name__)

# ------------------------------------------------------------------
# 岗位角色 → 工具集映射
# 每个岗位角色加载专属工具 + 通用工具
# ------------------------------------------------------------------
ROLE_TOOL_MAP = {
    "admin": [],           # 管理员加载全部工具
    "esp32_dev": [
        "esp32_sdk_lookup", "esp32_pin_check", "esp32_flash_log",
        "freertos_task_analyze",
    ],
    "hc32_dev": [
        "esp32_sdk_lookup",  # 通用 ARM 工具复用
        "esp32_pin_check",
        "freertos_task_analyze",
    ],
    "rk3588_dev": [
        "kernel_src_search", "device_tree_parse",
        "dmesg_analyze", "shell_exec",
    ],
    "linux_driver_dev": [
        "kernel_src_search", "device_tree_parse",
        "dmesg_analyze", "shell_exec",
    ],
    "qt_dev": [
        "code_review_check", "git_diff_analyze",
        "ci_pipeline_status",
    ],
    "agent_dev": [
        "jira_search", "git_diff_analyze",
        "code_review_check", "ci_pipeline_status",
    ],
    "user": [
        "search_knowledge",
    ],
}

# 通用工具（所有角色可用）
COMMON_TOOLS = ["search_knowledge", "mysql_query", "send_email"]


def load_role_tools(role: str) -> None:
    """
    根据用户岗位角色加载专属工具。

    避坑：工具注册是全局的，此处动态注册不会覆盖已有工具定义。
          如果角色专属工具尚未注册，会自动导入对应的工具模块。
    """
    tool_names = ROLE_TOOL_MAP.get(role, [])
    if role == "admin":
        tool_names = []
        for names in ROLE_TOOL_MAP.values():
            tool_names.extend(names)
        tool_names = list(set(tool_names))

    # 自动导入岗位专属工具模块
    if any(t.startswith("esp32_") or t.startswith("freertos_") for t in tool_names):
        try:
            from enterprise_ai_middleware.module5_agent.tools_esp32 import ESP32_TOOLS
            from enterprise_ai_middleware.module5_agent.tools import ToolDefinition
            for tool_info in ESP32_TOOLS:
                if tool_info["name"] not in TOOL_REGISTRY:
                    TOOL_REGISTRY[tool_info["name"]] = ToolDefinition(
                        name=tool_info["name"],
                        description=tool_info["description"],
                        parameters=tool_info["parameters"],
                        func=tool_info["func"],
                        requires_approval=tool_info["requires_approval"],
                        max_output_length=tool_info["max_output_length"],
                    )
        except ImportError:
            logger.warning("ESP32 工具模块加载失败")

    if any(t.startswith("kernel_") or t.startswith("device_") or t.startswith("dmesg_") or t == "shell_exec" for t in tool_names):
        try:
            from enterprise_ai_middleware.module5_agent.tools_linux_driver import LINUX_DRIVER_TOOLS
            from enterprise_ai_middleware.module5_agent.tools import ToolDefinition
            for tool_info in LINUX_DRIVER_TOOLS:
                if tool_info["name"] not in TOOL_REGISTRY:
                    TOOL_REGISTRY[tool_info["name"]] = ToolDefinition(
                        name=tool_info["name"],
                        description=tool_info["description"],
                        parameters=tool_info["parameters"],
                        func=tool_info["func"],
                        requires_approval=tool_info["requires_approval"],
                        max_output_length=tool_info["max_output_length"],
                    )
        except ImportError:
            logger.warning("Linux 驱动工具模块加载失败")

    if any(t in ("jira_search", "git_diff_analyze", "code_review_check", "ci_pipeline_status") for t in tool_names):
        try:
            from enterprise_ai_middleware.module5_agent.tools_agent_dev import AGENT_DEV_TOOLS
            from enterprise_ai_middleware.module5_agent.tools import ToolDefinition
            for tool_info in AGENT_DEV_TOOLS:
                if tool_info["name"] not in TOOL_REGISTRY:
                    TOOL_REGISTRY[tool_info["name"]] = ToolDefinition(
                        name=tool_info["name"],
                        description=tool_info["description"],
                        parameters=tool_info["parameters"],
                        func=tool_info["func"],
                        requires_approval=tool_info["requires_approval"],
                        max_output_length=tool_info["max_output_length"],
                    )
        except ImportError:
            logger.warning("Agent 开发工具模块加载失败")


# ------------------------------------------------------------------
# LangGraph 状态定义
# ------------------------------------------------------------------
class AgentState(TypedDict):
    """Agent 状态图的状态类型。"""
    messages: list[dict]                          # 对话消息列表
    user_role: str                                 # 当前用户岗位角色
    tool_calls_log: list[dict]                    # 工具调用日志
    approval_requests: list[dict]                 # 审批请求记录
    iteration_count: int                          # 当前迭代次数
    final_answer: str                             # 最终回答
    error: str                                    # 错误信息


# ------------------------------------------------------------------
# 角色感知 System Prompt 构建
# ------------------------------------------------------------------
ROLE_SYSTEM_PROMPTS = {
    "esp32_dev": """你是一个 ESP32 嵌入式开发专家助手。你可以调用以下专属工具：
- esp32_sdk_lookup: 查询 ESP-IDF API 文档和代码示例
- esp32_pin_check: 验证 GPIO 引脚配置冲突
- esp32_flash_log: 解析 ESP32 串口日志
- freertos_task_analyze: 分析 FreeRTOS 任务配置

回答时请使用 ESP-IDF 编程规范术语，引用 ESP32 技术参考手册中的内容。
涉及 GPIO/I2C/SPI/Wi-Fi/BLE 时，给出 ESP32 特有的 API 调用示例。""",

    "linux_driver_dev": """你是一个 Linux 驱动开发专家助手。你可以调用以下专属工具：
- kernel_src_search: 检索 Linux 内核源码和驱动 API
- device_tree_parse: 解析设备树 (.dts) 文件
- dmesg_analyze: 分析内核日志
- shell_exec: 执行 Shell 命令（需审批）

回答时请使用 Linux 内核开发术语，引用内核文档和驱动框架。
涉及字符设备/PCIe/I2C/SPI/DMA 时，给出 Linux 内核特有的 API 示例。""",

    "agent_dev": """你是一个 AI Agent 开发工程师助手。你可以调用以下专属工具：
- jira_search: 查询 Jira 缺陷/任务
- git_diff_analyze: 分析代码变更
- code_review_check: 自动化代码审查
- ci_pipeline_status: 查询 CI/CD 流水线状态

回答时请关注代码质量、CI/CD 流程、任务管理最佳实践。""",

    "rk3588_dev": """你是一个 RK3588/RV1126 嵌入式开发专家助手。你可以调用以下专属工具：
- kernel_src_search: 检索 Linux 内核源码（特别是 Rockchip BSP 相关）
- device_tree_parse: 解析 Rockchip 平台设备树
- dmesg_analyze: 分析内核日志
- shell_exec: 执行 Shell 命令（需审批）

回答时请关注 Rockchip 平台特有的硬件模块（MIPI CSI/DSI、NPU、VPU、RGA 等）。
涉及 DMA 时注意 RK3588 的 cache line 为 64 字节。""",
}

DEFAULT_SYSTEM_PROMPT = """你是一个企业级智能助手，可以调用工具完成任务。

规则：
1. 优先使用工具获取最新信息，不要凭空猜测
2. 写操作类工具（如发送邮件、执行Shell命令）需要人工审批
3. 数据库查询只允许 SELECT，不要尝试修改数据
4. 每次回答需要引用工具返回的实际数据
5. 如果工具执行失败，告知用户失败原因并提供替代方案"""


def build_system_prompt(role: str) -> str:
    """根据岗位角色构建 System Prompt。"""
    role_prompt = ROLE_SYSTEM_PROMPTS.get(role, "")
    if role_prompt:
        return role_prompt + "\n\n" + DEFAULT_SYSTEM_PROMPT
    return DEFAULT_SYSTEM_PROMPT


# ------------------------------------------------------------------
# LangGraph Agent 实现
# ------------------------------------------------------------------
class LangGraphAgent:
    """
    基于 LangGraph 的企业级 Agent。

    使用 LangGraph 的 StateGraph 构建状态机：
    - classify_intent: 分析用户意图，决定是否需要工具调用
    - tool_call: 执行 LLM Function Calling
    - approval_check: 检查是否需要人工审批
    - execute_tool: 执行工具并返回结果
    - generate_response: 生成最终回答
    """

    def __init__(self, user_role: str = "user"):
        self.client = OpenAI(
            api_key=global_config.openai_api_key,
            base_url=global_config.openai_base_url,
        )
        self.model = global_config.prompt.default_model
        self.user_role = user_role
        self.max_iterations = global_config.agent.max_iterations

        # 加载岗位专属工具
        load_role_tools(self.user_role)
        self.tools = get_openai_tool_definitions()
        self.system_prompt = build_system_prompt(self.user_role)

        logger.info(f"Agent 初始化完成，角色: {user_role}, 可用工具: {len(self.tools)} 个")

    def run(self, user_message: str) -> dict[str, Any]:
        """
        执行 Agent 对话。

        使用 LangGraph 状态图编排流程。
        如果 LangGraph 不可用，降级为简化版循环 Agent。
        """
        try:
            return self._run_with_langgraph(user_message)
        except ImportError:
            logger.warning("LangGraph 未安装，降级为简化版 Agent")
            return self._run_simple(user_message)

    def _run_with_langgraph(self, user_message: str) -> dict[str, Any]:
        """使用 LangGraph 状态图执行。"""
        from langgraph.graph import StateGraph, END
        from langgraph.checkpoint.memory import MemorySaver

        # 定义节点函数
        def classify_intent(state: AgentState) -> AgentState:
            """节点1：分析用户意图，决定是否需要工具调用。"""
            messages = state["messages"]
            if not messages:
                messages = [
                    {"role": "system", "content": self.system_prompt},
                    {"role": "user", "content": user_message},
                ]
            state["messages"] = messages
            state["iteration_count"] = state.get("iteration_count", 0) + 1

            # 检查是否超过最大迭代次数
            if state["iteration_count"] > self.max_iterations:
                state["error"] = "超过最大迭代次数"
                state["final_answer"] = "抱歉，处理您的请求时超过了最大迭代次数，请简化问题后重试。"
                return state

            # 调用 LLM 判断是否需要工具
            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                tools=self.tools,
                tool_choice="auto",
                temperature=0.1,
            )
            choice = response.choices[0]
            state["_last_response"] = choice
            return state

        def route_after_classify(state: AgentState) -> Literal["tool_call", "generate_response"]:
            """路由：判断是否需要工具调用。"""
            choice = state.get("_last_response")
            if choice and choice.message.tool_calls:
                return "tool_call"
            return "generate_response"

        def tool_call(state: AgentState) -> AgentState:
            """节点2：执行工具调用。"""
            choice = state["_last_response"]
            messages = state["messages"]
            tool_calls_log = state.get("tool_calls_log", [])
            approval_requests = state.get("approval_requests", [])

            for tool_call_item in choice.message.tool_calls:
                tool_name = tool_call_item.function.name
                tool_args = json.loads(tool_call_item.function.arguments)

                tool_info = TOOL_REGISTRY.get(tool_name)
                if tool_info is None:
                    result = json.dumps({"error": f"未知工具: {tool_name}"})
                elif tool_info.requires_approval:
                    # Human-in-the-loop 审批
                    approval = approval_manager.submit(
                        tool_name=tool_name,
                        tool_args=tool_args,
                        reason=f"Agent 请求调用 {tool_name}，参数: {json.dumps(tool_args, ensure_ascii=False)}",
                    )
                    approval_requests.append({
                        "id": approval.id,
                        "tool": tool_name,
                        "args": tool_args,
                        "status": "pending",
                    })
                    status = approval_manager.wait_for_approval(approval.id, timeout_seconds=120)
                    if status == ApprovalStatus.APPROVED:
                        approval_requests[-1]["status"] = "approved"
                        result = self._execute_tool(tool_name, tool_args)
                    else:
                        approval_requests[-1]["status"] = status.value
                        result = json.dumps({"error": f"审批未通过 ({status.value})，操作未执行。"})
                else:
                    result = self._execute_tool(tool_name, tool_args)

                tool_calls_log.append({
                    "tool": tool_name,
                    "args": tool_args,
                    "result": result[:500],
                })

                messages.append({
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [tool_call_item],
                })
                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call_item.id,
                    "content": result,
                })

            state["messages"] = messages
            state["tool_calls_log"] = tool_calls_log
            state["approval_requests"] = approval_requests
            return state

        def generate_response(state: AgentState) -> AgentState:
            """节点3：生成最终回答。"""
            choice = state.get("_last_response")
            messages = state["messages"]

            if choice and not choice.message.tool_calls and choice.message.content:
                # 无工具调用，直接返回 LLM 回答
                state["final_answer"] = choice.message.content
                return state

            # 工具调用后，再次请求 LLM 综合结果
            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=0.1,
            )
            state["final_answer"] = response.choices[0].message.content or ""
            return state

        # 构建 LangGraph 状态图
        workflow = StateGraph(AgentState)

        workflow.add_node("classify_intent", classify_intent)
        workflow.add_node("tool_call", tool_call)
        workflow.add_node("generate_response", generate_response)

        workflow.set_entry_point("classify_intent")

        workflow.add_conditional_edges(
            "classify_intent",
            route_after_classify,
            {"tool_call": "tool_call", "generate_response": "generate_response"},
        )
        workflow.add_edge("tool_call", "classify_intent")  # 循环回到分类节点
        workflow.add_edge("generate_response", END)

        # 使用 MemorySaver 做 checkpoint
        memory = MemorySaver()
        app = workflow.compile(checkpointer=memory)

        # 执行
        initial_state: AgentState = {
            "messages": [
                {"role": "system", "content": self.system_prompt},
                {"role": "user", "content": user_message},
            ],
            "user_role": self.user_role,
            "tool_calls_log": [],
            "approval_requests": [],
            "iteration_count": 0,
            "final_answer": "",
            "error": "",
        }

        config = {"configurable": {"thread_id": "session_1"}}
        final_state = app.invoke(initial_state, config)

        return {
            "answer": final_state.get("final_answer", ""),
            "tool_calls": final_state.get("tool_calls_log", []),
            "approval_requests": final_state.get("approval_requests", []),
            "iteration_count": final_state.get("iteration_count", 0),
            "user_role": self.user_role,
        }

    def _run_simple(self, user_message: str) -> dict[str, Any]:
        """降级方案：简化版 Agent（当 LangGraph 不可用时）。"""
        messages = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": user_message},
        ]

        tool_calls_log: list[dict] = []
        approval_requests: list[dict] = []

        for iteration in range(self.max_iterations):
            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                tools=self.tools,
                tool_choice="auto",
                temperature=0.1,
            )

            choice = response.choices[0]
            message = choice.message

            if message.tool_calls:
                for tool_call in message.tool_calls:
                    tool_name = tool_call.function.name
                    tool_args = json.loads(tool_call.function.arguments)

                    tool_info = TOOL_REGISTRY.get(tool_name)
                    if tool_info is None:
                        result = json.dumps({"error": f"未知工具: {tool_name}"})
                    elif tool_info.requires_approval:
                        approval = approval_manager.submit(
                            tool_name=tool_name,
                            tool_args=tool_args,
                            reason=f"Agent 请求调用 {tool_name}",
                        )
                        approval_requests.append({
                            "id": approval.id,
                            "tool": tool_name,
                            "args": tool_args,
                            "status": "pending",
                        })
                        status = approval_manager.wait_for_approval(approval.id, timeout_seconds=120)
                        if status == ApprovalStatus.APPROVED:
                            approval_requests[-1]["status"] = "approved"
                            result = self._execute_tool(tool_name, tool_args)
                        else:
                            approval_requests[-1]["status"] = status.value
                            result = json.dumps({"error": f"审批未通过，操作未执行。"})
                    else:
                        result = self._execute_tool(tool_name, tool_args)

                    tool_calls_log.append({
                        "tool": tool_name,
                        "args": tool_args,
                        "result": result[:500],
                    })

                    messages.append({
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [tool_call],
                    })
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": result,
                    })
            else:
                return {
                    "answer": message.content or "",
                    "tool_calls": tool_calls_log,
                    "approval_requests": approval_requests,
                    "iteration_count": iteration + 1,
                    "user_role": self.user_role,
                }

        return {
            "answer": "抱歉，处理您的请求时超过了最大迭代次数，请简化问题后重试。",
            "tool_calls": tool_calls_log,
            "approval_requests": approval_requests,
            "iteration_count": self.max_iterations,
            "user_role": self.user_role,
        }

    def _execute_tool(self, tool_name: str, tool_args: dict) -> str:
        """执行工具并返回结果。异常不中断 Agent，返回错误信息。"""
        try:
            tool_info = TOOL_REGISTRY.get(tool_name)
            if tool_info is None:
                return json.dumps({"error": f"未知工具: {tool_name}"})
            result = tool_info.func(**tool_args)
            if isinstance(result, str) and len(result) > tool_info.max_output_length:
                result = result[:tool_info.max_output_length] + "...(truncated)"
            return result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
        except Exception as e:
            logger.error(f"工具执行异常 [{tool_name}]: {e}")
            return json.dumps({"error": str(e)})


# ------------------------------------------------------------------
# 便捷函数：创建角色感知 Agent
# ------------------------------------------------------------------
def create_role_agent(user_role: str) -> LangGraphAgent:
    """
    根据用户岗位角色创建 Agent 实例。

    Args:
        user_role: 岗位角色，如 'esp32_dev', 'linux_driver_dev', 'agent_dev'

    Returns:
        配置了专属工具和 System Prompt 的 Agent 实例
    """
    if user_role not in ROLE_TOOL_MAP:
        logger.warning(f"未知角色 '{user_role}'，使用默认配置")
        user_role = "user"
    return LangGraphAgent(user_role=user_role)