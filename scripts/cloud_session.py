"""Apply an explicitly approved exact plan or inspect an OSS Sentinel session."""

import argparse
import hashlib
import json
import os
import re
import subprocess
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from cloud_cost import CONSERVATIVE, estimate

REGION = "us-east-1"
ROOT = Path(__file__).resolve().parents[1] / "infrastructure" / "cloud_live"
NAME = "oss-sentinel-cloud"
CONFIG = Config(connect_timeout=5, read_timeout=10, retries={"mode": "standard", "total_max_attempts": 3})


def client(service):
    return boto3.client(service, region_name=REGION, config=CONFIG)


def apply_plan(plan: Path, approval: str, gross: Decimal) -> None:
    digest = hashlib.sha256(plan.read_bytes()).hexdigest()
    if digest != approval:
        raise SystemExit("Use the SHA-256 of the exact plan approved by the project owner")
    ceiling = Decimal(estimate(CONSERVATIVE)["total_usd"])
    account = client("sts").get_caller_identity()["Account"]
    if account != os.environ["SENTINEL_AWS_ACCOUNT"]:
        raise SystemExit("The current AWS account differs from the approved account")
    shown = subprocess.run(
        ["terraform", f"-chdir={ROOT}", "show", "-json", str(plan.resolve())],
        capture_output=True,
        check=True,
    )
    details = json.loads(shown.stdout)
    variables = details["variables"]
    session = variables.get("live_session", {}).get("value")
    actions = {action for row in details.get("resource_changes", []) for action in row["change"]["actions"]}
    if actions & {"create", "update"} and (not gross.is_finite() or not 0 <= gross or gross + ceiling >= 15):
        raise SystemExit(
            "Current gross project spend plus the conservative allowance reaches the stop threshold"
        )
    if session is not None:
        now = datetime.now(timezone.utc)
        collect_until = datetime.fromisoformat(session["collect_until"])
        delete_after = datetime.fromisoformat(session["delete_after"])
        if now + timedelta(minutes=15) > collect_until or delete_after > now + timedelta(hours=2):
            raise SystemExit("Live plan has expired or has too little time left to run")
        storage = client("s3")
        scope = {"Bucket": f"{NAME}-{account}-{REGION}", "ExpectedBucketOwner": account}
        try:
            storage.head_object(**scope, Key="control/budget-stop.json")
        except ClientError as exc:
            if exc.response["Error"]["Code"] not in {"404", "NotFound", "NoSuchKey"}:
                raise
        else:
            raise SystemExit("The budget stop marker blocks new live sessions")
        try:
            storage.put_object(
                **scope,
                Key="control/launch-allowance.json",
                Body=json.dumps(
                    {"id": session["id"], "plan": digest, "delete_after": session["delete_after"]}
                ).encode(),
                ContentType="application/json",
                IfNoneMatch="*",
            )
        except ClientError as exc:
            if exc.response["Error"]["Code"] not in {"412", "PreconditionFailed"}:
                raise
            raise SystemExit(
                "The one-session allowance was consumed. Check resources before any new approval."
            ) from exc
    subprocess.run(["terraform", f"-chdir={ROOT}", "apply", str(plan.resolve())], check=True)


def status(identifier: str, verify: bool) -> None:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,23}", identifier):
        raise SystemExit("Invalid session ID")
    account = client("sts").get_caller_identity()["Account"]
    if account != os.environ["SENTINEL_AWS_ACCOUNT"]:
        raise SystemExit("The current AWS account differs from the approved account")
    name = f"{NAME}-{identifier}"
    arn = f"arn:aws:kinesis:{REGION}:{account}:stream/{name}"
    kinesis = client("kinesis")
    try:
        stream = kinesis.describe_stream_summary(StreamName=name)
        stream_state = stream["StreamDescriptionSummary"]["StreamStatus"]
    except kinesis.exceptions.ResourceNotFoundException:
        stream_state = "absent"
    rules = [
        rule["Name"]
        for page in client("events").get_paginator("list_rules").paginate(NamePrefix=name + "-")
        for rule in page["Rules"]
    ]
    lambdas = client("lambda")
    functions = []
    for kind in ("produce", "consume", "expire"):
        try:
            lambdas.get_function_configuration(FunctionName=f"{name}-{kind}")
        except lambdas.exceptions.ResourceNotFoundException:
            continue
        functions.append(f"{name}-{kind}")
    mappings = [
        item["UUID"]
        for page in lambdas.get_paginator("list_event_source_mappings").paginate(EventSourceArn=arn)
        for item in page["EventSourceMappings"]
    ]
    scope = {"Bucket": f"{NAME}-{account}-{REGION}", "ExpectedBucketOwner": account}
    storage = client("s3")
    objects = {}
    for prefix in (
        f"events/{identifier}/",
        f"control/publishes/{identifier}/",
        f"quarantine/publish/{identifier}/",
        f"control/replay/{identifier}/",
        f"quarantine/replay/{identifier}/",
    ):
        totals = {"objects": 0, "bytes": 0}
        for page in storage.get_paginator("list_objects_v2").paginate(**scope, Prefix=prefix):
            for item in page.get("Contents", []):
                totals["objects"] += 1
                totals["bytes"] += item["Size"]
        objects[prefix] = totals
    print(
        json.dumps(
            {
                "stream": stream_state,
                "schedules": rules,
                "functions": functions,
                "event_source_mappings": mappings,
                "retained": objects,
            },
            indent=2,
        )
    )
    if verify and (stream_state != "absent" or rules or functions or mappings):
        raise SystemExit("Temporary session resources remain")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    apply = commands.add_parser("apply-approved")
    apply.add_argument("plan", type=Path)
    apply.add_argument("--approved-sha", required=True)
    apply.add_argument("--verified-gross-usd", type=Decimal, required=True)
    for action in ("status", "verify-cleanup"):
        scope = commands.add_parser(action)
        scope.add_argument("session")
    args = parser.parse_args()
    if args.command == "apply-approved":
        apply_plan(args.plan, args.approved_sha, args.verified_gross_usd)
    else:
        status(args.session, args.command == "verify-cleanup")


if __name__ == "__main__":
    main()
