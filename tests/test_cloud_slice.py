import base64
import json
from importlib import import_module

from botocore.exceptions import ClientError

from backend.app.sbom import cyclonedx, impact
from backend.app.scanning import parse_manifest

stream = import_module("infrastructure.cloud_live.lambda.stream_handlers")


class Bucket:
    def __init__(self):
        self.objects = {}

    def put_object(self, *, Key, Body, IfNoneMatch, **_):
        assert IfNoneMatch == "*"
        if Key in self.objects:
            raise ClientError({"Error": {"Code": "PreconditionFailed"}}, "PutObject")
        self.objects[Key] = Body


def test_stream_retries_are_idempotent_and_invalid_records_are_quarantined(monkeypatch):
    storage = Bucket()
    monkeypatch.setattr(stream, "aws", lambda service: storage)
    monkeypatch.setenv("BUCKET", "test-artifacts")
    monkeypatch.setenv("SESSION_ID", "test")
    monkeypatch.setenv("EXPECTED_STREAM", "test-arn")
    row = stream.event(
        "registry",
        "npm",
        "react",
        "19.0.0",
        "19.0.0",
        {"name": "react"},
        "https://registry.npmjs.org/react/latest",
        "2026-01-01T00:00:00+00:00",
        "abcd0000-0000-0000-0000-000000000000",
    )

    def make_record(sequence, payload):
        return {
            "eventSourceARN": "test-arn",
            "eventID": "shard:" + sequence,
            "kinesis": {
                "sequenceNumber": sequence,
                "approximateArrivalTimestamp": 1767225600,
                "data": base64.b64encode(payload).decode(),
            },
        }

    valid = make_record("1", stream.encode(row))
    invalid = make_record("2", stream.encode(row | {"payload_hash": "0" * 64}))
    assert stream.consume({"Records": [valid, invalid]}, None) == {"landed": 1, "duplicate": 0, "rejected": 1}
    assert stream.consume({"Records": [valid]}, None) == {"landed": 0, "duplicate": 1, "rejected": 0}
    assert len(storage.objects) == 2
    stored = next(body for key, body in storage.objects.items() if key.startswith("events/"))
    assert json.loads(stored)["event_id"] == row["event_id"]


def test_sbom_keeps_nested_versions_and_reverse_paths_distinct():
    lock = {
        "lockfileVersion": 3,
        "packages": {
            "": {"dependencies": {"alpha": "1.0.0", "bravo": "1.0.0"}},
            "node_modules/alpha": {"version": "1.0.0", "dependencies": {"third": "1.0.0"}},
            "node_modules/alpha/node_modules/third": {"version": "1.0.0"},
            "node_modules/bravo": {"version": "1.0.0", "dependencies": {"third": "2.0.0"}},
            "node_modules/third": {"version": "2.0.0"},
        },
    }
    rows = parse_manifest("package-lock.json", json.dumps(lock).encode())
    bom = cyclonedx("test-scan", "package-lock.json", rows)
    assert bom["specVersion"] == "1.6"
    assert {"pkg:npm/third@1.0.0", "pkg:npm/third@2.0.0"} <= {row["purl"] for row in bom["components"]}
    assert impact(rows, "dep-1") == {
        "coverage": "resolved_paths",
        "reaches_application": True,
        "application_path": ["pkg:npm/alpha@1.0.0", "pkg:npm/third@1.0.0"],
        "dependents": [{"ref": "dep-0", "purl": "pkg:npm/alpha@1.0.0", "distance": 1}],
    }
    imported = parse_manifest("oss-sentinel.cdx.json", json.dumps(bom).encode())
    assert [row["relationship"] for row in imported] == ["direct", "transitive", "direct", "transitive"]
    assert impact(imported, "dep-1") == impact(rows, "dep-1")
    bom["dependencies"] = [row for row in bom["dependencies"] if row["ref"] != "dep-1"]
    incomplete = parse_manifest("bom.json", json.dumps(bom).encode())
    assert impact(incomplete, "dep-1")["coverage"] == "inventory_only"
    legacy = [{key: value for key, value in rows[0].items() if key != "requires"}]
    assert impact(legacy, "dep-0")["reaches_application"] is None


def test_groq_quota_reservation_persists_and_stops(monkeypatch, tmp_path):
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from backend.app.database import engine
    from backend.app.models import ProviderUsage
    from knowledge.quota import reserve_groq

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'quota.db'}")
    monkeypatch.setenv("GROQ_MAX_DAILY_REQUESTS", "1")
    ProviderUsage.__table__.create(engine())
    request = [{"role": "user", "content": "Check the citations"}]
    assert reserve_groq(request, 450)
    assert not reserve_groq(request, 450)
    with Session(engine()) as db:
        row = db.scalar(select(ProviderUsage))
        assert row is not None and row.requests == 1
        assert row.reserved_tokens > 450
