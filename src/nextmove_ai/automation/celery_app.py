"""Celery Beat dispatch and Redis-backed workers."""

import os
from datetime import UTC, datetime

from celery import Celery
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from nextmove_ai.storage.database import open_database

from .queue import due, run_job

app = Celery(
    "nextmove", broker=os.getenv("NEXTMOVE_REDIS_URL", "redis://127.0.0.1:6379/0")
)
app.conf.update(
    task_default_queue="nextmove",
    accept_content=["json"],
    task_serializer="json",
    task_ignore_result=True,
    task_acks_late=True,
    # A killed job is recovered through its durable, attempt-limited lease.
    task_reject_on_worker_lost=False,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    broker_transport_options={"visibility_timeout": 3600},
    task_soft_time_limit=140,
    task_time_limit=180,
    timezone="Asia/Kolkata",
    beat_schedule={"nextmove-tick": {"task": "nextmove.tick", "schedule": 60.0}},
)


@app.task(name="nextmove.tick")
def tick():
    engine = open_database(pool_timeout=5, connect_args={"connect_timeout": 5})
    try:
        with engine.begin() as connection:
            if not connection.scalar(
                text("SELECT pg_try_advisory_xact_lock(1849550013)")
            ):
                return
            for workflow, scope, slot in due(engine, datetime.now(UTC)):
                perform.delay(workflow, scope, slot)
    finally:
        engine.dispose()


@app.task(name="nextmove.perform", bind=True, max_retries=4)
def perform(self, workflow: str, scope: str, slot: str):
    engine = open_database(pool_timeout=5, connect_args={"connect_timeout": 5})
    try:
        try:
            delay = run_job(engine, workflow, scope, slot)
        except OperationalError:
            raise self.retry(countdown=30) from None
        if delay is not None:
            raise self.retry(countdown=delay)
    finally:
        engine.dispose()
