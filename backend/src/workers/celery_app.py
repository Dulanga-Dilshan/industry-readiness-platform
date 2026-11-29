"""Celery app. Exactly one `beat` process runs; it fires `ingest.tick` every minute.

The tick decides whether a scrape is due from admin settings, so the interval can change
at runtime without restarting beat (plan section 5.1).
"""

from celery import Celery

from core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "readiness",
    broker=settings.celery_broker_url,  # Redis DB 1
    include=["workers.tasks.ingest", "workers.tasks.advisor"],
)
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    broker_connection_retry_on_startup=True,
    beat_schedule={
        "ingest-tick": {"task": "ingest.tick", "schedule": 60.0},
    },
)
