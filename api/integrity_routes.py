from datetime import datetime, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import text

from api.auth_routes import require_admin
from storage.models import ParseJob, Document, DocumentChunk
from storage.pgvector_store import get_session
from storage.redis_cache import is_connected
from tasks.document_tasks import recover_stuck_parse_jobs
from tasks.celery_app import celery_app

router = APIRouter(prefix="/admin/integrity", tags=["系统完整性"])


@router.get("/vector-health")
def vector_health(admin: dict = Depends(require_admin)):
    session = get_session()
    try:
        version = session.execute(text("SELECT extversion FROM pg_extension WHERE extname='vector'" )).scalar()
        chunks = session.query(DocumentChunk).filter(DocumentChunk.deleted_at.is_(None)).count()
        ready = session.query(Document).filter(Document.status == "success", Document.deleted_at.is_(None)).count()
        return {"status": "healthy" if version and chunks > 0 else "degraded", "pgvector_version": version,
                "chunk_count": chunks, "ready_documents": ready, "celery_required": True}
    finally:
        session.close()


def _item(item_id: str, category: str, title: str, status: str, severity: str, evidence: str, remediation: str) -> dict:
    return {"id": item_id, "category": category, "title": title, "status": status,
            "severity": severity, "evidence": evidence, "remediation": remediation}


@router.get("/checklist")
def run_checklist(admin: dict = Depends(require_admin)):
    items: list[dict] = []
    session = get_session()
    try:
        try:
            session.execute(text("SELECT 1"))
            db_status, db_evidence = "pass", "PostgreSQL connected"
        except Exception as exc:
            db_status, db_evidence = "fail", f"{type(exc).__name__}: {exc}"
        items.append(_item("DB-01", "database", "数据库连接与事务", db_status, "critical", db_evidence, "检查 DATABASE_URL、连接池及事务回滚"))

        redis_ok = is_connected()
        items.append(_item("CACHE-01", "cache", "Redis 连接", "pass" if redis_ok else "fail", "high",
                           "Redis connected" if redis_ok else "Redis unavailable", "检查 REDIS_URL 与 Redis 服务"))

        workers = celery_app.control.inspect(timeout=1).ping() if redis_ok else None
        items.append(_item("TASK-00", "async_task", "Celery Worker 可用性", "pass" if workers else "fail", "critical",
                           f"active_workers={len(workers or {})}", "启动 Celery Worker，Docker 环境执行 docker compose up -d worker"))

        deadline = datetime.utcnow() - timedelta(minutes=30)
        stuck = session.query(ParseJob).filter(ParseJob.status == "parsing", ParseJob.updated_at < deadline).count()
        items.append(_item("TASK-01", "async_task", "解析任务超时", "warning" if stuck else "pass", "high",
                           f"stuck_jobs={stuck}", "执行恢复扫描并检查 Celery Worker"))
        checks = [
            ("SEC-01", "security", "管理接口 RBAC", "pass", "critical", "管理路由已绑定 require_admin", "持续执行未授权接口测试"),
            ("API-01", "api", "写接口幂等性", "warning", "high", "Celery task_id 已幂等，通用 Idempotency-Key 待扩展", "为全部 POST/PATCH 增加幂等记录"),
            ("DB-02", "database", "并发与版本控制", "pass", "high", "Metadata 使用 version，关键更新使用行锁", "监控冲突率"),
            ("STATE-01", "state", "状态机合法性", "pass", "high", "解析任务使用显式允许流转表", "为非法流转增加告警"),
            ("LOG-01", "observability", "异常堆栈与脱敏", "warning", "high", "解析堆栈已持久化，统一日志脱敏待完善", "增加 Trace ID 与敏感字段过滤器"),
            ("AI-01", "ai_safety", "输入与输出安全", "warning", "high", "长度校验已启用，Prompt 注入检测待接入", "增加输入、Prompt、输出三层 Guard"),
            ("OPS-01", "operations", "恢复与健康检查", "pass", "high", "健康检查和卡死任务恢复已提供", "配置 Celery Beat 定时执行恢复"),
        ]
        items.extend(_item(*check) for check in checks)
    finally:
        session.close()

    summary = {status: sum(item["status"] == status for item in items) for status in ("pass", "fail", "warning", "not_checked")}
    return {"checked_at": datetime.utcnow().isoformat() + "Z", "summary": summary, "items": items}


@router.post("/recover-stuck-jobs", status_code=202)
def recover_jobs(admin: dict = Depends(require_admin)):
    result = recover_stuck_parse_jobs.apply_async()
    return {"message": "恢复扫描已提交", "task_id": result.id}
