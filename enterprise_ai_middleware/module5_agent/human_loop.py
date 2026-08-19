"""
Human-in-the-loop 人工审批模块。

避坑指南：
1. 审批节点必须具有超时机制，防止 Agent 无限等待；
2. 审批状态应持久化到 Redis/DB，防止服务重启后丢失；
3. 生产环境中审批通知应通过企业微信/钉钉/邮件发送；
4. 审批拒绝后，Agent 应告知用户拒绝原因并提供替代方案。
"""

import json
import uuid
import logging
from datetime import datetime, timedelta
from typing import Any
from dataclasses import dataclass, field
from enum import Enum

logger = logging.getLogger(__name__)


class ApprovalStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    TIMEOUT = "timeout"


@dataclass
class ApprovalRequest:
    """审批请求"""
    id: str
    tool_name: str
    tool_args: dict
    reason: str
    status: ApprovalStatus = ApprovalStatus.PENDING
    created_at: str = ""
    responded_at: str | None = None
    response_comment: str = ""

    def __post_init__(self):
        if not self.id:
            self.id = uuid.uuid4().hex[:12]
        if not self.created_at:
            self.created_at = datetime.now().isoformat()


class ApprovalManager:
    """
    审批管理器。
    存储审批请求、处理审批结果、支持超时机制。
    """

    def __init__(self):
        self._store: dict[str, ApprovalRequest] = {}
        self._timeout_minutes = 30  # 审批超时时间

    def submit(self, tool_name: str, tool_args: dict, reason: str) -> ApprovalRequest:
        """提交审批请求。"""
        request = ApprovalRequest(
            id=uuid.uuid4().hex[:12],
            tool_name=tool_name,
            tool_args=tool_args,
            reason=reason,
        )
        self._store[request.id] = request
        logger.info(
            f"审批请求已提交 [{request.id}]: 工具={tool_name}, 理由={reason}"
        )
        return request

    def approve(self, request_id: str, comment: str = "") -> ApprovalRequest:
        """审批通过。"""
        req = self._store.get(request_id)
        if not req:
            raise ValueError(f"审批请求不存在: {request_id}")
        if req.status != ApprovalStatus.PENDING:
            raise ValueError(f"审批请求已处理: {req.status}")
        req.status = ApprovalStatus.APPROVED
        req.responded_at = datetime.now().isoformat()
        req.response_comment = comment
        logger.info(f"审批通过 [{request_id}]")
        return req

    def reject(self, request_id: str, comment: str = "") -> ApprovalRequest:
        """审批拒绝。"""
        req = self._store.get(request_id)
        if not req:
            raise ValueError(f"审批请求不存在: {request_id}")
        if req.status != ApprovalStatus.PENDING:
            raise ValueError(f"审批请求已处理: {req.status}")
        req.status = ApprovalStatus.REJECTED
        req.responded_at = datetime.now().isoformat()
        req.response_comment = comment
        logger.info(f"审批拒绝 [{request_id}]: {comment}")
        return req

    def wait_for_approval(self, request_id: str, timeout_seconds: int | None = None) -> ApprovalStatus:
        """
        等待审批结果。
        生产环境应使用消息队列/WebSocket 实现异步通知，而非轮询。
        """
        import time
        timeout = timeout_seconds or self._timeout_minutes * 60
        start = time.time()
        while time.time() - start < timeout:
            req = self._store.get(request_id)
            if req and req.status != ApprovalStatus.PENDING:
                return req.status
            time.sleep(2)
        req = self._store.get(request_id)
        if req:
            req.status = ApprovalStatus.TIMEOUT
        return ApprovalStatus.TIMEOUT

    def get_pending_requests(self) -> list[ApprovalRequest]:
        """获取所有待审批的请求。"""
        return [
            r for r in self._store.values()
            if r.status == ApprovalStatus.PENDING
        ]

    def get_request(self, request_id: str) -> ApprovalRequest | None:
        """获取审批请求详情。"""
        return self._store.get(request_id)


approval_manager = ApprovalManager()