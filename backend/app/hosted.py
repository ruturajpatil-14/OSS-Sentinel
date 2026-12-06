"""Initialize the managed database before accepting application traffic."""

import os
import subprocess
import sys
from urllib.parse import urlsplit

from sqlalchemy import text
from sqlalchemy.engine import make_url

from .database import engine


def validate() -> None:
    url = make_url(os.environ["DATABASE_URL"])
    if (
        url.drivername != "postgresql+psycopg"
        or not url.host
        or "-pooler" in url.host
        or url.query.get("sslmode") != "verify-full"
    ):
        raise SystemExit("DATABASE_URL must use a direct PostgreSQL endpoint with sslmode=verify-full")
    origins = [item.strip() for item in os.environ["CORS_ORIGINS"].split(",")]
    for origin in origins:
        parsed = urlsplit(origin)
        if parsed.scheme != "https" or not parsed.hostname or origin != f"https://{parsed.netloc}":
            raise SystemExit("CORS_ORIGINS must contain HTTPS origins without paths")
        if parsed.username is not None or "*" in origin:
            raise SystemExit("CORS_ORIGINS must contain explicit public application origins")


def main() -> None:
    validate()
    # Serialize migration and checkpoint setup across overlapping deploys.
    with engine().begin() as connection:
        connection.execute(text("SET LOCAL lock_timeout = '45s'"))
        connection.execute(text("SELECT pg_advisory_xact_lock(4120428051)"))
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True, timeout=90)
        subprocess.run([sys.executable, "-m", "backend.app.cli", "checkpoint-init"], check=True, timeout=60)
        if email := os.getenv("SENTINEL_BOOTSTRAP_ANALYST_EMAIL"):
            from .cli import user_command

            user_command(email, "analyst", create_only=True)


if __name__ == "__main__":
    main()
