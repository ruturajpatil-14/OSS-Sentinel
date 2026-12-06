import argparse
import json
import os
import time
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ingestion.pipeline import PROFILES, ingest
from ingestion.sources import identity
from knowledge.retrieval import index_evidence

from .database import engine
from .models import Package, User
from .risk import score_package
from .security import EMAIL, PASSWORDS

DEMO = [
    "express",
    "react",
    "typescript",
    "vite",
    "lodash",
    "minimist",
    "axios",
    "yaml",
    "semver",
    "zod",
    "esbuild",
    "fastify",
    "dayjs",
    "glob",
    "chalk",
    "debug",
    "redis",
    "uuid",
]


def package_input(value: str, ecosystem: str) -> tuple[str, str, str | None]:
    name, sep, version = value.rpartition("@")
    requested = identity(ecosystem, name if sep and name else value)[0]
    return ecosystem, requested, version if sep and name else None


def user_command(email: str, role: str, *, create_only: bool = False) -> None:
    password = os.environ.get("SENTINEL_USER_PASSWORD", "")
    if not EMAIL.fullmatch(email) or len(email) > 254 or not 12 <= len(password) <= 128:
        raise SystemExit("Supply a valid email and set SENTINEL_USER_PASSWORD to 12–128 characters")
    with Session(engine()) as db, db.begin():
        user = db.scalar(select(User).where(User.email == email.lower()))
        if user:
            if create_only:
                return
            user.role = role
            user.password = PASSWORDS.hash(password)
            from sqlalchemy import delete

            from .models import Token

            db.execute(delete(Token).where(Token.user_id == user.id))
        else:
            db.add(User(email=email.lower(), password=PASSWORDS.hash(password), role=role))


def main() -> None:
    root = argparse.ArgumentParser()
    commands = root.add_subparsers(dest="command", required=True)
    collect = commands.add_parser("ingest")
    collect.add_argument("packages", nargs="*")
    collect.add_argument("--ecosystem", default="npm", choices=("npm", "PyPI"))
    collect.add_argument("--profile", default="demo", choices=PROFILES)
    collect.add_argument("--package-file", type=Path)
    collect.add_argument("--output", type=Path, default=Path(os.getenv("SENTINEL_EVENTS", ".state/events")))
    collect.add_argument("--no-github", action="store_true")
    collect.add_argument("--nvd", action="store_true")
    collect.add_argument("--artifacts", action="store_true")
    collect.add_argument("--dependency-advisories", action="store_true")
    collect.add_argument(
        "--poll-interval", type=int, default=0, help="Repeat a bounded public batch at least 60 seconds apart"
    )
    collect.add_argument("--fixture", type=Path)
    commands.add_parser("score")
    commands.add_parser("index")
    commands.add_parser("checkpoint-init")
    user = commands.add_parser("user")
    user.add_argument("email")
    user.add_argument("--role", default="analyst", choices=("viewer", "analyst", "admin"))
    args = root.parse_args()
    if args.command == "checkpoint-init":
        from agents.checkpoints import initialize

        initialize()
    elif args.command == "user":
        user_command(args.email, args.role)
    elif args.command == "ingest":
        items = args.packages
        if args.package_file:
            items = [
                *items,
                *(
                    line.strip()
                    for line in args.package_file.read_text().splitlines()
                    if line.strip() and not line.lstrip().startswith("#")
                ),
            ]
        if args.fixture:
            items = [entry["registry"]["name"] for entry in json.loads(args.fixture.read_text())]
        if not items:
            items = DEMO if args.ecosystem == "npm" else ["packaging", "httpx", "fastapi"]
        items = list(dict.fromkeys(items))
        if len(items) > PROFILES[args.profile]:
            root.error(f"Profile supports at most {PROFILES[args.profile]} packages")
        if args.poll_interval and (args.poll_interval < 60 or args.fixture):
            root.error("Polling requires public data and an interval of at least 60 seconds")
        while True:
            report = ingest(
                [package_input(item, args.ecosystem) for item in items],
                fixture=args.fixture,
                output=args.output,
                github=not args.no_github,
                nvd=args.nvd,
                artifacts=args.artifacts,
                dependencies=args.dependency_advisories,
            )
            print(json.dumps(report, indent=2))
            if not args.poll_interval:
                raise SystemExit(1 if report["errors"] else 0)
            time.sleep(args.poll_interval)
    else:
        with Session(engine()) as db, db.begin():
            if args.command == "score":
                count = sum(bool(score_package(db, package)) for package in db.scalars(select(Package)))
                print(json.dumps({"packages_scored": count}))
            else:
                print(json.dumps({"chunks_indexed": index_evidence(db)}))


if __name__ == "__main__":
    main()
