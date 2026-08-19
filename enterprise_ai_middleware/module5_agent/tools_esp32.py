"""
ESP32 嵌入式开发工程师 - 专属工具集。

提供工具：
1. esp32_sdk_lookup  - 查询 ESP-IDF API 文档和示例
2. esp32_pin_check    - 验证 GPIO 引脚配置冲突
3. esp32_flash_log    - 解析 ESP32 串口 Flash 日志
4. freertos_task_analyze - 分析 FreeRTOS 任务配置

避坑指南：
1. 引脚配置查询涉及硬件安全，必须标记 requires_approval=False（只读），
   但涉及烧录操作的工具必须标记 requires_approval=True；
2. SDK 文档数据应来自向量数据库，此处提供兜底离线查询；
3. 日志解析可能涉及敏感信息，输出前需脱敏。
"""

import json
import logging
from typing import Any

logger = logging.getLogger(__name__)

# ------------------------------------------------------------------
# 工具 1：ESP-IDF SDK API 查询
# ------------------------------------------------------------------
ESP32_SDK_PARAMS = {
    "type": "object",
    "properties": {
        "api_name": {
            "type": "string",
            "description": "ESP-IDF API 函数名，如 'gpio_set_level', 'i2c_master_init'",
        },
        "component": {
            "type": "string",
            "description": "ESP-IDF 组件名，如 'gpio', 'i2c', 'spi', 'wifi', 'ble'",
        },
    },
    "required": ["api_name"],
}


def esp32_sdk_lookup(api_name: str, component: str = "") -> str:
    """
    查询 ESP-IDF SDK API 文档和代码示例。

    生产环境应从向量数据库检索，此处提供常用 API 的离线参考。
    """
    # 常用 ESP-IDF API 参考（离线兜底）
    SDK_REFERENCE = {
        "gpio_set_level": {
            "header": "driver/gpio.h",
            "signature": "esp_err_t gpio_set_level(gpio_num_t gpio_num, uint32_t level)",
            "description": "设置 GPIO 引脚输出电平（0=低电平, 1=高电平）",
            "example": (
                "// 设置 GPIO2 为高电平\n"
                "gpio_set_level(GPIO_NUM_2, 1);\n"
                "// ⚠️ 调用前必须先配置引脚为输出模式：\n"
                "// gpio_set_direction(GPIO_NUM_2, GPIO_MODE_OUTPUT);"
            ),
            "pitfall": "若引脚未配置为输出模式，可能导致 GPIO 矩阵异常，甚至损坏引脚。",
        },
        "gpio_config": {
            "header": "driver/gpio.h",
            "signature": "esp_err_t gpio_config(const gpio_config_t *pGPIOConfig)",
            "description": "批量配置 GPIO 引脚（方向、上下拉、中断类型）",
            "example": (
                "gpio_config_t io_conf = {\n"
                "    .pin_bit_mask = (1ULL << GPIO_NUM_2) | (1ULL << GPIO_NUM_4),\n"
                "    .mode = GPIO_MODE_OUTPUT,\n"
                "    .pull_up_en = GPIO_PULLUP_DISABLE,\n"
                "    .pull_down_en = GPIO_PULLDOWN_DISABLE,\n"
                "    .intr_type = GPIO_INTR_DISABLE,\n"
                "};\n"
                "gpio_config(&io_conf);"
            ),
            "pitfall": "pin_bit_mask 使用 64 位掩码，ESP32 最多 40 个 GPIO（0-39），超出范围会导致配置失败。",
        },
        "i2c_master_init": {
            "header": "driver/i2c.h",
            "signature": "esp_err_t i2c_master_init(i2c_port_t i2c_num, gpio_num_t sda, gpio_num_t scl, uint32_t clk_speed)",
            "description": "初始化 I2C 主机模式",
            "example": (
                "i2c_config_t conf = {\n"
                "    .mode = I2C_MODE_MASTER,\n"
                "    .sda_io_num = GPIO_NUM_21,\n"
                "    .scl_io_num = GPIO_NUM_22,\n"
                "    .sda_pullup_en = GPIO_PULLUP_ENABLE,\n"
                "    .scl_pullup_en = GPIO_PULLUP_ENABLE,\n"
                "    .master.clk_speed = 100000,\n"
                "};\n"
                "i2c_param_config(I2C_NUM_0, &conf);\n"
                "i2c_driver_install(I2C_NUM_0, I2C_MODE_MASTER, 0, 0, 0);"
            ),
            "pitfall": "ESP32 的 I2C 默认引脚可配置，但 I2C_NUM_0 默认 SDA=GPIO21, SCL=GPIO22。务必外接 4.7kΩ 上拉电阻。",
        },
        "xTaskCreate": {
            "header": "freertos/task.h",
            "signature": "BaseType_t xTaskCreate(TaskFunction_t pvTaskCode, const char *pcName, uint32_t usStackDepth, void *pvParameters, UBaseType_t uxPriority, TaskHandle_t *pxCreatedTask)",
            "description": "创建 FreeRTOS 任务",
            "example": (
                "xTaskCreate(\n"
                "    my_task_function,       // 任务函数\n"
                "    \"my_task\",             // 任务名称（调试用）\n"
                "    2048,                   // 栈大小（字，非字节！）\n"
                "    NULL,                   // 参数\n"
                "    5,                      // 优先级（0-24，越大越高）\n"
                "    NULL                    // 任务句柄\n"
                ");"
            ),
            "pitfall": "usStackDepth 单位是字（word=4字节），不是字节。2048 字 = 8KB。ESP32 上建议每个任务至少 2048 字。",
        },
        "esp_wifi_connect": {
            "header": "esp_wifi.h",
            "signature": "esp_err_t esp_wifi_connect(void)",
            "description": "连接 Wi-Fi（需先配置 SSID 和密码）",
            "example": (
                "wifi_config_t wifi_config = {\n"
                "    .sta = {\n"
                "        .ssid = \"MyWiFi\",\n"
                "        .password = \"password123\",\n"
                "    },\n"
                "};\n"
                "esp_wifi_set_config(WIFI_IF_STA, &wifi_config);\n"
                "esp_wifi_connect();"
            ),
            "pitfall": "Wi-Fi 连接前必须完成：1) nvs_flash_init() 2) esp_netif_init() 3) esp_event_loop_create_default() 4) esp_wifi_init()。缺少任何一步都会导致连接失败。",
        },
    }

    result = SDK_REFERENCE.get(api_name)
    if result:
        return json.dumps(result, ensure_ascii=False)
    else:
        return json.dumps({
            "found": False,
            "message": f"未找到 API '{api_name}' 的离线参考。建议查阅 ESP-IDF 官方文档：https://docs.espressif.com/projects/esp-idf/",
            "suggestion": "可尝试搜索向量数据库获取 SDK 文档相关内容。",
        }, ensure_ascii=False)


