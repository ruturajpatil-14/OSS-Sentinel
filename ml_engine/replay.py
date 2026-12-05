import argparse
import json
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

ARCHIVE = re.compile(r"https://data\.gharchive\.org/(\d{4}-\d{2}-\d{2})-(\d{1,2})\.json\.gz")


def cutoff_for(case: dict) -> datetime:
    if case.get("research_before"):
        cutoff = datetime.fromisoformat(case["research_before"].replace("Z", "+00:00"))
        if cutoff.tzinfo is None:
            raise ValueError("research_before requires a timezone")
        return cutoff
    return datetime.fromisoformat(case["disclosure_day"]).replace(tzinfo=timezone.utc)


def archive_context(case: dict, files: list[Path]) -> dict:
    deadline = cutoff_for(case)
    repository = case.get("repository", "").casefold()
    seen: set[str] = set()
    windows: set[str] = set()
    kinds: Counter[str] = Counter()
    newest_ingest: datetime | None = None
    for path in files:
        with path.open() as source:
            for line in source:
                row = json.loads(line)
                window = ARCHIVE.fullmatch(row.get("source_url") or "")
                if row.get("source") != "gh_archive" or row.get("mode") != "replay" or not window:
                    continue
                event = json.loads(row["payload"])
                if str(event.get("repo", {}).get("name", "")).casefold() != repository:
                    continue
                hour = datetime.fromisoformat(window[1]).replace(tzinfo=timezone.utc) + timedelta(
                    hours=int(window[2])
                )
                try:
                    actual = datetime.fromisoformat(event["created_at"].replace("Z", "+00:00"))
                    ingested = datetime.fromisoformat(row["observed_at"].replace("Z", "+00:00"))
                except (ValueError, KeyError, AttributeError):
                    continue
                end = hour + timedelta(hours=1)
                if (
                    not actual.tzinfo
                    or not ingested.tzinfo
                    or not (actual < end <= deadline and ingested >= actual)
                ):
                    continue
                event_id = str(event.get("id", ""))
                if not event_id or event_id in seen:
                    continue
                seen.add(event_id)
                windows.add(row["source_url"])
                kinds[str(event.get("type", "unknown"))] += 1
                newest_ingest = max(newest_ingest or ingested, ingested)
    return {
        "method": "retrospective_public_archive_context",
        "research_cutoff": deadline.isoformat(),
        "matched_events": len(seen),
        "event_types": dict(kinds),
        "archive_windows_with_matches": sorted(windows),
        "local_ingest_at": newest_ingest.isoformat() if newest_ingest else None,
    }


def interpret(case: dict, rows: list[dict], threshold: int) -> dict:
    disclosure = cutoff_for(case)
    allowed = []
    invalid = 0
    for row in rows:
        try:
            cutoff = datetime.fromisoformat(row["cutoff"].replace("Z", "+00:00"))
            observed = datetime.fromisoformat(row["observed_at"].replace("Z", "+00:00"))
            if not cutoff.tzinfo or not observed.tzinfo:
                raise ValueError("Missing provenance timezone")
            if observed <= cutoff < disclosure:
                allowed.append((cutoff, row))
        except (KeyError, TypeError, ValueError):
            invalid += 1
    flagged = sorted(date for date, row in allowed if row.get("score", 0) >= threshold)
    return case | {
        "mode": "historical_replay",
        "evaluated_observations": len(allowed),
        "invalid": invalid,
        "rejected_post_cutoff_or_unavailable": len(rows) - len(allowed) - invalid,
        "first_flag": flagged[0].isoformat() if flagged else None,
        "lead_time_hours": (disclosure - flagged[0]).total_seconds() / 3600 if flagged else None,
        "result": "flagged" if flagged else "missed" if allowed else "insufficient_pre_disclosure_evidence",
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--lake", required=True)
    parser.add_argument("--cases", type=Path, default=Path("datasets/incidents.json"))
    parser.add_argument("--output", type=Path, default=Path(".state/replay-report.json"))
    parser.add_argument("--threshold", type=int, default=25)
    parser.add_argument("--archive-dir", type=Path)
    args = parser.parse_args()
    cases = json.loads(args.cases.read_text())
    from pyspark.sql import functions as f

    from data_platform.lake import spark_session

    spark = spark_session()
    try:
        gold = spark.read.format("delta").load(args.lake.rstrip("/") + "/gold/package_features")
        # Compare the published heuristic release-frequency rule on historical observations only.
        signal = f.when(
            (f.col("releases30") >= 4)
            & (f.col("releases_prior90") >= 3)
            & (f.col("releases30") >= f.col("releases_prior90")),
            35,
        ).otherwise(0)
        rows = gold.where(f.col("purl").isin([case["purl"] for case in cases])).select(
            "purl",
            f.date_format("cutoff", "yyyy-MM-dd'T'HH:mm:ss'Z'").alias("cutoff"),
            f.date_format("observed_at", "yyyy-MM-dd'T'HH:mm:ss'Z'").alias("observed_at"),
            signal.alias("score"),
        )
        selected = [row.asDict() for row in rows.orderBy("purl", "cutoff").limit(10001).collect()]
        if len(selected) > 10000:
            parser.error("Replay exceeds 10,000 selected observations")
    finally:
        spark.stop()
    report = [
        interpret(case, [row for row in selected if row["purl"] == case["purl"]], args.threshold)
        for case in cases
    ]
    if args.archive_dir:
        paths = sorted(args.archive_dir.glob("gh-archive-*.jsonl"))
        for case in report:
            case["archive_context"] = archive_context(case, paths)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
