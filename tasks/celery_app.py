import os
from celery import Celery

celery_app = Celery(
    "techbrain",
    broker=os.getenv("CELERY_BROKER_URL", os.getenv("REDIS_URL", "redis://localhost:6379/0")),
    backend=os.getenv("CELERY_RESULT_BACKEND", os.getenv("REDIS_URL", "redis://localhost:6379/0")),
    include=["tasks.document_tasks"],
)
celery_app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_track_started=True,
    broker_transport_options={"visibility_timeout": 3600},
    beat_schedule={
        "recover-stuck-parse-jobs": {
            "task": "tasks.document_tasks.recover_stuck_parse_jobs",
            "schedule": 300.0,
        }
    },
)
