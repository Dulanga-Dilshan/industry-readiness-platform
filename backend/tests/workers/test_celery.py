from workers.celery_app import celery_app


def test_beat_runs_one_tick_task_every_minute():
    assert celery_app.conf.beat_schedule["ingest-tick"] == {"task": "ingest.tick", "schedule": 60.0}


def test_tasks_are_registered():
    import workers.tasks.advisor  # noqa: F401
    import workers.tasks.ingest  # noqa: F401

    assert {"ingest.tick", "ingest.run", "advisor.delete_user"} <= set(celery_app.tasks)


def test_broker_is_redis_db_1():
    assert celery_app.conf.broker_url.endswith("/1")
