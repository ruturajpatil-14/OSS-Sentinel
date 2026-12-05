import os

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.app.database import engine_for
from knowledge.retrieval import search


@pytest.mark.integration
def test_postgresql_vector_retrieval():
    url = os.getenv("SENTINEL_TEST_POSTGRES")
    if not url:
        pytest.skip("Set SENTINEL_TEST_POSTGRES to a migrated fixture database")
    with Session(engine_for(url)) as db:
        assert db.scalar(text("SELECT extversion FROM pg_extension WHERE extname = 'vector'"))
        assert db.scalar(text("SELECT count(*) FROM evidence_chunks")) > 0
        assert search(db, "synthetic advisory demonstration")


@pytest.mark.integration
def test_durable_langgraph_checkpoint(monkeypatch):
    from sqlalchemy import select

    from agents.checkpoints import initialize
    from agents.workflow import investigate
    from backend.app.models import Investigation, uuid

    url = os.getenv("SENTINEL_TEST_POSTGRES")
    if not url:
        pytest.skip("Set SENTINEL_TEST_POSTGRES to a migrated fixture database")
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("GRAPH_CHECKPOINTS", "true")
    initialize()
    thread = uuid()
    with Session(engine_for(url)) as db:
        target = db.scalar(select(Investigation).limit(1))
        assert target is not None
        steps = []
        first = investigate(db, target, lambda name, _description: steps.append(name), thread)
        assert steps == ["research", "risk", "report", "validation"]
    with Session(engine_for(url)) as db:
        target = db.scalar(select(Investigation).limit(1))
        assert target is not None
        same = investigate(
            db, target, lambda *_: pytest.fail("completed graph should recover without replay"), thread
        )
    assert same == first


@pytest.mark.integration
def test_shared_rate_limit_and_worker_leases(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from datetime import timedelta

    from sqlalchemy import select

    from backend.app.database import now
    from backend.app.models import Job
    from backend.app.rate_limit import shared_permitted
    from backend.app.worker import StaleLease, claim, locked_job

    url = os.getenv("SENTINEL_TEST_POSTGRES")
    if not url:
        pytest.skip("Set SENTINEL_TEST_POSTGRES to a migrated fixture database")
    monkeypatch.setenv("DATABASE_URL", url)
    host = "test-" + __import__("uuid").uuid4().hex
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: shared_permitted(host, "auth", 4), range(12)))
    assert sum(results) == 4

    # Operate on a newly enqueued scan so this test does not alter an existing user investigation.
    from backend.app.models import Scan, User, uuid

    with Session(engine_for(url)) as db, db.begin():
        user = User(email=f"{uuid()}@test.invalid", password="unused-fixture")
        db.add(user)
        db.flush()
        scan = Scan(user_id=user.id, filename="lease-test.json", status="queued", results=None)
        db.add(scan)
        db.flush()
        job = Job(kind="scan", target=scan.id, available_at=now() - timedelta(days=1))
        db.add(job)
        db.flush()
        identifier, user_id, scan_id = job.id, user.id, scan.id
    first = claim()
    assert first and first[0] == identifier
    try:
        with Session(engine_for(url)) as db, db.begin():
            db.get(Job, identifier).available_at = now() - timedelta(days=1)
        second = claim()
        assert second and second[0] == identifier and second[1] != first[1]
        with Session(engine_for(url)) as db, pytest.raises(StaleLease):
            locked_job(db, identifier, first[1])
        with Session(engine_for(url)) as db:
            assert db.scalar(select(Job.attempts).where(Job.id == identifier)) == 2
    finally:
        with Session(engine_for(url)) as db, db.begin():
            db.delete(db.get(Job, identifier))
            db.delete(db.get(Scan, scan_id))
            db.flush()
            db.delete(db.get(User, user_id))
