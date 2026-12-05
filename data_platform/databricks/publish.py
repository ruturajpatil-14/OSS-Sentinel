"""Publish an operator-approved Databricks serving export to the application database."""

import argparse
import hashlib
import json
import math
import re
from collections import defaultdict
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from backend.app.database import engine, now, utc
from backend.app.models import IngestionRun, ModelRun, Package
from backend.app.risk import score_package
from ingestion.pipeline import add_advisories, add_github, publish, registry_snapshot
from ingestion.sources import timestamp
from knowledge.retrieval import index_evidence

MAX_BYTES = 8 * 1024 * 1024


def publish_file(path: Path, checksum: str) -> dict:
    with path.open("rb") as source:
        body = source.read(MAX_BYTES + 1)
    digest = hashlib.sha256(body).hexdigest()
    if len(body) > MAX_BYTES or digest != checksum:
        raise ValueError("Export exceeds the byte limit or its SHA-256 does not match")
    document = json.loads(body)
    run = document["mlflow_run_id"]
    rows = document["scores"]
    events = document["events"]
    if (
        document["schema_version"] != 1
        or document["feature_version"] != "cloud-v1"
        or not re.fullmatch(r"[0-9a-f]{32}", run)
        or not 1 <= len(rows) <= 500
        or not 1 <= len(events) <= 512
    ):
        raise ValueError("Unrecognized or oversized Databricks release")

    groups: dict[tuple[str, str, str], list[dict]] = defaultdict(list)
    for event in events:
        if (
            event["processing_mode"] != "live"
            or event["schema_version"] != 1
            or hashlib.sha256(event["payload"].encode()).hexdigest() != event["payload_hash"]
        ):
            raise ValueError("Event failed provenance or mode validation")
        groups[event["purl"], event["package_version"], event["correlation_id"]].append(event)

    # Apply the newest scored observation for each package. Older batches remain in the lake.
    newest = {}
    for row in rows:
        key = row["purl"], row["version"], row["correlation_id"]
        group = groups[key]
        registries = [item for item in group if item["source"] == "registry"]
        anomaly = row["anomaly"]
        if len(registries) != 1 or type(anomaly) not in {int, float} or not math.isfinite(anomaly):
            raise ValueError("Invalid scored observation")
        registry = registries[0]
        observed = timestamp(registry["observed_at"])
        if observed is None or observed > now() or not 0 <= anomaly <= 1:
            raise ValueError("Invalid observation time or anomaly value")
        order = observed, row["correlation_id"]
        if key[0] not in newest or order > newest[key[0]][0]:
            newest[key[0]] = (order, registry, group, anomaly)

    identity = str(uuid5(NAMESPACE_URL, f"oss-sentinel:databricks:{run}"))
    with Session(engine()) as db, db.begin():
        if db.get_bind().dialect.name == "postgresql":
            db.execute(text("SELECT pg_advisory_xact_lock(4120428052)"))
        previous = db.get(IngestionRun, identity)
        if previous:
            if previous.counts.get("sha256") != digest:
                raise ValueError("MLflow run was already imported with different data")
            return {"packages": previous.counts["packages"], "already_applied": True}
        count = 0
        for purl, ((observed, _batch), registry, group, anomaly) in sorted(newest.items()):
            current = db.scalar(select(Package).where(Package.purl == purl).with_for_update())
            if current and (current.mode != "public" or utc(current.observed_at) > observed):
                continue
            snapshot = registry_snapshot(
                registry["ecosystem"],
                registry["package_name"],
                json.loads(registry["payload"]),
                registry["package_version"],
            )
            if snapshot.purl != purl:
                raise ValueError("The registry did not confirm the exported package identity")
            advisory_rows = [json.loads(item["payload"]) for item in group if item["source"] == "osv"]
            coverage = [json.loads(item["payload"]) for item in group if item["source"] == "osv_observation"]
            if len(coverage) != 1 or coverage[0]["status"] != "ok":
                raise ValueError("A scored observation requires complete OSV matching")
            add_advisories(snapshot, advisory_rows)
            snapshot.status["osv"] = "ok"
            commits = [
                json.loads(item["payload"])
                for item in group
                if item["source"] == "github_commit"
                and item["repository_url"] == f"https://github.com/{snapshot.repository}"
            ]
            if commits:
                add_github(snapshot, commits)
                snapshot.status["github"] = "ok"
            package = publish(db, snapshot, observed, "public", score=False)
            score_package(db, package, float(anomaly), model_version=f"databricks:{run}")
            count += 1
        db.add(
            ModelRun(
                id=run,
                name="Databricks Isolation Forest",
                status="completed",
                metrics={"feature_version": "cloud-v1", "holdout_scores": len(rows)},
            )
        )
        db.add(
            IngestionRun(
                id=identity,
                source="databricks",
                mode="public",
                status="completed",
                counts={"packages": count, "sha256": digest},
                storage_bytes=len(body),
                elapsed_seconds=0,
                started_at=now(),
            )
        )
        indexed = index_evidence(db)
    return {"packages": count, "indexed": indexed, "already_applied": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path)
    parser.add_argument("--sha256", required=True)
    args = parser.parse_args()
    print(json.dumps(publish_file(args.export, args.sha256)))
