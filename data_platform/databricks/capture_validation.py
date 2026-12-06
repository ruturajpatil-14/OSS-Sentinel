"""Collect four bounded public snapshots for a Databricks validation run."""

import argparse
from datetime import datetime, timezone
from importlib import import_module
from pathlib import Path
from uuid import uuid4

stream = import_module("infrastructure.cloud_live.lambda.stream_handlers")
MAX_BATCH_BYTES = 8 * 1024 * 1024
MAX_RECORDS = 512


def capture(destination: Path) -> None:
    rows = []
    for _ in range(4):
        observed = datetime.now(timezone.utc).isoformat()
        batch = str(uuid4())
        for ecosystem, name in stream.GITHUB:
            for event in stream.collect_package(ecosystem, name, observed, batch):
                event["processing_mode"] = "validation"
                event["ingested_at"] = datetime.now(timezone.utc).isoformat()
                row = stream.encode(event)
                if len(row) > stream.MAX_EVENT:
                    raise ValueError("Validation observation exceeds the event limit")
                rows.append(row)

    body = b"\n".join(rows) + b"\n"
    if not 1 <= len(rows) <= MAX_RECORDS or len(body) > MAX_BATCH_BYTES:
        raise ValueError("Validation snapshot exceeds the bounded batch limits")
    with destination.open("xb") as target:
        target.write(body)
    print(f"Captured {len(rows)} validation observations in {len(body)} bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    capture(parser.parse_args().destination)
