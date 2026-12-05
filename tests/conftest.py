from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from backend.app.main import BUCKETS, app
from backend.app.models import User
from backend.app.security import PASSWORDS


@pytest.fixture
def database(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'test.db'}")
    command.upgrade(Config("alembic.ini"), "head")
    return tmp_path


@pytest.fixture
def client(database, monkeypatch):
    monkeypatch.setenv("ALLOW_REGISTRATION", "true")
    BUCKETS.clear()
    with TestClient(app) as value:
        yield value


@pytest.fixture
def analyst_token(client):
    from sqlalchemy.orm import Session

    from backend.app.database import engine

    with Session(engine()) as db, db.begin():
        db.add(
            User(
                email="analyst@sentinel.test",
                password=PASSWORDS.hash("fixture-password-only"),
                role="analyst",
            )
        )
    response = client.post(
        "/api/v1/auth/login", json={"email": "analyst@sentinel.test", "password": "fixture-password-only"}
    )
    return {"Authorization": "Bearer " + response.json()["access_token"]}
