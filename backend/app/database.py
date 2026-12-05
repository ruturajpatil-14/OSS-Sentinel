import os
from collections.abc import Iterator
from datetime import datetime, timezone
from functools import lru_cache

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session


def now() -> datetime:
    return datetime.now(timezone.utc)


def utc(value: datetime) -> datetime:
    return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)


def database_url() -> str:
    return os.getenv("DATABASE_URL", "postgresql+psycopg://sentinel:sentinel@127.0.0.1:5432/sentinel")


@lru_cache
def engine_for(url: str) -> Engine:
    connect_args = {}
    if (
        make_url(url).drivername == "postgresql+psycopg"
        and os.getenv("DB_DISABLE_PREPARED_STATEMENTS") == "1"
    ):
        connect_args["prepare_threshold"] = None
    engine = create_engine(url, pool_pre_ping=True, connect_args=connect_args)
    if engine.dialect.name == "sqlite":

        @event.listens_for(engine, "connect")
        def enable_foreign_keys(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("PRAGMA journal_mode=WAL")

    return engine


def engine() -> Engine:
    return engine_for(database_url())


def session() -> Iterator[Session]:
    with Session(engine()) as db:
        yield db
