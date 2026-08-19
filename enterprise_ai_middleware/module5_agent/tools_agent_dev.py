"""
Agent 开发工程师 - 专属工具集。

提供工具：
1. jira_search       - 查询 Jira 缺陷/任务
2. git_diff_analyze  - 分析代码变更（Git Diff）
3. code_review_check - 执行自动化代码审查
4. ci_pipeline_status - 查询 CI/CD 流水线状态

避坑指南：
1. Jira 查询可能返回大量数据，需限制返回数量；
2. Git 操作应限制为只读（diff/log/show），禁止 commit/push；
3. CI/CD 状态查询依赖外部 API，需处理超时和异常。
"""

import json
import logging
import subprocess
import re
from typing import Any

logger = logging.getLogger(__name__)

# ------------------------------------------------------------------
# 工具 1：Jira 缺陷/任务查询
# ------------------------------------------------------------------
JIRA_SEARCH_PARAMS = {
    "type": "object",
    "properties": {
        "jql": {
            "type": "string",
            "description": "Jira JQL 查询语句，如 'project = ESP32 AND status = Open'",
        },
        "max_results": {
            "type": "integer",
            "description": "最大返回数量，默认 10",
        },
    },
    "required": ["jql"],
}


def jira_search(jql: str, max_results: int = 10) -> str:
    """
    查询 Jira 缺陷/任务。

    避坑：生产环境应接入真实的 Jira REST API。
    此处提供模拟数据 + 标准 JQL 语法校验。
    """
    # 验证 JQL 基本语法
    valid_fields = [
        "project", "assignee", "reporter", "status", "priority",
        "issuetype", "created", "updated", "resolution", "labels",
        "text", "summary", "description", "key", "fixVersion",
    ]
    tokens = re.findall(r'\w+', jql)
    unknown_fields = [t for t in tokens if t.lower() not in [f.lower() for f in valid_fields] and t not in ('=', '!=', 'AND', 'OR', 'IN', 'NOT', 'EMPTY', 'NULL', 'ORDER', 'BY', 'ASC', 'DESC')]
    if unknown_fields:
        pass  # 非标准字段可能是自定义字段，不阻止

    # 模拟 Jira 数据（生产环境替换为真实 API）
    mock_issues = [
        {
            "key": "ESP32-101",
            "summary": "Wi-Fi 连接后偶发断连，30秒后自动恢复",
            "status": "In Progress",
            "priority": "High",
            "assignee": "张工",
            "type": "Bug",
            "created": "2024-01-15",
        },
        {
            "key": "ESP32-102",
            "summary": "GPIO34 配置为输出模式导致系统复位",
            "status": "Open",
            "priority": "Critical",
            "assignee": "李工",
            "type": "Bug",
            "created": "2024-01-16",
        },
        {
            "key": "ESP32-103",
            "summary": "实现 OTA 固件升级功能",
            "status": "To Do",
            "priority": "Medium",
            "assignee": "王工",
            "type": "Task",
            "created": "2024-01-17",
        },
        {
            "key": "RK3588-201",
            "summary": "MIPI CSI 摄像头驱动帧率不稳定",
            "status": "In Review",
            "priority": "High",
            "assignee": "赵工",
            "type": "Bug",
            "created": "2024-01-18",
        },
        {
            "key": "AGENT-301",
            "summary": "Agent 审批节点超时后未正确释放资源",
            "status": "Open",
            "priority": "Medium",
            "assignee": "陈工",
            "type": "Bug",
            "created": "2024-01-19",
        },
    ]

    return json.dumps({
        "jql": jql,
        "total": len(mock_issues),
        "returned": min(len(mock_issues), max_results),
        "issues": mock_issues[:max_results],
        "note": "此为模拟数据。生产环境请配置 Jira API 连接。",
    }, ensure_ascii=False)


# ------------------------------------------------------------------
# 工具 2：Git Diff 分析
# ------------------------------------------------------------------
GIT_DIFF_PARAMS = {
    "type": "object",
    "properties": {
        "repo_path": {
            "type": "string",
            "description": "Git 仓库路径",
        },
        "base_branch": {
            "type": "string",
            "description": "基准分支，默认 main",
        },
        "target_branch": {
            "type": "string",
            "description": "目标分支，默认 HEAD",
        },
    },
    "required": ["repo_path"],
}


