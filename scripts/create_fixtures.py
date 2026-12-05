import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

NAMES = [
    "quartz-parser",
    "cedar-http",
    "riverbend-utils",
    "saturn-webhook",
    "velvet-config",
    "beacon-router",
    "lumen-cache",
    "vaultline-core",
    "cobalt-terminal",
    "switchyard-events",
    "juniper-stream",
    "helios-types",
    "ember-queue",
    "ion-metrics",
    "maple-schema",
    "topaz-log",
    "palisade-fetch",
    "sable-format",
]


def main() -> None:
    observed = datetime.now(timezone.utc)
    records = []
    for index, label in enumerate(NAMES):
        name = f"@sentinel-fixture/{label}"
        description = f"Synthetic {label.replace('-', ' ')} dependency for the OSS Sentinel demo."
        offsets = [110, 85, 59, 40, 12]
        if index < 4:
            offsets += [10, 8, 5, 1]
        versions = {}
        times = {}
        for step, offset in enumerate(offsets):
            version = f"1.{step}.0"
            times[version] = (observed - timedelta(days=offset)).isoformat()
            versions[version] = {
                "name": name,
                "description": description,
                "dependencies": {} if index % 3 == 0 else {"@sentinel-fixture/lumen-cache": "^1.0.0"},
            }
        latest = next(reversed(versions))
        if index in {1, 4, 5}:
            versions[latest]["deprecated"] = "Fixture deprecation"
        if index in {0, 3, 7}:
            versions[latest]["scripts"] = {"prepare": "fixture metadata only"}
        advisories = (
            [
                {
                    "id": f"DEMO-2026-{index:03}",
                    "summary": "Synthetic advisory used to demonstrate review and citations.",
                    "published": observed.isoformat(),
                }
            ]
            if index in {0, 1, 2, 6}
            else []
        )
        records.append(
            {
                "registry": {
                    "name": name,
                    "description": description,
                    "dist-tags": {"latest": latest},
                    "time": times,
                    "versions": versions,
                },
                "advisories": advisories,
            }
        )
    output = Path(".state/fixtures.json")
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(records))
    print(output)


if __name__ == "__main__":
    main()
