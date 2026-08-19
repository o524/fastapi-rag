"""
Linux 驱动开发工程师 - 专属工具集。

提供工具：
1. kernel_src_search    - 检索 Linux 内核源码
2. device_tree_parse    - 解析设备树（.dts）文件
3. shell_exec           - 执行 Shell 命令（需审批）
4. dmesg_analyze        - 分析内核日志 dmesg 输出

避坑指南：
1. shell_exec 可执行任意命令，必须标记 requires_approval=True；
2. 内核源码检索应使用向量数据库，此处提供离线兜底；
3. 设备树解析可能涉及硬件拓扑，输出需标注可信度。
"""

import json
import logging
import subprocess
import re
from typing import Any

logger = logging.getLogger(__name__)

# ------------------------------------------------------------------
# 工具 1：Linux 内核源码检索
# ------------------------------------------------------------------
KERNEL_SRC_PARAMS = {
    "type": "object",
    "properties": {
        "symbol": {
            "type": "string",
            "description": "内核符号名，如 'device_create', 'pci_register_driver'",
        },
        "subsystem": {
            "type": "string",
            "description": "内核子系统: char/block/net/usb/pci/i2c/spi/gpio/dma",
        },
    },
    "required": ["symbol"],
}


def kernel_src_search(symbol: str, subsystem: str = "") -> str:
    """
    检索 Linux 内核源码中的函数/结构体定义。

    生产环境应使用向量数据库索引内核源码（如 Elixir Bootlin 的离线版）。
    此处提供常用驱动 API 的参考。
    """
    KERNEL_API_REFERENCE = {
        "device_create": {
            "header": "linux/device.h",
            "signature": "struct device *device_create(struct class *cls, struct device *parent, dev_t devt, void *drvdata, const char *fmt, ...)",
            "description": "在 sysfs 中创建设备节点（/dev/xxx）",
            "example": (
                "device_create(my_class, NULL, devt, NULL, \"mydevice%d\", minor);\n"
                "// ⚠️ 必须在 class_create() 之后调用\n"
                "// ⚠️ 模块卸载时需调用 device_destroy() 清理"
            ),
            "kernel_version": "2.6.15+",
        },
        "pci_register_driver": {
            "header": "linux/pci.h",
            "signature": "int pci_register_driver(struct pci_driver *driver)",
            "description": "注册 PCI/PCIe 设备驱动",
            "example": (
                "static struct pci_driver my_driver = {\n"
                "    .name = \"my_pci_drv\",\n"
                "    .id_table = my_pci_ids,\n"
                "    .probe = my_probe,\n"
                "    .remove = my_remove,\n"
                "};\n"
                "module_pci_driver(my_driver);  // 推荐使用 module_pci_driver 宏"
            ),
            "kernel_version": "2.4+",
        },
        "request_irq": {
            "header": "linux/interrupt.h",
            "signature": "int request_irq(unsigned int irq, irq_handler_t handler, unsigned long flags, const char *name, void *dev)",
            "description": "注册中断处理函数",
            "example": (
                "ret = request_irq(irq_num, my_irq_handler,\n"
                "                  IRQF_SHARED | IRQF_TRIGGER_RISING,\n"
                "                  \"my_device\", dev_ptr);\n"
                "// ⚠️ 中断上下文中不能调用可能导致睡眠的函数（如 mutex_lock, kmalloc(GFP_KERNEL)）\n"
                "// ⚠️ 模块卸载时必须调用 free_irq() 释放"
            ),
            "pitfall": "中断处理函数中禁止睡眠！使用 spin_lock 而非 mutex_lock。",
        },
        "dma_alloc_coherent": {
            "header": "linux/dma-mapping.h",
            "signature": "void *dma_alloc_coherent(struct device *dev, size_t size, dma_addr_t *dma_handle, gfp_t gfp)",
            "description": "分配 DMA 一致性内存",
            "example": (
                "dma_addr_t dma_handle;\n"
                "void *cpu_addr = dma_alloc_coherent(dev, PAGE_SIZE, &dma_handle, GFP_KERNEL);\n"
                "if (!cpu_addr) {\n"
                "    dev_err(dev, \"DMA alloc failed\\n\");\n"
                "    return -ENOMEM;\n"
                "}"
            ),
            "pitfall": "ARM/RISC-V 平台上，DMA 内存必须对齐到 cache line。对于 RK3588，cache line 为 64 字节。",
        },
        "gpiod_get": {
            "header": "linux/gpio/consumer.h",
            "signature": "struct gpio_desc *gpiod_get(struct device *dev, const char *con_id, enum gpiod_flags flags)",
            "description": "获取 GPIO 描述符（新 API，推荐替代 gpio_request）",
            "example": (
                "struct gpio_desc *reset_gpio = gpiod_get(dev, \"reset\", GPIOD_OUT_HIGH);\n"
                "if (IS_ERR(reset_gpio)) {\n"
                "    return PTR_ERR(reset_gpio);\n"
                "}"
            ),
            "kernel_version": "3.13+",
        },
        "i2c_transfer": {
            "header": "linux/i2c.h",
            "signature": "int i2c_transfer(struct i2c_adapter *adap, struct i2c_msg *msgs, int num)",
            "description": "执行 I2C 传输（支持多消息组合读写）",
            "example": (
                "struct i2c_msg msgs[2];\n"
                "msgs[0].addr = client->addr;\n"
                "msgs[0].flags = 0;  // 写\n"
                "msgs[0].buf = &reg_addr;\n"
                "msgs[0].len = 1;\n"
                "msgs[1].addr = client->addr;\n"
                "msgs[1].flags = I2C_M_RD;  // 读\n"
                "msgs[1].buf = data;\n"
                "msgs[1].len = len;\n"
                "ret = i2c_transfer(client->adapter, msgs, 2);"
            ),
            "pitfall": "i2c_transfer 可能在原子上下文中调用，注意不要使用可能睡眠的锁。",
        },
    }

    result = KERNEL_API_REFERENCE.get(symbol)
    if result:
        return json.dumps(result, ensure_ascii=False)
    return json.dumps({
        "found": False,
        "symbol": symbol,
        "subsystem": subsystem,
        "message": f"未找到 '{symbol}' 的离线参考。建议：1) 查询向量数据库中的内核源码索引 2) 访问 https://elixir.bootlin.com/linux/latest/source",
    }, ensure_ascii=False)


