import hashlib
import json
import os
import time
from pathlib import Path

import boto3
from botocore.config import Config

from .messages import record_bytes


def client():
    return boto3.client(
        "kinesis",
        config=Config(connect_timeout=5, read_timeout=15, retries={"mode": "standard", "max_attempts": 3}),
    )


def kinesis_land(output: Path, checkpoint: Path, polls: int) -> dict:
    if not 1 <= polls <= 100:
        raise ValueError("Kinesis polls must be in 1..100")
    source = client()
    stream = os.environ["KINESIS_STREAM"]
    state = json.loads(checkpoint.read_text()) if checkpoint.exists() else {}
    output.mkdir(parents=True, exist_ok=True)
    checkpoint.parent.mkdir(parents=True, exist_ok=True)
    shards = [
        shard
        for page in source.get_paginator("list_shards").paginate(StreamName=stream)
        for shard in page["Shards"]
    ]
    count = 0
    malformed = 0
    lag_ms = 0
    for shard in shards:
        shard_id = shard["ShardId"]
        token = {
            "StreamName": stream,
            "ShardId": shard_id,
            "ShardIteratorType": "AFTER_SEQUENCE_NUMBER" if shard_id in state else "TRIM_HORIZON",
        }
        if shard_id in state:
            token["StartingSequenceNumber"] = state[shard_id]
        iterator = source.get_shard_iterator(**token)["ShardIterator"]
        for _ in range(polls):
            if not iterator:
                break
            page = source.get_records(ShardIterator=iterator, Limit=500)
            lag_ms = max(lag_ms, page.get("MillisBehindLatest", 0))
            iterator = page.get("NextShardIterator")
            pending = page.get("Records", [])
            if not pending:
                break
            records = []
            for item in pending:
                try:
                    records.append(record_bytes(item["Data"].decode()))
                except (ValueError, UnicodeError):
                    with (output / "kinesis-dead-letter.jsonl.invalid").open("a", encoding="utf-8") as dead:
                        dead.write(json.dumps({"shard": shard_id, "sequence": item["SequenceNumber"]}) + "\n")
                    malformed += 1
            first, last = pending[0]["SequenceNumber"], pending[-1]["SequenceNumber"]
            identity = hashlib.sha256(f"{stream}:{shard_id}:{first}:{last}".encode()).hexdigest()
            target = output / f"kinesis-{identity}.jsonl"
            tmp = target.with_suffix(".tmp")
            tmp.write_bytes(b"\n".join(records) + (b"\n" if records else b""))
            tmp.replace(target)
            state[shard_id] = pending[-1]["SequenceNumber"]
            pending_checkpoint = checkpoint.with_suffix(".tmp")
            pending_checkpoint.write_text(json.dumps(state))
            pending_checkpoint.replace(checkpoint)
            count += len(records)
            time.sleep(0.25)
    return {"records": count, "malformed": malformed, "max_lag_ms": lag_ms}
