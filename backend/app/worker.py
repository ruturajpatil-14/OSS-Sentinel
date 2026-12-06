import json
import logging
import os
import time
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from agents.workflow import investigate
from ingestion.pipeline import advisory_evidence, store_evidence
from ingestion.sources import SourceError, Sources
from knowledge.retrieval import index_evidence

from .database import engine, now
from .models import Investigation, Job, Package, Scan, ServiceHeartbeat, uuid
from .rate_limit import prune_expired, shared_enabled
from .risk import score_package
from .scanning import assess, permits_advisory_lookup

LOGGER = logging.getLogger("sentinel.worker")
MAX_ATTEMPTS = 3


class StaleLease(Exception):
    pass


def pulse(db: Session) -> None:
    stamp = now()
    insert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    statement = insert(ServiceHeartbeat).values(name="worker", updated_at=stamp)
    db.execute(
        statement.on_conflict_do_update(
            index_elements=[ServiceHeartbeat.name],
            set_={"updated_at": statement.excluded.updated_at},
            where=ServiceHeartbeat.updated_at < stamp - timedelta(seconds=5),
        )
    )


def job_target(db: Session, job: Job):
    cls = Scan if job.kind == "scan" else Investigation
    return db.scalar(select(cls).where(cls.id == job.target).with_for_update())


def claim() -> tuple[str, str] | None:
    with Session(engine()) as db, db.begin():
        job = db.scalar(
            select(Job)
            .where(Job.status.in_(["queued", "running"]), Job.available_at <= now())
            .order_by(Job.available_at)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if job is None:
            pulse(db)
            return None
        target = job_target(db, job)
        if target is None or target.status == "cancelled":
            job.status = "cancelled"
            pulse(db)
            return None
        if job.attempts >= MAX_ATTEMPTS:
            target.status = "failed"
            job.status = "failed"
            job.payload = {}
            pulse(db)
            return None
        job.attempts += 1
        job.lease = uuid()
        job.status = "running"
        job.available_at = now() + timedelta(minutes=15)
        target.status = "running"
        if isinstance(target, Investigation):
            target.updated_at = now()
        pulse(db)
        return job.id, job.lease


def locked_job(db: Session, identifier: str, lease: str) -> Job:
    job = db.scalar(select(Job).where(Job.id == identifier).with_for_update())
    if not job or job.status != "running" or job.lease != lease:
        raise StaleLease()
    return job


def refresh_investigation_evidence(db: Session, package_id: str, identifier: str, lease: str) -> str:
    package = db.get(Package, package_id)
    if package is None or package.mode != "public":
        return "Used the stored evidence for this package."
    ecosystem, name, version = package.ecosystem, package.name, package.version
    db.rollback()
    observed = now()
    try:
        with Sources() as sources:
            advisories = sources.osv(ecosystem, name, version)
    except (SourceError, ValueError):
        return "OSV refresh was unavailable. Used the stored evidence."
    ids, evidence = advisory_evidence(ecosystem, name, version, advisories)

    with db.begin():
        locked_job(db, identifier, lease)
        current = db.scalar(select(Package).where(Package.id == package_id).with_for_update())
        if current is None or current.mode != "public" or current.version != version:
            return "The monitored package version changed during the refresh."
        if current.observed_at.replace(tzinfo=observed.tzinfo) > observed:
            return "A more recent package observation was already available."
        current.advisory_ids = sorted(ids)
        current.source_status = current.source_status | {"osv": "ok"}
        store_evidence(db, current, evidence, observed)
        score_package(db, current)
        index_evidence(db, package_id=package_id)
    return "Refreshed public OSV evidence for the monitored version."


def run_once(*, external_scan: bool = True) -> bool:
    item = claim()
    if not item:
        return False
    identifier, lease = item
    start = time.monotonic()

    def on_step(name: str, summary: str) -> None:
        with Session(engine()) as db, db.begin():
            job = locked_job(db, identifier, lease)
            target = job_target(db, job)
            if not isinstance(target, Investigation) or target.status == "cancelled":
                raise StaleLease()
            if not any(step["name"] == name for step in target.steps):
                target.steps = [*target.steps, {"name": name, "summary": summary, "date": now().isoformat()}]
            target.updated_at = now()
            pulse(db)

    try:
        with Session(engine()) as db:
            job = db.get(Job, identifier)
            if not job:
                return False
            target_id, job_kind, payload = job.target, job.kind, job.payload
            if job_kind == "scan":
                with Sources() as sources:
                    result = assess(
                        db,
                        payload["dependencies"],
                        sources,
                        query_external=external_scan
                        and permits_advisory_lookup(payload.get("advisory_lookup")),
                    )
            else:
                target = db.get(Investigation, target_id)
                if target is None:
                    raise StaleLease()
                if payload.get("refresh_evidence") is True:
                    summary = refresh_investigation_evidence(db, target.package_id, identifier, lease)
                    on_step("refresh", summary)
                result = investigate(db, target, on_step, identifier)
        with Session(engine()) as db, db.begin():
            job = locked_job(db, identifier, lease)
            target = job_target(db, job)
            if target is None or target.status == "cancelled":
                raise StaleLease()
            if isinstance(target, Scan):
                target.results = result
                target.status = "complete"
            else:
                target.report = result
                target.status = "review"
                target.updated_at = now()
            job.status = "complete"
            job.payload = {}
            pulse(db)
        LOGGER.info(
            json.dumps(
                {
                    "event": "job_complete",
                    "job_id": identifier,
                    "kind": job_kind,
                    "seconds": round(time.monotonic() - start, 3),
                }
            )
        )
    except StaleLease:
        return True
    except Exception as exc:
        LOGGER.error(
            json.dumps({"event": "job_failed", "job_id": identifier, "error_type": type(exc).__name__})
        )
        try:
            with Session(engine()) as db, db.begin():
                job = locked_job(db, identifier, lease)
                target = job_target(db, job)
                if target and target.status != "cancelled":
                    status = "failed" if job.attempts >= MAX_ATTEMPTS else "queued"
                    target.status = status
                    job.status = status
                    job.available_at = now() + timedelta(seconds=2**job.attempts)
                    if status == "failed":
                        job.payload = {}
        except StaleLease:
            pass
    return True


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    idle_seconds = min(60, max(1, int(os.getenv("SENTINEL_WORKER_IDLE_SECONDS", "2"))))
    next_prune = 0.0
    while True:
        if shared_enabled() and time.monotonic() >= next_prune:
            prune_expired()
            next_prune = time.monotonic() + 60
        if not run_once():
            time.sleep(idle_seconds)


if __name__ == "__main__":
    main()