# ------------------------------------------------------------------
# 工具 2：设备树解析
# ------------------------------------------------------------------
DT_PARSE_PARAMS = {
    "type": "object",
    "properties": {
        "dts_content": {
            "type": "string",
            "description": "设备树源文件 (.dts) 内容",
        },
    },
    "required": ["dts_content"],
}


def device_tree_parse(dts_content: str) -> str:
    """
    解析设备树（Device Tree Source）内容，提取关键硬件配置。

    避坑：DTS 语法错误会导致内核启动失败，解析需标注可信度。
    """
    result = {
        "compatible": [],
        "reg": [],
        "interrupts": [],
        "clocks": [],
        "gpios": [],
        "nodes": [],
        "warnings": [],
    }

    # 提取 compatible 字符串
    compatible_matches = re.findall(r'compatible\s*=\s*"([^"]+)"', dts_content)
    result["compatible"] = compatible_matches

    # 提取 reg 地址
    reg_matches = re.findall(r'reg\s*=\s*<([^>]+)>', dts_content)
    for reg in reg_matches:
        values = re.findall(r'0x[0-9a-fA-F]+', reg)
        result["reg"].append({"raw": reg.strip(), "values": values})

    # 提取中断配置
    irq_matches = re.findall(r'interrupts\s*=\s*<([^>]+)>', dts_content)
    for irq in irq_matches:
        result["interrupts"].append(irq.strip())

    # 提取 GPIO
    gpio_matches = re.findall(r'(?:reset|enable|cs|irq)-gpios?\s*=\s*<([^>]+)>', dts_content)
    for gpio in gpio_matches:
        result["gpios"].append(gpio.strip())

    # 提取时钟
    clock_matches = re.findall(r'clocks\s*=\s*<([^>]+)>', dts_content)
    for clk in clock_matches:
        result["clocks"].append(clk.strip())

    # 提取节点名称
    node_matches = re.findall(r'^\s*(\w+[@])?(\w+)\s*\{', dts_content, re.MULTILINE)
    result["nodes"] = [m[1] for m in node_matches if m[1] not in ('v1', 'v2')]

    # 检测常见问题
    if 'status = "disabled"' in dts_content:
        result["warnings"].append("⚠️ 存在 disabled 节点，确认是否需要启用")
    if 'status = "okay"' not in dts_content and 'status = "ok"' not in dts_content:
        result["warnings"].append("⚠️ 未找到 okay 状态节点，设备可能未启用")

    result["node_count"] = len(result["nodes"])
    result["confidence"] = "medium"  # 正则解析可信度为中等

    return json.dumps(result, ensure_ascii=False)


# ------------------------------------------------------------------
# 工具 3：Shell 命令执行（需审批）
# ------------------------------------------------------------------
SHELL_EXEC_PARAMS = {
    "type": "object",
    "properties": {
        "command": {
            "type": "string",
            "description": "要执行的 Shell 命令",
        },
        "timeout": {
            "type": "integer",
            "description": "超时时间（秒），默认 30",
        },
    },
    "required": ["command"],
}


