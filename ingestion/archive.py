import argparse
import base64
import json
from datetime import timezone
from pathlib import Path

from backend.app.database import now

from .pipeline import canonical, digest, record
from .sources import REPO, Sources, archive_hours, timestamp


def run(start, end, repositories: set[str], directory: Path) -> dict:
    directory.mkdir(exist_ok=True, parents=True)
    observations = skipped = quarantined = 0
    observed = now()
    scope = digest(canonical(sorted(repositories)))[:12]
    with Sources() as sources:
        for hour in archive_hours(start, end):
            key = hour.strftime("%Y%m%d%H") + "-" + scope
            output = directory / f"gh-archive-{key}.jsonl"
            if output.exists():
                skipped += 1
                continue
            tmp = directory / f"gh-archive-{key}.tmp"
            invalid = directory / f"gh-archive-{key}.invalid"
            with tmp.open("w", encoding="utf-8") as sink, invalid.open("w", encoding="utf-8") as dead:

                def quarantine(line, sample):
                    nonlocal quarantined
                    quarantined += 1
                    dead.write(
                        json.dumps({"line": line, "prefix_b64": base64.b64encode(sample).decode()}) + "\n"
                    )

                for url, event in sources.archive(hour, repositories, quarantine):
                    sink.write(
                        canonical(
                            record(
                                "gh_archive",
                                str(event["id"]),
                                None,
                                url,
                                event,
                                observed,
                                event["created_at"],
                            )
                            | {"mode": "replay", "batch_id": key}
                        )
                        + "\n"
                    )
                    observations += 1
            tmp.replace(output)
    return {
        "archive_events": observations,
        "completed_hours_skipped": skipped,
        "quarantined": quarantined,
        "mode": "replay",
        "observed_at": observed.isoformat(),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", required=True)
    parser.add_argument("--end", required=True)
    parser.add_argument("--repo", action="append", required=True)
    parser.add_argument("--output", type=Path, default=Path(".state/archive"))
    args = parser.parse_args()
    start, end = timestamp(args.start), timestamp(args.end)
    repositories = {name.lower() for name in args.repo if REPO.fullmatch(name)}
    if not start or not end or len(repositories) != len(args.repo) or len(repositories) > 50:
        parser.error("Provide valid timestamps and up to 50 unique GitHub repositories")
    print(
        json.dumps(
            run(start.astimezone(timezone.utc), end.astimezone(timezone.utc), repositories, args.output)
        )
    )


if __name__ == "__main__":
    main()
