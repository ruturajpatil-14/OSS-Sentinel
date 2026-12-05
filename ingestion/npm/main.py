import argparse
import json

from ingestion.pipeline import ingest


def main() -> None:
    parser = argparse.ArgumentParser(description="Collect registry and advisory metadata for an npm package")
    parser.add_argument("package")
    args = parser.parse_args()
    result = ingest([("npm", args.package, None)])
    print(json.dumps(result, indent=2))
    if result["errors"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