def git_diff_analyze(repo_path: str, base_branch: str = "main", target_branch: str = "HEAD") -> str:
    """
    分析 Git 代码变更。

    避坑：仅执行只读操作（git diff/show/log），不修改任何文件。
    """
    try:
        # git diff --stat 获取变更统计
        stat_result = subprocess.run(
            ["git", "-C", repo_path, "diff", "--stat", f"{base_branch}..{target_branch}"],
            capture_output=True, text=True, timeout=15,
        )
        # git diff 获取详细变更
        diff_result = subprocess.run(
            ["git", "-C", repo_path, "diff", f"{base_branch}..{target_branch}", "--", "*.c", "*.h", "*.py", "*.cpp"],
            capture_output=True, text=True, timeout=15,
        )

        # 分析变更统计
        stat_lines = stat_result.stdout.strip().split("\n")
        files_changed = len(stat_lines) - 1 if stat_lines else 0
        total_insertions = 0
        total_deletions = 0

        for line in stat_lines:
            if "changed" in line and "insertion" in line:
                ins = re.search(r'(\d+) insertion', line)
                dels = re.search(r'(\d+) deletion', line)
                if ins:
                    total_insertions = int(ins.group(1))
                if dels:
                    total_deletions = int(dels.group(1))
                break

        # 提取变更文件列表
        changed_files = re.findall(r'\|\s+\d+\s+[+\-]*\n\s*([^\n]+)', stat_result.stdout)
        if not changed_files:
            changed_files = [line.split("|")[0].strip() for line in stat_lines if "|" in line]

        # 截断 diff 输出
        diff_output = diff_result.stdout[:3000]
        if len(diff_result.stdout) > 3000:
            diff_output += "\n... (diff 输出已截断) ..."

        return json.dumps({
            "files_changed": files_changed,
            "insertions": total_insertions,
            "deletions": total_deletions,
            "changed_files": changed_files[:20],
            "diff_preview": diff_output,
            "base": base_branch,
            "target": target_branch,
        }, ensure_ascii=False)
    except FileNotFoundError:
        return json.dumps({"error": "Git 未安装或仓库路径无效"})
    except subprocess.TimeoutExpired:
        return json.dumps({"error": "git diff 执行超时"})
    except Exception as e:
        return json.dumps({"error": str(e)})


# ------------------------------------------------------------------
# 工具 3：自动化代码审查
# ------------------------------------------------------------------
CODE_REVIEW_PARAMS = {
    "type": "object",
    "properties": {
        "code": {
            "type": "string",
            "description": "待审查的代码片段",
        },
        "language": {
            "type": "string",
            "description": "编程语言: c/cpp/python/rust",
        },
    },
    "required": ["code", "language"],
}


def code_review_check(code: str, language: str) -> str:
    """
    自动化代码审查。检查常见问题：空指针、资源泄漏、缓冲区溢出等。

    避坑：静态分析不能替代人工审查，仅作为辅助参考。
    """
    issues = []
    suggestions = []

    if language.lower() in ("c", "cpp"):
        # 检查空指针解引用（修复：\1 反向引用不能跨 re.search 使用）
        malloc_matches = re.findall(r'(\w+)\s*=\s*malloc\(', code)
        for var_name in malloc_matches:
            null_check = re.search(r'if\s*\(\s*!' + re.escape(var_name) + r'\s*\)', code)
            if not null_check:
                issues.append(f"🟠 malloc() 后未检查 {var_name} 是否为 NULL")
                break
        # 检查指针解引用前是否检查 NULL
        ptr_matches = re.findall(r'(\w+)->', code)
        if ptr_matches:
            has_null_check = any(
                re.search(r'if\s*\(\s*' + re.escape(v) + r'\s*!=\s*NULL\)', code)
                for v in ptr_matches
            )
            if not has_null_check:
                suggestions.append("🟡 指针解引用前建议检查 NULL")

        # 检查资源泄漏
        if re.search(r'fopen\(', code) and not re.search(r'fclose\(', code):
            issues.append("🟠 fopen() 后未找到对应的 fclose()，可能导致文件句柄泄漏")
        if re.search(r'malloc\(', code) and not re.search(r'free\(', code):
            issues.append("🟠 malloc() 后未找到对应的 free()，可能导致内存泄漏")

        # 检查缓冲区溢出
        if re.search(r'strcpy\(', code):
            issues.append("🟡 使用 strcpy() 存在缓冲区溢出风险，建议改用 strncpy() 或 strlcpy()")
        if re.search(r'sprintf\(', code) and not re.search(r'snprintf\(', code):
            issues.append("🟡 使用 sprintf() 存在缓冲区溢出风险，建议改用 snprintf()")

        # 检查嵌入式特定问题
        if re.search(r'while\s*\(\s*1\s*\)', code) and not re.search(r'vTaskDelay|delay|sleep|yield', code):
            issues.append("🟠 检测到忙等待循环 (while(1))，在 FreeRTOS 中会导致看门狗复位")

        # 检查 volatile 使用
        if re.search(r'ISR|interrupt|IRQ', code, re.IGNORECASE) and not re.search(r'volatile', code):
            suggestions.append("🔵 ISR 中访问的全局变量建议声明为 volatile")

    elif language.lower() == "python":
        if re.search(r'except\s*:', code):
            issues.append("🟡 裸 except 子句会捕获所有异常，建议指定具体异常类型")
        if re.search(r'password\s*=\s*["\'].*["\']', code):
            issues.append("🔴 检测到硬编码的密码/密钥，应从环境变量或配置文件中读取")
        if re.search(r'eval\(', code):
            issues.append("🔴 使用 eval() 存在代码注入风险")
        if re.search(r'open\(.+\)\s*as', code) and not re.search(r'with\s+open\(', code):
            issues.append("🟠 文件操作建议使用 with 语句确保自动关闭")

    elif language.lower() == "rust":
        if re.search(r'\.unwrap\(\)', code):
            issues.append("🟡 使用 unwrap() 可能导致 panic，建议使用 ? 运算符或 match 处理")
        if re.search(r'unsafe\s*\{', code):
            suggestions.append("🔵 使用了 unsafe 块，请确保已充分审查安全性")

    return json.dumps({
        "language": language,
        "issue_count": len(issues),
        "issues": issues,
        "suggestions": suggestions,
        "healthy": len(issues) == 0,
        "advice": "代码审查通过" if not issues else "请根据提示修正代码问题",
    }, ensure_ascii=False)


