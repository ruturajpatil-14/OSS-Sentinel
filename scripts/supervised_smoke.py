"""Exercise the supervised training and MLflow path with labeled synthetic fixtures."""

import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from ml_engine.training import FEATURES, setup_tracking, supervised


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("labels", type=Path)
    args = parser.parse_args()
    base = datetime(2020, 1, 1, tzinfo=timezone.utc)
    labels = []
    features = []
    for index in range(64):
        cutoff = base + timedelta(days=index if index < 48 else index + 30)
        positive = index % 2 == 0
        identity = {"purl": f"pkg:npm/sentinel-test-package-{index}", "version": "1.0.0"}
        features.append(
            identity
            | {
                "cutoff": cutoff,
                **{
                    feature: (index + position) % 7 + (8 if positive else 0)
                    for position, feature in enumerate(FEATURES)
                },
            }
        )
        labels.append(
            identity
            | {
                "verified": True,
                "source": "https://example.invalid/synthetic-fixture",
                "known_at": (cutoff + timedelta(days=1)).isoformat(),
                "label": "confirmed_malicious" if positive else "verified_benign",
            }
        )
    args.labels.parent.mkdir(parents=True, exist_ok=True)
    args.labels.write_text("".join(json.dumps(row) + "\n" for row in labels))
    setup_tracking()
    result = supervised(pd.DataFrame(features), args.labels, mode="fixture")
    if result["status"] != "completed":
        raise RuntimeError(result["reason"])
    print(
        json.dumps(
            {
                "dataset": "synthetic smoke test",
                "fixture_rows": len(features),
                "run_id": result["run_id"],
                "status": result["status"],
            }
        )
    )


if __name__ == "__main__":
    main()
