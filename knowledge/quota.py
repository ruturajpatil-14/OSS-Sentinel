import json
import os

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.app.database import engine, now
from backend.app.models import ProviderUsage


def reserve_groq(messages: list[dict], max_output: int) -> bool:
    """Reserve a conservative byte-based token allowance before each external call."""
    requests = int(os.getenv("GROQ_MAX_DAILY_REQUESTS", "20"))
    tokens = int(os.getenv("GROQ_MAX_DAILY_TOKENS", "120000"))
    reserved = len(json.dumps(messages, ensure_ascii=True).encode()) + max_output + 512
    if requests <= 0 or not reserved <= tokens:
        return False
    try:
        with Session(engine()) as db, db.begin():
            insert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
            statement = insert(ProviderUsage).values(
                utc_day=now().date().isoformat(),
                provider="groq",
                requests=1,
                reserved_tokens=reserved,
            )
            return (
                db.scalar(
                    statement.on_conflict_do_update(
                        index_elements=[ProviderUsage.utc_day, ProviderUsage.provider],
                        set_={
                            "requests": ProviderUsage.requests + 1,
                            "reserved_tokens": ProviderUsage.reserved_tokens + reserved,
                        },
                        where=(ProviderUsage.requests < requests)
                        & (ProviderUsage.reserved_tokens <= tokens - reserved),
                    ).returning(ProviderUsage.requests)
                )
                is not None
            )
    except SQLAlchemyError:
        return False