# ------------------------------------------------------------------
# 工具 2：GPIO 引脚冲突检查
# ------------------------------------------------------------------
ESP32_PIN_CHECK_PARAMS = {
    "type": "object",
    "properties": {
        "pin_config": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "pin": {"type": "integer", "description": "GPIO 引脚号 (0-39)"},
                    "mode": {"type": "string", "description": "模式: INPUT/OUTPUT/ADC/DAC/TOUCH"},
                    "function": {"type": "string", "description": "功能描述"},
                },
                "required": ["pin", "mode"],
            },
            "description": "引脚配置列表",
        },
    },
    "required": ["pin_config"],
}


def esp32_pin_check(pin_config: list[dict]) -> str:
    """
    验证 ESP32 GPIO 引脚配置是否存在冲突。

    避坑：ESP32 部分引脚有特殊功能限制（如 GPIO34-39 仅输入），
          某些引脚在启动时有默认电平要求。
    """
    # ESP32 引脚限制
    INPUT_ONLY_PINS = {34, 35, 36, 37, 38, 39}  # 仅输入
    FLASH_PINS = {6, 7, 8, 9, 10, 11}           # 连接内部 Flash
    BOOT_FAIL_PINS = {12}                         # 启动时拉高会导致电压问题
    JTAG_PINS = {12, 13, 14, 15}                 # JTAG 调试引脚
    ADC2_WIFI_CONFLICT = {0, 2, 4, 12, 13, 14, 15, 25, 26, 27}  # Wi-Fi 使用时 ADC2 不可用

    warnings = []
    errors = []
    used_pins = set()

    for cfg in pin_config:
        pin = cfg["pin"]
        mode = cfg.get("mode", "").upper()
        func = cfg.get("function", "未指定")

        if pin in used_pins:
            errors.append(f"🔴 GPIO{pin} 重复配置（{func}）")
        used_pins.add(pin)

        if pin < 0 or pin > 39:
            errors.append(f"🔴 GPIO{pin} 无效，ESP32 仅支持 GPIO0-39")
        if pin in FLASH_PINS:
            errors.append(f"🔴 GPIO{pin} 连接内部 Flash，不可用于外部 IO")
        if pin in INPUT_ONLY_PINS and "OUTPUT" in mode:
            errors.append(f"🔴 GPIO{pin} 仅支持输入模式，不能配置为 {mode}")
        if pin == 12 and "OUTPUT" in mode:
            warnings.append(f"🟡 GPIO12 启动时拉高会导致 Flash 电压异常，建议上电时保持低电平")
        if pin in ADC2_WIFI_CONFLICT and "ADC" in mode:
            warnings.append(f"🟡 GPIO{pin} 使用 ADC2，Wi-Fi 开启时 ADC2 不可用，建议改用 ADC1 引脚（GPIO32-39）")
        if pin in JTAG_PINS:
            warnings.append(f"🔵 GPIO{pin} 与 JTAG 共享，调试时可能冲突")

    return json.dumps({
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "total_pins": len(pin_config),
        "advice": "所有引脚配置正确" if not errors and not warnings else "请根据提示修正配置",
    }, ensure_ascii=False)


