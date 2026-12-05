from datetime import datetime, timezone

import boto3
from botocore.stub import Stubber

from data_platform.kinesis import kinesis_land


def test_kinesis_landing_checkpoints_and_quarantines(monkeypatch, tmp_path):
    fake = boto3.client(
        "kinesis", region_name="us-east-1", aws_access_key_id="test", aws_secret_access_key="test"
    )
    monkeypatch.setenv("KINESIS_STREAM", "sentinel-fixture")
    monkeypatch.setattr("data_platform.kinesis.client", lambda: fake)
    monkeypatch.setattr("data_platform.kinesis.time.sleep", lambda _: None)
    shard_id = "shardId-000000000000"
    stream = {"StreamName": "sentinel-fixture"}
    shards = {
        "Shards": [
            {
                "ShardId": shard_id,
                "HashKeyRange": {"StartingHashKey": "0", "EndingHashKey": "5"},
                "SequenceNumberRange": {"StartingSequenceNumber": "100"},
            }
        ],
    }
    arrival = datetime.now(timezone.utc)
    with Stubber(fake) as calls:
        calls.add_response("list_shards", shards, stream)
        calls.add_response(
            "get_shard_iterator",
            {"ShardIterator": "first"},
            {
                **stream,
                "ShardId": shard_id,
                "ShardIteratorType": "TRIM_HORIZON",
            },
        )
        calls.add_response(
            "get_records",
            {
                "Records": [
                    {
                        "SequenceNumber": "100",
                        "ApproximateArrivalTimestamp": arrival,
                        "Data": b'{"record_id":"fixture"}',
                        "PartitionKey": "a",
                    },
                    {
                        "SequenceNumber": "101",
                        "ApproximateArrivalTimestamp": arrival,
                        "Data": b"not-json",
                        "PartitionKey": "b",
                    },
                ],
                "NextShardIterator": "second",
                "MillisBehindLatest": 23,
            },
            {"ShardIterator": "first", "Limit": 500},
        )
        calls.add_response("list_shards", shards, stream)
        calls.add_response(
            "get_shard_iterator",
            {"ShardIterator": "resume"},
            {
                **stream,
                "ShardId": shard_id,
                "ShardIteratorType": "AFTER_SEQUENCE_NUMBER",
                "StartingSequenceNumber": "101",
            },
        )
        calls.add_response(
            "get_records",
            {"Records": [], "MillisBehindLatest": 0},
            {
                "ShardIterator": "resume",
                "Limit": 500,
            },
        )
        output, checkpoint = tmp_path / "output", tmp_path / "checkpoint.json"
        assert kinesis_land(output, checkpoint, 1) == {"records": 1, "malformed": 1, "max_lag_ms": 23}
        assert kinesis_land(output, checkpoint, 1)["records"] == 0
        assert [file.read_text() for file in output.glob("*.jsonl")] == ['{"record_id":"fixture"}\n']
        assert "101" in (output / "kinesis-dead-letter.jsonl.invalid").read_text()
        calls.assert_no_pending_responses()
