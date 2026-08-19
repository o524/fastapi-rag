"""
岗位角色 → RAG 动态过滤桥接层。

核心功能：
1. 根据用户岗位角色自动生成 Metadata Filter
2. 根据用户岗位角色自动注入 System Prompt 后缀
3. 支持多角色叠加（如用户同时具有 ESP32 和 HC32 角色）
4. 提供角色感知的文档检索路由

避坑指南：
1. Metadata Filter 使用 PostgreSQL JSONB @> 操作符，确保 filter 结构与 chunk 的 metadata 字段匹配；
2. 多角色叠加时使用 OR 逻辑（任一角色匹配即可），而非 AND；
3. Prompt 后缀应按优先级拼接，避免重复内容；
4. 角色定义变更后需清除 RAG 缓存，否则用户可能看到过时的过滤结果。
"""

import logging
from typing import Any
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


@dataclass
class RoleDefinition:
    """岗位角色定义。"""
    role_key: str
    name: str
    description: str
    metadata_filter: dict = field(default_factory=dict)
    prompt_suffix: str = ""
    priority: int = 0  # 多角色时优先级


# 岗位角色定义表（与 config.py 保持同步）
ROLE_DEFINITIONS: dict[str, RoleDefinition] = {
    "admin": RoleDefinition(
        role_key="admin",
        name="系统管理员",
        description="全部权限，可管理用户、文档、系统配置",
        metadata_filter={},
        prompt_suffix="",
        priority=0,
    ),
    "esp32_dev": RoleDefinition(
        role_key="esp32_dev",
        name="ESP32 嵌入式开发",
        description="ESP32 系列芯片固件开发、FreeRTOS、ESP-IDF",
        metadata_filter={
            "chip_platform": "ESP32",
            "tech_stack": "FreeRTOS",
        },
        prompt_suffix=(
            "你正在协助一位 ESP32 嵌入式开发工程师。请使用 ESP-IDF 编程规范、"
            "FreeRTOS 任务管理术语，优先引用 ESP32 技术参考手册中的内容。"
            "涉及 GPIO、I2C、SPI、Wi-Fi/BLE 协议栈时，请给出 ESP32 特有的 API 调用示例。"
        ),
        priority=10,
    ),
    "hc32_dev": RoleDefinition(
        role_key="hc32_dev",
        name="HC32F4A0 嵌入式开发",
        description="华大 HC32F4A0 系列 MCU 开发",
        metadata_filter={
            "chip_platform": "HC32F4A0",
            "tech_stack": "ARM Cortex-M4",
        },
        prompt_suffix=(
            "你正在协助一位 HC32F4A0 嵌入式开发工程师。请使用华大半导体 HC32 系列的"
            "编程规范，优先引用 HC32F4A0 参考手册中的内容。"
            "涉及 GPIO、定时器、ADC、DMA 时，请给出 HC32F4A0 特有的寄存器配置示例。"
        ),
        priority=10,
    ),
    "rk3588_dev": RoleDefinition(
        role_key="rk3588_dev",
        name="RK3588/RV1126 嵌入式开发",
        description="瑞芯微 RK3588/RV1126 平台开发",
        metadata_filter={
            "chip_platform": ["RK3588", "RV1126"],
            "tech_stack": "Linux BSP",
        },
        prompt_suffix=(
            "你正在协助一位 RK3588/RV1126 嵌入式开发工程师。请使用 Rockchip 平台"
            "的开发术语，优先引用 RK3588/RV1126 TRM 参考手册中的内容。"
            "涉及 MIPI CSI/DSI、NPU、VPU、RGA、DMA 时，注意 RK3588 的 cache line 为 64 字节。"
        ),
        priority=10,
    ),
    "linux_driver_dev": RoleDefinition(
        role_key="linux_driver_dev",
        name="Linux 驱动开发",
        description="Linux 内核驱动开发",
        metadata_filter={
            "tech_stack": "Linux Kernel",
            "doc_type": ["driver", "kernel", "device_tree"],
        },
        prompt_suffix=(
            "你正在协助一位 Linux 驱动开发工程师。请使用 Linux 内核开发术语，"
            "引用内核文档和驱动框架。涉及字符设备、PCIe、I2C、SPI、DMA、设备树时，"
            "给出 Linux 内核特有的 API 示例和 sysfs 接口说明。"
        ),
        priority=10,
    ),
    "qt_dev": RoleDefinition(
        role_key="qt_dev",
        name="QT 开发",
        description="QT/QML 桌面应用开发",
        metadata_filter={
            "tech_stack": ["QT", "QML", "C++"],
            "doc_type": ["gui", "application"],
        },
        prompt_suffix=(
            "你正在协助一位 QT 开发工程师。请使用 QT 框架术语，"
            "优先引用 QT 官方文档和最佳实践。涉及信号槽、QML、模型/视图、"
            "事件处理时，给出 QT 特有的代码示例。"
        ),
        priority=10,
    ),
    "agent_dev": RoleDefinition(
        role_key="agent_dev",
        name="Agent 开发",
        description="AI Agent 开发工程师",
        metadata_filter={
            "tech_stack": ["LangChain", "LangGraph", "OpenAI", "Python"],
            "doc_type": ["api", "framework", "best_practice"],
        },
        prompt_suffix=(
            "你正在协助一位 AI Agent 开发工程师。请关注代码质量、CI/CD 流程、"
            "任务管理最佳实践。涉及 Agent 框架、工具调用、RAG 系统时，"
            "给出 LangChain/LangGraph 的代码示例。"
        ),
        priority=10,
    ),
    "user": RoleDefinition(
        role_key="user",
        name="普通用户",
        description="基础权限，可使用 RAG 问答",
        metadata_filter={},
        prompt_suffix="",
        priority=0,
    ),
}