# ------------------------------------------------------------------
# 工具 3：ESP32 串口日志解析
# ------------------------------------------------------------------
ESP32_FLASH_LOG_PARAMS = {
    "type": "object",
    "properties": {
        "log_text": {
            "type": "string",
            "description": "ESP32 串口输出的原始日志文本",
        },
    },
    "required": ["log_text"],
}


def esp32_flash_log(log_text: str) -> str:
    """
    解析 ESP32 串口 Flash/启动日志，提取关键信息。

    避坑：日志中可能包含 Wi-Fi 密码等敏感信息，输出前脱敏。
    """
    import re

    result = {
        "chip_info": "",
        "boot_mode": "",
        "flash_size": "",
        "crystal_freq": "",
        "errors": [],
        "warnings": [],
    }

    # 提取芯片信息
    chip_match = re.search(r"chip:\s*(ESP32\S*)", log_text, re.IGNORECASE)
    if chip_match:
        result["chip_info"] = chip_match.group(1)

    # 提取启动模式
    boot_match = re.search(r"boot:(\d+x\d+)\s*\((\w+)\)", log_text, re.IGNORECASE)
    if boot_match:
        result["boot_mode"] = f"{boot_match.group(1)} ({boot_match.group(2)})"

    # 提取 Flash 大小
    flash_match = re.search(r"flash.*?size:\s*(\d+\s*\w+)", log_text, re.IGNORECASE)
    if flash_match:
        result["flash_size"] = flash_match.group(1)

    # 检测常见错误模式
    error_patterns = [
        (r"Brownout detector was triggered", "🟠 欠压复位：检查电源供电是否稳定"),
        (r"rst:0x[0-9a-f]+\s*\(POWERON_RESET\)", "🔵 上电复位（正常冷启动）"),
        (r"rst:0x[0-9a-f]+\s*\(SW_CPU_RESET\)", "🔵 软件复位"),
        (r"panic.*?(0x[0-9a-f]+)", "🔴 内核 Panic"),
        (r"Guru Meditation Error.*?(0x[0-9a-f]+)", "🔴 Guru Meditation 错误"),
        (r"LoadProhibited", "🔴 非法内存访问（空指针/野指针）"),
        (r"StoreProhibited", "🔴 非法内存写入"),
        (r"Stack canary watchpoint triggered", "🔴 栈溢出"),
        (r"wifi:.*?disconnect", "🟡 Wi-Fi 断连"),
        (r"Heap summary.*?largest free block: (\d+)", None),
    ]

    for pattern, desc in error_patterns:
        if re.search(pattern, log_text, re.IGNORECASE):
            if desc:
                if "🔴" in desc:
                    result["errors"].append(desc)
                else:
                    result["warnings"].append(desc)

    # 脱敏：移除可能的 Wi-Fi 密码
    sanitized = re.sub(r'password["\s:=]+["\']?(\S+)["\']?', 'password="***"', log_text)

    result["sanitized_log"] = sanitized[:500] + ("..." if len(sanitized) > 500 else "")
    return json.dumps(result, ensure_ascii=False)