# ------------------------------------------------------------------
# 工具 4：CI/CD 流水线状态查询
# ------------------------------------------------------------------
CI_STATUS_PARAMS = {
    "type": "object",
    "properties": {
        "pipeline_id": {
            "type": "string",
            "description": "流水线 ID 或分支名",
        },
        "project": {
            "type": "string",
            "description": "项目名称",
        },
    },
    "required": ["pipeline_id"],
}


def ci_pipeline_status(pipeline_id: str, project: str = "") -> str:
    """
    查询 CI/CD 流水线状态。

    生产环境应接入 Jenkins/GitLab CI/GitHub Actions API。
    """
    # 模拟 CI 状态数据
    mock_pipelines = {
        "main": {
            "status": "success",
            "duration": "3m 42s",
            "stages": [
                {"name": "build", "status": "success", "duration": "1m 20s"},
                {"name": "test", "status": "success", "duration": "1m 50s"},
                {"name": "lint", "status": "success", "duration": "32s"},
            ],
            "commit": "a1b2c3d",
            "branch": "main",
        },
        "feature/ota": {
            "status": "failed",
            "duration": "2m 15s",
            "stages": [
                {"name": "build", "status": "success", "duration": "1m 10s"},
                {"name": "test", "status": "failed", "duration": "1m 05s"},
                {"name": "lint", "status": "skipped", "duration": "0s"},
            ],
            "failed_tests": ["test_ota_http_timeout", "test_ota_rollback"],
            "commit": "e5f6g7h",
            "branch": "feature/ota",
        },
    }

    pipeline = mock_pipelines.get(pipeline_id)
    if pipeline:
        return json.dumps(pipeline, ensure_ascii=False)
    return json.dumps({
        "found": False,
        "pipeline_id": pipeline_id,
        "message": "未找到流水线信息。生产环境请配置 CI/CD API 连接。",
    }, ensure_ascii=False)


# 导出工具注册信息
AGENT_DEV_TOOLS = [
    {
        "name": "jira_search",
        "description": "查询 Jira 缺陷/任务管理系统，支持 JQL 查询语法。用于跟踪 Bug 修复进度、查看 Sprint 任务。",
        "parameters": JIRA_SEARCH_PARAMS,
        "func": jira_search,
        "requires_approval": False,
        "max_output_length": 3000,
    },
    {
        "name": "git_diff_analyze",
        "description": "分析 Git 代码变更，获取变更统计、文件列表和 diff 预览。仅执行只读操作，不修改代码。",
        "parameters": GIT_DIFF_PARAMS,
        "func": git_diff_analyze,
        "requires_approval": False,
        "max_output_length": 4000,
    },
    {
        "name": "code_review_check",
        "description": "自动化代码审查，检查空指针、资源泄漏、缓冲区溢出、硬编码密钥等常见问题。支持 C/C++/Python/Rust。",
        "parameters": CODE_REVIEW_PARAMS,
        "func": code_review_check,
        "requires_approval": False,
        "max_output_length": 3000,
    },
    {
        "name": "ci_pipeline_status",
        "description": "查询 CI/CD 流水线状态，查看各阶段（build/test/lint/deploy）执行结果。",
        "parameters": CI_STATUS_PARAMS,
        "func": ci_pipeline_status,
        "requires_approval": False,
        "max_output_length": 2000,
    },
]