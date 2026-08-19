# 延迟导入，避免循环依赖
# 使用时通过模块路径显式导入

__all__ = [
    "AdvancedRAGPipeline",
    "RoleRAGBridge",
    "role_rag_bridge",
    "get_role_rag_filter",
    "get_multi_role_rag_filter",
    "ROLE_DEFINITIONS",
]


def get_pipeline():
    from enterprise_ai_middleware.module2_rag.pipeline import AdvancedRAGPipeline
    return AdvancedRAGPipeline


def get_bridge():
    from enterprise_ai_middleware.module2_rag.role_rag_bridge import (
        RoleRAGBridge, role_rag_bridge, get_role_rag_filter,
        get_multi_role_rag_filter, ROLE_DEFINITIONS,
    )
    return RoleRAGBridge, role_rag_bridge, get_role_rag_filter, get_multi_role_rag_filter, ROLE_DEFINITIONS