# ------------------------------------------------------------------
# 工具 4：FreeRTOS 任务分析
# ------------------------------------------------------------------
FREERTOS_ANALYZE_PARAMS = {
    "type": "object",
    "properties": {
        "tasks": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "任务名称"},
                    "priority": {"type": "integer", "description": "任务优先级 (0-configMAX_PRIORITIES-1)"},
                    "stack_size": {"type": "integer", "description": "栈大小（字）"},
                    "core": {"type": "integer", "description": "绑定核心 (0/1/tskNO_AFFINITY)"},
                },
                "required": ["name", "priority", "stack_size"],
            },
            "description": "FreeRTOS 任务列表",
        },
    },
    "required": ["tasks"],
}


def freertos_task_analyze(tasks: list[dict]) -> str:
    """
    分析 FreeRTOS 任务配置，检测潜在问题。

    避坑：
    1. 优先级越高的任务如果不阻塞，会饿死低优先级任务；
    2. ESP32 的 configMAX_PRIORITIES 默认为 25（0-24）；
    3. IDLE 任务优先级为 0，永远不应被饿死。
    """
    issues = []
    suggestions = []

    max_priority = 24  # ESP32 默认

    for task in tasks:
        name = task["name"]
        priority = task["priority"]
        stack = task["stack_size"]

        if priority < 0 or priority > max_priority:
            issues.append(f"🔴 任务 '{name}' 优先级 {priority} 超出范围 (0-{max_priority})")
        if stack < 512:
            issues.append(f"🟠 任务 '{name}' 栈大小 {stack} 字（{stack*4} 字节）可能不足，建议至少 1024 字")
        if stack > 8192:
            suggestions.append(f"🔵 任务 '{name}' 栈 {stack} 字偏大，考虑减小以节省 DRAM")
        if priority >= max_priority - 2:
            suggestions.append(f"🟡 任务 '{name}' 优先级 {priority} 接近最大值，可能干扰系统任务")

    # 检测优先级反转风险
    priorities = {}
    for task in tasks:
        p = task["priority"]
        if p not in priorities:
            priorities[p] = []
        priorities[p].append(task["name"])

    if len(priorities) > 1:
        highest = max(priorities.keys())
        highest_tasks = priorities[highest]
        if len(highest_tasks) == 1:
            suggestions.append(
                f"🟡 任务 '{highest_tasks[0]}' 独占最高优先级 {highest}，"
                "若不主动阻塞，将饿死所有低优先级任务"
            )

    return json.dumps({
        "total_tasks": len(tasks),
        "issues": issues,
        "suggestions": suggestions,
        "healthy": len(issues) == 0,
        "advice": "所有任务配置正常" if not issues else "请根据提示修正任务配置",
    }, ensure_ascii=False)


# 导出工具注册信息
ESP32_TOOLS = [
    {
        "name": "esp32_sdk_lookup",
        "description": "查询 ESP-IDF SDK API 文档、函数签名和代码示例。用于查找 GPIO/I2C/SPI/Wi-Fi/BLE 等外设驱动的正确用法。",
        "parameters": ESP32_SDK_PARAMS,
        "func": esp32_sdk_lookup,
        "requires_approval": False,
        "max_output_length": 3000,
    },
    {
        "name": "esp32_pin_check",
        "description": "验证 ESP32 GPIO 引脚配置是否存在冲突。检查引脚是否重复、是否超出范围、是否与 Flash/JTAG 冲突。",
        "parameters": ESP32_PIN_CHECK_PARAMS,
        "func": esp32_pin_check,
        "requires_approval": False,
        "max_output_length": 2000,
    },
    {
        "name": "esp32_flash_log",
        "description": "解析 ESP32 串口启动日志，提取芯片信息、启动模式、Flash 大小，检测常见错误（Panic、栈溢出等）。",
        "parameters": ESP32_FLASH_LOG_PARAMS,
        "func": esp32_flash_log,
        "requires_approval": False,
        "max_output_length": 3000,
    },
    {
        "name": "freertos_task_analyze",
        "description": "分析 FreeRTOS 任务配置，检测优先级反转、栈溢出、资源竞争等潜在问题。",
        "parameters": FREERTOS_ANALYZE_PARAMS,
        "func": freertos_task_analyze,
        "requires_approval": False,
        "max_output_length": 2000,
    },
]