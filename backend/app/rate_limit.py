import hashlib
import hmac
import os
import time

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from .database import engine
from .models import RateLimit


def shared_enabled() -> bool:
    return os.getenv("SENTINEL_RATE_LIMIT_STORE", "process") == "database"


def shared_permitted(host: str, category: str, limit: int) -> bool:
    minute = int(time.time() // 60)
    salt = os.getenv("SENTINEL_RATE_LIMIT_SECRET", "").encode()
    key = hmac.new(salt, f"{host}\0{category}".encode(), hashlib.sha256).hexdigest()
    with Session(engine()) as db, db.begin():
        insert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
        statement = insert(RateLimit).values(window=minute, key=key, hits=1)
        result = db.scalar(
            statement.on_conflict_do_update(
                index_elements=[RateLimit.window, RateLimit.key],
                set_={"hits": RateLimit.hits + 1},
                where=RateLimit.hits < limit,
            ).returning(RateLimit.hits)
        )
        return result is not None


def prune_expired() -> None:
    with Session(engine()) as db, db.begin():
        db.execute(delete(RateLimit).where(RateLimit.window < int(time.time() // 60) - 1))
