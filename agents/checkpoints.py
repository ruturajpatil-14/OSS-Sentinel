import os
from collections.abc import Iterator
from contextlib import contextmanager

from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import connect
from psycopg.rows import dict_row
from sqlalchemy.engine import make_url

from backend.app.database import database_url


def enabled() -> bool:
    return os.getenv("GRAPH_CHECKPOINTS", "false").lower() == "true"


@contextmanager
def checkpoints() -> Iterator[PostgresSaver]:
    postgres = make_url(database_url()).set(drivername="postgresql").render_as_string(hide_password=False)
    with connect(postgres, autocommit=True, prepare_threshold=None, row_factory=dict_row) as connection:
        yield PostgresSaver(connection)


def initialize() -> None:
    with checkpoints() as saver:
        saver.setup()
