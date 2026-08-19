import logging

import config
from storage.models import SystemConfig
from storage.pgvector_store import get_session

logger = logging.getLogger(__name__)


def refresh_runtime_config(namespace: str = "rag") -> None:
    """从数据库刷新运行参数，使多 Uvicorn Worker 无需重启即可收敛。"""
    session = get_session()
    try:
        rows = session.query(SystemConfig).filter(SystemConfig.namespace == namespace).all()
        for row in rows:
            attribute = row.config_key.upper()
            value = (row.value or {}).get("value")
            if value is not None and hasattr(config, attribute):
                setattr(config, attribute, value)
    except Exception as exc:
        logger.warning("运行配置刷新失败，继续使用进程内配置: %s", exc)
    finally:
        session.close()