def shell_exec(command: str, timeout: int = 30) -> str:
    """
    执行 Shell 命令。

    避坑：
    1. 此工具必须标记 requires_approval=True，防止 Agent 自动执行危险命令；
    2. 禁止 rm -rf、mkfs、dd 等危险操作；
    3. 生产环境应在沙箱/容器中执行。
    """
    # 危险命令黑名单
    DANGEROUS_COMMANDS = [
        r"rm\s+-rf\s+/", r"mkfs\.", r"dd\s+if=", r">\s*/dev/sd",
        r"chmod\s+777", r"wget.*\|\s*(ba)?sh", r"curl.*\|\s*(ba)?sh",
        r":(){ :|:& };:",  # fork bomb
    ]

    for pattern in DANGEROUS_COMMANDS:
        if re.search(pattern, command):
            return json.dumps({
                "error": "拒绝执行危险命令",
                "matched_pattern": pattern,
                "advice": "如需执行此操作，请在终端中手动执行并确认。",
            }, ensure_ascii=False)

    try:
        result = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd="/tmp",  # 限制在临时目录
        )
        return json.dumps({
            "stdout": result.stdout[:2000],
            "stderr": result.stderr[:1000],
            "returncode": result.returncode,
            "truncated": len(result.stdout) > 2000 or len(result.stderr) > 1000,
        }, ensure_ascii=False)
    except subprocess.TimeoutExpired:
        return json.dumps({"error": f"命令执行超时（{timeout}秒）"})
    except Exception as e:
        return json.dumps({"error": str(e)})


# ------------------------------------------------------------------
# 工具 4：dmesg 内核日志分析
# ------------------------------------------------------------------
DMESG_PARAMS = {
    "type": "object",
    "properties": {
        "log_text": {
            "type": "string",
            "description": "dmesg 输出的日志文本",
        },
    },
    "required": ["log_text"],
}


def dmesg_analyze(log_text: str) -> str:
    """
    分析 dmesg 内核日志，检测常见驱动问题。

    避坑：dmesg 可能包含内核地址信息（KASLR 泄漏），但此处仅做模式匹配不对外暴露。
    """
    result = {
        "boot_stage": "",
        "kernel_version": "",
        "hardware_errors": [],
        "driver_warnings": [],
        "memory_issues": [],
        "oops_traces": [],
    }

    # 提取内核版本
    version_match = re.search(r"Linux version (\S+)", log_text)
    if version_match:
        result["kernel_version"] = version_match.group(1)

    # 检测硬件错误
    if re.search(r"PCIe.*error|AER.*error|Machine Check", log_text, re.IGNORECASE):
        result["hardware_errors"].append("🔴 PCIe/AER 硬件错误检测到")
    if re.search(r"ata\d+.*error|I/O error", log_text, re.IGNORECASE):
        result["hardware_errors"].append("🔴 磁盘 I/O 错误")

    # 检测驱动问题
    if re.search(r"probe of .* failed with error", log_text):
        matches = re.findall(r"probe of (.*?) failed with error (-?\d+)", log_text)
        for dev, err in matches:
            result["driver_warnings"].append(f"🟠 驱动探测失败: {dev} (错误码: {err})")
    if re.search(r"timed? ?out", log_text, re.IGNORECASE):
        result["driver_warnings"].append("🟡 检测到超时警告")

    # 检测内存问题
    if re.search(r"Out of memory|oom-killer|Killed process", log_text):
        result["memory_issues"].append("🔴 OOM Killer 触发")
    if re.search(r"BUG:.*soft lockup|rcu_sched.*stall", log_text):
        result["memory_issues"].append("🟠 软锁死/RCU 停滞")

    # 检测 Oops/Panic
    if re.search(r"Oops:|Kernel panic|BUG:", log_text):
        oops_blocks = re.findall(r"(?:Oops:|Kernel panic|BUG:).*?(?=(?:Oops:|Kernel panic|BUG:)|$)", log_text, re.DOTALL)
        for block in oops_blocks[:3]:
            result["oops_traces"].append(block.strip()[:500])

    severity = "healthy"
    if result["hardware_errors"] or result["oops_traces"]:
        severity = "critical"
    elif result["memory_issues"]:
        severity = "warning"

    result["severity"] = severity
    return json.dumps(result, ensure_ascii=False)


# 导出工具注册信息
LINUX_DRIVER_TOOLS = [
    {
        "name": "kernel_src_search",
        "description": "检索 Linux 内核源码中的函数、结构体定义和驱动 API 用法。覆盖 char/block/net/usb/pci/i2c/spi/gpio/dma 等子系统。",
        "parameters": KERNEL_SRC_PARAMS,
        "func": kernel_src_search,
        "requires_approval": False,
        "max_output_length": 3000,
    },
    {
        "name": "device_tree_parse",
        "description": "解析设备树 (.dts) 文件，提取 compatible、reg、interrupts、clocks、gpios 等关键硬件配置。",
        "parameters": DT_PARSE_PARAMS,
        "func": device_tree_parse,
        "requires_approval": False,
        "max_output_length": 3000,
    },
    {
        "name": "shell_exec",
        "description": "在服务器上执行 Shell 命令。仅限安全的只读操作（如 cat、ls、grep），文件写入和删除操作需要人工审批。",
        "parameters": SHELL_EXEC_PARAMS,
        "func": shell_exec,
        "requires_approval": True,  # 必须审批
        "max_output_length": 3000,
    },
    {
        "name": "dmesg_analyze",
        "description": "分析 dmesg 内核日志，检测硬件错误、驱动 probe 失败、OOM、内核 Oops/Panic 等常见问题。",
        "parameters": DMESG_PARAMS,
        "func": dmesg_analyze,
        "requires_approval": False,
        "max_output_length": 3000,
    },
]