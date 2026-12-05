"""Send a bounded, provenance-preserving GH Archive sample through an approved live stream."""

import argparse
import hashlib
import json
import os
import re
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, uuid5

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from backend.app.database import now
from ingestion.sources import timestamp

MAX_INPUT = 1024 * 1024
MAX_RECORDS = 100
MAX_EVENT = 96 * 1024


def replay_records(file: Path, expected_hash: str) -> tuple[str, list[dict]]:
    with file.open("rb") as source:
        raw = source.read(MAX_INPUT + 1)
    digest = hashlib.sha256(raw).hexdigest()
    if len(raw) > MAX_INPUT or digest != expected_hash:
        raise ValueError("Input exceeds 1 MiB or its SHA-256 does not match")
    lines = raw.splitlines()
    if not 1 <= len(lines) <= MAX_RECORDS:
        raise ValueError("Supply between one and 100 GH Archive observations")

    batch = str(uuid5(NAMESPACE_URL, "oss-sentinel:replay:" + digest))
    records = {}
    for line in lines:
        event = json.loads(line)
        url = urlsplit(event["source_url"])
        at = timestamp(event["event_at"])
        observed = timestamp(event["observed_at"])
        identifier = event["record_id"]
        if (
            event["source"] != "gh_archive"
            or event["schema_version"] != 1
            or event["mode"] != "replay"
            or url.scheme != "https"
            or url.netloc != "data.gharchive.org"
            or not re.fullmatch(r"/\d{4}-\d{2}-\d{2}-\d{1,2}[.]json[.]gz", url.path)
            or not at
            or not observed
            or not at <= observed <= now()
            or not re.fullmatch(r"[0-9a-f]{64}", identifier)
        ):
            raise ValueError("Invalid historical evidence record")
        row = json.loads(event["payload"])
        repository = row["repo"]["name"]
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,39}/[A-Za-z0-9_.-]{1,100}", repository):
            raise ValueError("Invalid historical repository name")
        envelope = event | {
            "event_id": identifier,
            "event_type": "github_archive_event",
            "processing_mode": "replay",
            "payload_hash": hashlib.sha256(event["payload"].encode()).hexdigest(),
            "batch_id": batch,
            "correlation_id": batch,
            "event_time": at.isoformat(),
            "repository_url": f"https://github.com/{repository}",
            "provenance": {"url": event["source_url"]},
        }
        encoded = json.dumps(envelope, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode()
        if len(encoded) > MAX_EVENT:
            raise ValueError("Historical event exceeds the Kinesis record limit")
        records.setdefault(identifier, {"Data": encoded, "PartitionKey": identifier})
    if sum(len(record["Data"]) for record in records.values()) > 2 * MAX_INPUT:
        raise ValueError("Replay envelope batch exceeds 2 MiB")
    return batch, list(records.values())


def send(file: Path, checksum: str, session: str) -> dict:
    batch, records = replay_records(file, checksum)
    account = os.environ["SENTINEL_AWS_ACCOUNT"]
    if not re.fullmatch(r"[0-9]{12}", account) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,23}", session):
        raise ValueError("Specify an approved AWS account and session")
    region = "us-east-1"
    config = Config(connect_timeout=5, read_timeout=10, retries={"mode": "standard", "total_max_attempts": 1})
    storage = boto3.client("s3", region_name=region, config=config)
    stream = boto3.client("kinesis", region_name=region, config=config)
    scope = {"Bucket": f"oss-sentinel-cloud-{account}-{region}", "ExpectedBucketOwner": account}
    with storage.get_object(**scope, Key="control/launch-allowance.json")["Body"] as allowance:
        launch = json.loads(allowance.read(4096))
    deadline = timestamp(launch["delete_after"])
    if launch["id"] != session or deadline is None or now() >= deadline - timedelta(minutes=15):
        raise ValueError("Replay requires an active session with time remaining before drain")
    try:
        storage.head_object(**scope, Key="control/budget-stop.json")
    except ClientError as exc:
        if exc.response["Error"]["Code"] not in {"404", "NotFound", "NoSuchKey"}:
            raise
    else:
        raise ValueError("The project budget stop is in effect")
    receipt = f"control/replay/{session}/"
    storage.put_object(
        **scope,
        Key=receipt + "allowance.json",
        IfNoneMatch="*",
        Body=json.dumps({"batch": batch, "count": len(records), "sha256": checksum}).encode(),
        ContentType="application/json",
    )
    result = stream.put_records(
        StreamARN=f"arn:aws:kinesis:{region}:{account}:stream/oss-sentinel-cloud-{session}",
        Records=records,
    )
    failed = [
        record["Data"]
        for record, reply in zip(records, result["Records"], strict=True)
        if "ErrorCode" in reply
    ]
    if failed:
        storage.put_object(
            **scope,
            Key=f"quarantine/replay/{session}/{batch}.jsonl",
            IfNoneMatch="*",
            Body=b"\n".join(failed) + b"\n",
            ContentType="application/x-ndjson",
        )
    storage.put_object(
        **scope,
        Key=receipt + "result.json",
        IfNoneMatch="*",
        Body=json.dumps({"sent": len(records) - len(failed), "failed": len(failed)}).encode(),
        ContentType="application/json",
    )
    return {"mode": "replay", "batch": batch, "sent": len(records) - len(failed), "failed": len(failed)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--session", required=True)
    args = parser.parse_args()
    print(json.dumps(send(args.file, args.sha256, args.session)))
