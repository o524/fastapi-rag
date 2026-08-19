# 延迟导入，避免循环依赖
# 使用时通过模块路径显式导入

__all__ = [
    "LangGraphAgent",
    "create_role_agent",
    "TOOL_REGISTRY",
    "register_tool",
    "get_openai_tool_definitions",
    "approval_manager",
    "ApprovalManager",
    "ApprovalStatus",
]


def get_agent():
    from enterprise_ai_middleware.module5_agent.agent import LangGraphAgent, create_role_agent
    return LangGraphAgent, create_role_agent


def get_tools():
    from enterprise_ai_middleware.module5_agent.tools import (
        TOOL_REGISTRY, register_tool, get_openai_tool_definitions,
    )
    return TOOL_REGISTRY, register_tool, get_openai_tool_definitions


def get_approval():
    from enterprise_ai_middleware.module5_agent.human_loop import (
        approval_manager, ApprovalManager, ApprovalStatus,
    )
    return approval_manager, ApprovalManager, ApprovalStatus