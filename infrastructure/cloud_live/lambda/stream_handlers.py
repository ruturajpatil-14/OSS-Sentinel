"""Scheduled registry polling and a durable Lambda sink for the live stream."""

import base64
import binascii
import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

UTC = timezone.utc
MAX_RESPONSE = 2 * 1024 * 1024
MAX_EVENT = 96 * 1024
HEX = re.compile(r"[0-9a-f]{64}")
NPM = re.compile(r"(?:@[a-z0-9][a-z0-9._-]{0,63}/)?[a-z0-9][a-z0-9._-]{0,63}")
PYPI = re.compile(r"[a-z0-9][a-z0-9.-]{0,63}")
ADVISORY = re.compile(r"[A-Z0-9][A-Za-z0-9_.-]{0,95}")
GITHUB = {
    ("npm", "express"): "expressjs/express",
    ("npm", "react"): "facebook/react",
    ("PyPI", "flask"): "pallets/flask",
    ("PyPI", "requests"): "psf/requests",
}
COMMIT = re.compile(r"[0-9a-f]{40}")
STOP_KEY = "control/budget-stop.json"
AWS_CONFIG = Config(connect_timeout=3, read_timeout=8, retries={"mode": "standard", "total_max_attempts": 3})


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


def encode(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode()


def sha(body):
    return hashlib.sha256(body).hexdigest()


def stamp(value):
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() is None:
        raise ValueError("Missing timezone")
    return parsed.astimezone(UTC)


def download(url, body=None):
    request = Request(
        url, data=body, headers={"User-Agent": "oss-sentinel-live", "Content-Type": "application/json"}
    )
    with build_opener(NoRedirect()).open(request, timeout=6) as response:
        data = response.read(MAX_RESPONSE + 1)
    if len(data) > MAX_RESPONSE:
        raise ValueError("Source response exceeds the public data limit")
    return json.loads(data)


def event(source, ecosystem, name, version, key, payload, url, observed, correlation, event_time=None):
    body = encode(payload)
    purl = f"pkg:{ecosystem.lower()}/{quote(name, safe='/')}"
    payload_hash = sha(body)
    identifier = sha(encode([source, purl, version, key, payload_hash]))
    return {
        "schema_version": 1,
        "event_id": identifier,
        "record_id": identifier,
        "source": source,
        "ecosystem": ecosystem,
        "package_name": name,
        "package_version": version,
        "repository_url": f"https://github.com/{repo}" if (repo := GITHUB.get((ecosystem, name))) else None,
        "event_type": source,
        "event_time": event_time,
        "event_at": event_time,
        "observed_at": observed,
        "ingested_at": None,
        "processing_mode": "live",
        "mode": "public",
        "correlation_id": correlation,
        "batch_id": correlation,
        "selected_version": version,
        "entity_key": name if source == "registry" else key,
        "purl": purl,
        "payload": body.decode(),
        "payload_hash": payload_hash,
        "provenance": {"url": url},
        "source_url": url,
    }


def collect_package(ecosystem, name, observed, correlation):
    if ecosystem == "npm" and NPM.fullmatch(name):
        url = f"https://registry.npmjs.org/{quote(name, safe='@')}/latest"
        selected = download(url)
        version = selected["version"]
        if selected["name"] != name:
            raise ValueError("Registry identity mismatch")
        raw = {
            "name": name,
            "repository": selected.get("repository"),
            "dist-tags": {"latest": version},
            "versions": {version: selected},
        }
        published = None
    elif ecosystem == "PyPI" and PYPI.fullmatch(name):
        url = f"https://pypi.org/pypi/{name}/json"
        selected = download(url)
        version = selected["info"]["version"]
        if re.sub(r"[-_.]+", "-", selected["info"]["name"]).lower() != name:
            raise ValueError("Registry identity mismatch")
        uploads = [
            row["upload_time_iso_8601"] for row in selected.get("urls", []) if row.get("upload_time_iso_8601")
        ]
        published = min(uploads, default=None)
        raw = {
            "info": selected["info"],
            "releases": {version: [{"upload_time_iso_8601": published}] if published else []},
        }
    else:
        raise ValueError("Unsupported watchlist entry")
    if not isinstance(version, str) or not 1 <= len(version) <= 100:
        raise ValueError("Invalid registry version")
    base = [event("registry", ecosystem, name, version, version, raw, url, observed, correlation, published)]
    try:
        reply = download(
            "https://api.osv.dev/v1/query",
            encode({"package": {"ecosystem": ecosystem, "name": name}, "version": version}),
        )
        advisories = reply.get("vulns", [])
        if not isinstance(advisories, list):
            raise ValueError("Invalid advisory response")
        # Coverage is recorded separately. A truncated response cannot imply a clean version.
        status = "partial" if len(advisories) > 5 or reply.get("next_page_token") else "ok"
        identifiers = []
        for item in advisories[:5]:
            key = item.get("id", "")
            if not ADVISORY.fullmatch(key):
                status = "partial"
                continue
            advisory = event(
                "osv",
                ecosystem,
                name,
                version,
                key,
                item,
                f"https://osv.dev/vulnerability/{key}",
                observed,
                correlation,
                item.get("published"),
            )
            if len(encode(advisory)) > MAX_EVENT:
                status = "partial"
                continue
            identifiers.append(key)
            base.append(advisory)
    except (HTTPError, URLError, TimeoutError, ValueError, TypeError, AttributeError):
        status, identifiers = "unavailable", []
    base.append(
        event(
            "osv_observation",
            ecosystem,
            name,
            version,
            version,
            {"status": status, "advisory_ids": identifiers, "version": version},
            "https://osv.dev/",
            observed,
            correlation,
        )
    )
    if repo := GITHUB.get((ecosystem, name)):
        github_status = "unavailable"
        github = []
        try:
            reply = download(f"https://api.github.com/repos/{repo}/commits?per_page=5")
            if not isinstance(reply, list):
                raise ValueError("Invalid commit listing")
            for item in reply[:5]:
                key = item.get("sha", "")
                if COMMIT.fullmatch(key):
                    committed = item.get("commit", {}).get("committer", {}).get("date")
                    github.append(
                        event(
                            "github_commit",
                            ecosystem,
                            name,
                            version,
                            key,
                            item,
                            f"https://github.com/{repo}/commit/{key}",
                            observed,
                            correlation,
                            committed,
                        )
                    )
            if len(github) == len(reply[:5]):
                github_status = "ok"
                base.extend(github)
        except (HTTPError, URLError, TimeoutError, ValueError, TypeError, AttributeError):
            print(json.dumps({"event": "collection_failure", "source": "github", "ecosystem": ecosystem}))
        base.append(
            event(
                "github_observation",
                ecosystem,
                name,
                version,
                version,
                {"status": github_status},
                f"https://github.com/{repo}",
                observed,
                correlation,
            )
        )
    return base


def aws(service):
    return boto3.client(service, config=AWS_CONFIG)


def budget_stop(storage):
    try:
        head = storage.head_object(Bucket=os.environ["BUCKET"], Key=STOP_KEY)
        return head["LastModified"]
    except ClientError as exc:
        if exc.response["Error"]["Code"] in {"404", "NoSuchKey", "NotFound"}:
            return None
        raise


def immutable(storage, key, body, *, content_type="application/json"):
    try:
        storage.put_object(
            Bucket=os.environ["BUCKET"],
            Key=key,
            Body=body,
            ContentType=content_type,
            IfNoneMatch="*",
        )
        return True
    except ClientError as exc:
        if exc.response["Error"]["Code"] in {"PreconditionFailed", "412"}:
            return False
        raise


def produce(trigger, context):
    now = datetime.now(UTC)
    if now >= stamp(os.environ["COLLECT_UNTIL"]):
        return {"status": "expired"}
    tick = trigger.get("id", "")
    if not re.fullmatch(r"[0-9a-f-]{36}", tick) or trigger.get("source") != "aws.events":
        raise ValueError("A scheduled EventBridge event is required")
    storage = aws("s3")
    if budget_stop(storage) is not None:
        return {"status": "budget_stop"}
    if not immutable(
        storage, f"control/ticks/{os.environ['SESSION_ID']}/{tick}.json", encode({"at": now.isoformat()})
    ):
        return {"status": "duplicate"}
    messages = []
    for ecosystem, name in json.loads(os.environ["WATCHLIST"]):
        if context.get_remaining_time_in_millis() < 16_000:
            break
        try:
            rows = collect_package(ecosystem, name, now.isoformat(), tick)
            encoded = [encode(row) for row in rows]
            if any(len(body) > MAX_EVENT for body in encoded):
                raise ValueError("Package batch exceeds the event limit")
            partition = sha(rows[0]["purl"].encode())
            messages.extend({"PartitionKey": partition, "Data": body} for body in encoded)
        except (HTTPError, URLError, TimeoutError, ValueError, KeyError, TypeError) as exc:
            print(
                json.dumps(
                    {"event": "collection_failure", "ecosystem": ecosystem, "error": type(exc).__name__}
                )
            )
    if (
        not messages
        or budget_stop(storage) is not None
        or datetime.now(UTC) >= stamp(os.environ["COLLECT_UNTIL"])
    ):
        return {"status": "no_publish"}
    intent = f"control/publishes/{os.environ['SESSION_ID']}/{tick}"
    immutable(storage, f"{intent}.intent", encode({"count": len(messages)}))
    stream = aws("kinesis")
    attempted = len(messages)
    for _ in range(3):
        response = stream.put_records(StreamName=os.environ["STREAM"], Records=messages)
        messages = [
            row for row, outcome in zip(messages, response["Records"], strict=True) if "ErrorCode" in outcome
        ]
        if not messages:
            break
        time.sleep(0.25)
    immutable(
        storage, f"{intent}.result", encode({"published": attempted - len(messages), "failed": len(messages)})
    )
    if messages:
        immutable(
            storage,
            f"quarantine/publish/{os.environ['SESSION_ID']}/{tick}.jsonl",
            b"\n".join(row["Data"] for row in messages) + b"\n",
            content_type="application/x-ndjson",
        )
    print(
        json.dumps(
            {"event": "publish_batch", "published": attempted - len(messages), "failed": len(messages)}
        )
    )
    return {"published": attempted - len(messages), "failed": len(messages)}


def validate_record(data):
    if len(data) > MAX_EVENT:
        raise ValueError("Observation too large")
    row = json.loads(data)
    if (
        row["schema_version"] != 1
        or row["processing_mode"] not in {"live", "replay"}
        or (row["processing_mode"], row["mode"]) not in {("live", "public"), ("replay", "replay")}
        or row["event_id"] != row["record_id"]
        or not HEX.fullmatch(row["event_id"])
        or sha(row["payload"].encode()) != row["payload_hash"]
        or not re.fullmatch(r"[0-9a-f-]{36}", row["batch_id"])
    ):
        raise ValueError("Invalid event envelope")
    stamp(row["observed_at"])
    return row


def consume(trigger, _context):
    storage = aws("s3")
    written = duplicate = rejected = 0
    for record in trigger["Records"]:
        if record["eventSourceARN"] != os.environ["EXPECTED_STREAM"]:
            raise ValueError("Unexpected stream ARN")
        stream = record["kinesis"]
        sequence = stream["sequenceNumber"]
        delivery = sha(encode([record["eventSourceARN"], record["eventID"]]))
        try:
            row = validate_record(base64.b64decode(stream["data"], validate=True))
        except (ValueError, KeyError, AttributeError, TypeError, binascii.Error):
            immutable(storage, f"quarantine/stream/{delivery}.json", encode(record))
            rejected += 1
            continue
        row["ingested_at"] = datetime.fromtimestamp(stream["approximateArrivalTimestamp"], UTC).isoformat()
        row["kinesis_sequence"] = sequence
        kind = row["processing_mode"]
        # Keep each successful polling batch reconstructible while collapsing delivery retries.
        identifier = sha(encode([row["event_id"], row["batch_id"]]))
        key = f"events/{os.environ['SESSION_ID']}/{kind}/{identifier}.jsonl"
        if immutable(storage, key, encode(row) + b"\n", content_type="application/x-ndjson"):
            written += 1
        else:
            duplicate += 1
    print(
        json.dumps({"event": "stream_batch", "landed": written, "duplicate": duplicate, "rejected": rejected})
    )
    return {"landed": written, "duplicate": duplicate, "rejected": rejected}


def expire(trigger, _context):
    storage = aws("s3")
    now = datetime.now(UTC)
    if "Records" in trigger:
        immutable(storage, STOP_KEY, encode({"reason": "gross_budget_threshold", "at": now.isoformat()}))
    stopped_at = budget_stop(storage)
    scheduled_deadline = stamp(os.environ["DELETE_AFTER"])
    budget_deadline = stopped_at.timestamp() + 900 if stopped_at else float("inf")
    if now < scheduled_deadline and now.timestamp() < budget_deadline:
        return {"status": "awaiting_deadline"}
    stream = aws("kinesis")
    try:
        stream.delete_stream(StreamName=os.environ["STREAM"])
    except ClientError as exc:
        if exc.response["Error"]["Code"] not in {"ResourceNotFoundException", "ResourceInUseException"}:
            raise
        if exc.response["Error"]["Code"] == "ResourceInUseException":
            return {"status": "retrying"}
    print(json.dumps({"event": "stream_expiry_requested", "at": now.isoformat()}))
    return {"status": "deletion_requested"}
