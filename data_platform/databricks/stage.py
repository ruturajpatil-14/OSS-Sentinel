"""Transfer a bounded, approved session from private S3 to a managed Databricks volume."""

import argparse
import hashlib
import json
import os
import re
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

import boto3
from botocore.config import Config

MAX_BYTES = 32 * 1024 * 1024
MAX_OBJECTS = 512
OBJECT_BYTES = 128 * 1024
VOLUME = re.compile(r"/Volumes/[A-Za-z_][A-Za-z0-9_]*/[A-Za-z_][A-Za-z0-9_]*/[A-Za-z_][A-Za-z0-9_]*")
KEY = re.compile(r"[0-9a-f]{64}[.]jsonl")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


class Databricks:
    def __init__(self, volume: str):
        host = os.environ["DATABRICKS_HOST"].rstrip("/")
        parsed = urlsplit(host)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or not (
                parsed.hostname.endswith(".cloud.databricks.com")
                or parsed.hostname.endswith(".databricks.com")
            )
            or host != f"https://{parsed.hostname}"
        ):
            raise ValueError("Use the HTTPS origin of the approved Databricks workspace")
        if not VOLUME.fullmatch(volume):
            raise ValueError("Specify a managed Unity Catalog volume path")
        self.host = host
        self.volume = volume
        self.token = os.environ["DATABRICKS_TOKEN"]
        self.opener = build_opener(NoRedirect())

    def request(self, path: str, method: str = "GET", data: bytes | None = None) -> bytes:
        req = Request(
            self.host + "/api/2.0/fs/" + path,
            method=method,
            data=data,
            headers={
                "Authorization": "Bearer " + self.token,
                "Content-Type": "application/octet-stream",
            },
        )
        with self.opener.open(req, timeout=30) as response:
            result = response.read(OBJECT_BYTES + 1)
        if len(result) > OBJECT_BYTES:
            raise ValueError("Databricks response exceeds the transfer limit")
        return result

    def directory(self, suffix: str) -> None:
        self.request("directories" + quote(self.volume + "/" + suffix), "PUT")

    def upload(self, suffix: str, body: bytes) -> None:
        path = "files" + quote(self.volume + "/" + suffix)
        try:
            self.request(path + "?overwrite=false", "PUT", body)
        except HTTPError as exc:
            if exc.code not in {400, 409}:
                raise
        if self.request(path) != body:
            raise ValueError("Existing volume file differs from source bytes")


def pull(session: str, ingest: str) -> dict[str, bytes]:
    storage = boto3.client(
        "s3",
        config=Config(
            connect_timeout=5,
            read_timeout=10,
            retries={"mode": "standard", "total_max_attempts": 3},
        ),
    )
    owner = os.environ["SENTINEL_AWS_ACCOUNT"]
    if not re.fullmatch(r"[0-9]{12}", owner):
        raise ValueError("SENTINEL_AWS_ACCOUNT must contain the approved account ID")
    scope = {"Bucket": os.environ["SENTINEL_ARTIFACT_BUCKET"], "ExpectedBucketOwner": owner}
    prefix = f"events/{session}/{ingest}/"
    pages = storage.get_paginator("list_objects_v2").paginate(
        **scope,
        Prefix=prefix,
        PaginationConfig={"MaxItems": MAX_OBJECTS + 1},
    )
    listed = [row for page in pages for row in page.get("Contents", [])]
    if not listed:
        raise ValueError("No landed Kinesis events for the selected session and mode")
    if len(listed) > MAX_OBJECTS or sum(item["Size"] for item in listed) > MAX_BYTES:
        raise ValueError("Session exceeds the maximum transfer size")
    result = {}
    for item in listed:
        key = item["Key"][len(prefix) :]
        if not KEY.fullmatch(key) or item["Size"] > OBJECT_BYTES:
            raise ValueError("Unexpected event object in the selected session")
        response = storage.get_object(**scope, Key=item["Key"], IfMatch=item["ETag"])
        with response["Body"] as data:
            content = data.read(OBJECT_BYTES + 1)
        if len(content) != item["Size"]:
            raise ValueError("Incomplete or oversized S3 event object")
        result[key] = content
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    probe = commands.add_parser("probe")
    probe.add_argument("--volume", required=True)
    for action in ("sync", "download"):
        sub = commands.add_parser(action)
        sub.add_argument("--session", required=True)
        sub.add_argument("--mode", choices=("live", "replay"), default="live")
        if action == "sync":
            sub.add_argument("--volume", required=True)
        else:
            sub.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.action == "probe":
        target = Databricks(args.volume)
        target.directory("probes")
        name = "probes/files-api-v1.json"
        body = b'{"oss_sentinel_files_api":1}\n'
        target.upload(name, body)
        target.request("files" + quote(target.volume + "/" + name), "DELETE")
        print(
            json.dumps({"result": "workspace_route_round_trip", "sha256": hashlib.sha256(body).hexdigest()})
        )
        return
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,23}", args.session):
        raise ValueError("Invalid session identifier")
    files = pull(args.session, args.mode)
    if args.action == "sync":
        target = Databricks(args.volume)
        target.directory("events")
        for name, body in files.items():
            target.upload(f"events/{name}", body)
    else:
        args.output.mkdir(parents=True, exist_ok=True)
        for name, body in files.items():
            output = args.output / name
            if output.exists() and output.read_bytes() != body:
                raise ValueError(f"Refusing to overwrite a different file: {name}")
            if not output.exists():
                with output.open("xb") as destination:
                    destination.write(body)
    manifest = {key: hashlib.sha256(value).hexdigest() for key, value in sorted(files.items())}
    print(
        json.dumps(
            {
                "session": args.session,
                "mode": args.mode,
                "files": manifest,
                "bytes": sum(len(data) for data in files.values()),
            }
        )
    )


if __name__ == "__main__":
    main()
