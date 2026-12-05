import argparse
import json
import os
import time
from datetime import datetime
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from pyspark.sql import functions as f
from sqlalchemy.orm import Session

from backend.app.database import engine, now
from backend.app.models import IngestionRun, ServiceHeartbeat
from data_platform.lake import RAW, build, normalized, spark_session, write_once

from .kinesis import client as kinesis_client
from .kinesis import kinesis_land
from .messages import record_bytes

TOPIC = "sentinel-observations"


def send(path: Path, replay: bool, destination: str) -> dict:
    failures = []
    if destination == "kafka":
        from confluent_kafka import Producer

        sender = Producer(
            {
                "bootstrap.servers": os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:19092"),
                "enable.idempotence": True,
                "message.timeout.ms": 15000,
            }
        )

        def deliver(value: bytes, key: str):
            def on_delivery(error, _message):
                if error:
                    failures.append(key)

            while True:
                try:
                    sender.produce(TOPIC, key=key, value=value, on_delivery=on_delivery)
                    return
                except BufferError:
                    sender.poll(0.1)
    else:
        kinesis = kinesis_client()
        stream = os.environ["KINESIS_STREAM"]

        def deliver(value: bytes, key: str):
            kinesis.put_record(StreamName=stream, Data=value, PartitionKey=key)

    count = 0
    skipped = []
    with path.open(encoding="utf-8") as stream_file:
        for index, line in enumerate(stream_file, 1):
            try:
                raw = record_bytes(line, replay)
            except ValueError:
                skipped.append(index)
                continue
            deliver(raw, json.loads(raw)["record_id"])
            count += 1
    if destination == "kafka" and sender.flush(20):
        raise RuntimeError("Kafka delivery timed out before all observations were acknowledged")
    if failures:
        raise RuntimeError(f"Kafka did not acknowledge {len(failures)} observations")
    return {"published": count, "skipped_line_numbers": skipped, "mode": "replay" if replay else "source"}


def consume(
    lake: str, checkpoints: str, *, once: bool, refresh_features: bool, score_version: str | None = None
) -> None:
    spark = spark_session()
    stream = (
        spark.readStream.format("kafka")
        .option("kafka.bootstrap.servers", os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:19092"))
        .option("subscribe", TOPIC)
        .option("startingOffsets", "earliest")
        .option("maxOffsetsPerTrigger", 10000)
        .option("failOnDataLoss", "true")
        .load()
    )
    parsed = stream.select(f.from_json(f.col("value").cast("string"), RAW).alias("record")).select("record.*")

    def merge(batch, batch_id):
        batch.persist()
        try:
            total = batch.count()
            if not total:
                return
            started = now()
            dry_start = time.monotonic()
            clean = normalized(batch, lake + "/bronze/stream_quarantine")
            write_once(clean, lake + "/bronze/observations", ["record_id", "mode"])
            quantities = (
                clean.groupBy("mode")
                .agg(
                    f.count("*").alias("records"),
                    f.sum(f.length(f.encode("payload", "UTF-8"))).alias("bytes"),
                )
                .collect()
            )
            if refresh_features and quantities:
                stamp = clean.select(
                    f.date_format(f.max("observed_at"), "yyyy-MM-dd'T'HH:mm:ss.SSSSSS'Z'").alias("stamp"),
                ).first()["stamp"]
                cutoff = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
                build(spark, "", lake, cutoff, ingest_bronze=False)
                if score_version and any(row.mode == "public" for row in quantities):
                    from ml_engine.training import MODEL, feature_frame, score, setup_tracking

                    setup_tracking()
                    rows, _ = feature_frame(spark, lake, "public", 50_000, cutoff=cutoff)
                    if not rows.empty:
                        print(
                            json.dumps(
                                {
                                    "event": "stream_score",
                                    "batch_id": batch_id,
                                    **score(rows, MODEL, score_version, "public"),
                                }
                            ),
                            flush=True,
                        )
            with Session(engine()) as db, db.begin():
                db.merge(ServiceHeartbeat(name="streaming", updated_at=now()))
                for row in quantities:
                    run_id = str(uuid5(NAMESPACE_URL, f"{lake}:{checkpoints}:{batch_id}:{row.mode}"))
                    db.merge(
                        IngestionRun(
                            id=run_id,
                            source="kafka",
                            mode=row.mode,
                            status="complete",
                            counts={"observations": row.records},
                            storage_bytes=row.bytes,
                            elapsed_seconds=round(time.monotonic() - dry_start, 3),
                            started_at=started,
                        )
                    )
            print(
                json.dumps({"event": "stream_batch", "batch_id": batch_id, "input_rows": total}), flush=True
            )
        finally:
            batch.unpersist()

    query = (
        parsed.writeStream.option("checkpointLocation", checkpoints)
        .foreachBatch(merge)
        .trigger(availableNow=True)
        if once
        else parsed.writeStream.option("checkpointLocation", checkpoints)
        .foreachBatch(merge)
        .trigger(processingTime="30 seconds")
    )
    running = query.start()
    last_reported = None
    try:
        while running.isActive:
            running.awaitTermination(5)
            progress = running.lastProgress
            if progress and progress["numInputRows"] and progress["batchId"] != last_reported:
                last_reported = progress["batchId"]
                source = progress["sources"][0]
                print(
                    json.dumps(
                        {
                            "event": "stream_progress",
                            "rows": progress["numInputRows"],
                            "offsets": source["endOffset"],
                            "lag": source.get("metrics", {}),
                        }
                    ),
                    flush=True,
                )
    finally:
        if running.isActive:
            running.stop()
        spark.stop()


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="action", required=True)
    send_cmd = sub.add_parser("publish")
    send_cmd.add_argument("path", type=Path)
    send_cmd.add_argument("--replay", action="store_true")
    send_cmd.add_argument("--destination", choices=["kafka", "kinesis"], default="kafka")
    read = sub.add_parser("consume")
    read.add_argument("--lake", default=os.getenv("SENTINEL_LAKE", ".state/lake"))
    read.add_argument("--checkpoint", default=".state/kafka-checkpoint")
    read.add_argument("--once", action="store_true")
    read.add_argument("--features", action="store_true")
    read.add_argument("--score-version", default=os.getenv("SENTINEL_STREAM_SCORE_VERSION"))
    land = sub.add_parser("land-kinesis")
    land.add_argument("--output", type=Path, default=Path(".state/events"))
    land.add_argument("--checkpoint", type=Path, default=Path(".state/kinesis-checkpoint.json"))
    land.add_argument("--polls", type=int, default=5)
    args = parser.parse_args()
    if args.action == "publish":
        print(json.dumps(send(args.path, args.replay, args.destination)))
    elif args.action == "land-kinesis":
        print(json.dumps(kinesis_land(args.output, args.checkpoint, args.polls)))
    else:
        consume(
            args.lake,
            args.checkpoint,
            once=args.once,
            refresh_features=args.features or bool(args.score_version),
            score_version=args.score_version,
        )


if __name__ == "__main__":
    main()