class RoleRAGBridge:
    """
    岗位角色 → RAG 动态过滤桥接层。

    使用方式：
        bridge = RoleRAGBridge()
        filter_info = bridge.get_rag_filter("esp32_dev")
        # filter_info.metadata_filter = {"chip_platform": "ESP32", ...}
        # filter_info.prompt_suffix = "你正在协助一位 ESP32..."
    """

    def __init__(self):
        self.role_definitions = ROLE_DEFINITIONS

    def get_rag_filter(self, role: str) -> RoleDefinition:
        """
        获取单个岗位角色的 RAG 过滤配置。

        Args:
            role: 岗位角色标识，如 'esp32_dev'

        Returns:
            RoleDefinition 包含 metadata_filter 和 prompt_suffix
        """
        role_def = self.role_definitions.get(role)
        if role_def is None:
            logger.warning(f"未知角色 '{role}'，使用默认配置")
            return self.role_definitions.get("user", RoleDefinition(
                role_key="user",
                name="普通用户",
                description="",
                metadata_filter={},
                prompt_suffix="",
            ))
        return role_def

    def get_multi_role_filter(self, roles: list[str]) -> dict:
        """
        获取多角色叠加的 RAG 过滤配置。

        多角色时使用 OR 逻辑：任一角色匹配的文档都返回。
        例如：用户同时是 ESP32 和 HC32 的开发者，两个芯片平台的文档都应可见。

        Args:
            roles: 岗位角色列表，如 ['esp32_dev', 'hc32_dev']

        Returns:
            {
                "metadata_filter": {"$or": [{"chip_platform": "ESP32"}, {"chip_platform": "HC32F4A0"}]},
                "prompt_suffix": "组合的 Prompt",
            }
        """
        metadata_filters = []
        prompt_suffixes = []
        seen_suffixes = set()

        for role in roles:
            role_def = self.get_rag_filter(role)
            if role_def.metadata_filter:
                metadata_filters.append(role_def.metadata_filter)
            if role_def.prompt_suffix and role_def.prompt_suffix not in seen_suffixes:
                prompt_suffixes.append(role_def.prompt_suffix)
                seen_suffixes.add(role_def.prompt_suffix)

        # 合并 Metadata Filter
        if len(metadata_filters) == 0:
            combined_filter = {}
        elif len(metadata_filters) == 1:
            combined_filter = metadata_filters[0]
        else:
            combined_filter = {"$or": metadata_filters}

        # 合并 Prompt Suffix
        combined_prompt = "\n\n".join(prompt_suffixes) if prompt_suffixes else ""

        return {
            "metadata_filter": combined_filter,
            "prompt_suffix": combined_prompt,
        }

    def get_all_roles(self) -> list[dict]:
        """获取所有角色定义列表（用于管理后台展示）。"""
        return [
            {
                "role_key": rd.role_key,
                "name": rd.name,
                "description": rd.description,
                "has_metadata_filter": bool(rd.metadata_filter),
                "has_prompt_suffix": bool(rd.prompt_suffix),
            }
            for rd in self.role_definitions.values()
        ]

    def get_role_metadata_fields(self, role: str) -> dict:
        """
        获取角色关联的 metadata 字段名和值。
        用于前端展示角色可访问的文档范围。
        """
        role_def = self.get_rag_filter(role)
        return role_def.metadata_filter

    def validate_metadata_filter(self, metadata_filter: dict) -> bool:
        """
        验证 metadata_filter 是否能在 PostgreSQL JSONB 中正确执行。

        避坑：确保 filter 结构与 chunk 表 metadata 字段的结构一致。
        """
        if not metadata_filter:
            return True
        if "$or" in metadata_filter:
            return all(isinstance(f, dict) for f in metadata_filter["$or"])
        return isinstance(metadata_filter, dict)


# 全局单例
role_rag_bridge = RoleRAGBridge()


def get_role_rag_filter(role: str) -> dict:
    """
    便捷函数：获取角色 RAG 过滤配置。

    返回可直接传给 rag_pipeline.query() 的参数。
    """
    role_def = role_rag_bridge.get_rag_filter(role)
    return {
        "metadata_filter": role_def.metadata_filter if role_def.metadata_filter else {},
        "prompt_suffix": role_def.prompt_suffix,
        "role_name": role_def.name,
    }


def get_multi_role_rag_filter(roles: list[str]) -> dict:
    """
    便捷函数：获取多角色 RAG 过滤配置。
    """
    return role_rag_bridge.get_multi_role_filter(roles)