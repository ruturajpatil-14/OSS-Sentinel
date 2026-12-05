import hashlib
import os
import re
import secrets
from datetime import timedelta
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import now, session
from .models import Audit, Token, User

PASSWORDS = PasswordHasher(time_cost=3, memory_cost=32768, parallelism=2)
DUMMY_HASH = PASSWORDS.hash(secrets.token_urlsafe(24))
BEARER = HTTPBearer(auto_error=False)
EMAIL = re.compile(r"[^\s@]{1,64}@[^\s@]+\.[^\s@]+")
Db = Annotated[Session, Depends(session)]


def hash_token(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def password_ok(encoded: str, password: str) -> bool:
    try:
        return PASSWORDS.verify(encoded, password)
    except VerificationError:
        return False


def create_tokens(db: Session, user_id: str) -> dict:
    access, refresh = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
    date = now()
    db.add(
        Token(
            access=hash_token(access),
            refresh=hash_token(refresh),
            user_id=user_id,
            access_expires=date + timedelta(minutes=20),
            refresh_expires=date + timedelta(days=7),
        )
    )
    return {"access_token": access, "refresh_token": refresh, "token_type": "bearer", "expires_in": 1200}


def current_user(db: Db, token: Annotated[HTTPAuthorizationCredentials | None, Depends(BEARER)]) -> User:
    if token and len(token.credentials) == 43:
        user = db.scalar(
            select(User)
            .join(Token, Token.user_id == User.id)
            .where(Token.access == hash_token(token.credentials), Token.access_expires > now())
        )
        if user:
            return user
    raise HTTPException(401, "Authentication required", headers={"WWW-Authenticate": "Bearer"})


CurrentUser = Annotated[User, Depends(current_user)]


def analyst(user: CurrentUser) -> User:
    if user.role not in {"analyst", "admin"}:
        raise HTTPException(403, "Analyst access required")
    return user


Analyst = Annotated[User, Depends(analyst)]


def audit(db: Session, request: Request, user: User | None, action: str, target: str = "") -> None:
    db.add(
        Audit(
            user_id=user.id if user else None,
            action=action,
            target=target,
            request_id=getattr(request.state, "request_id", None),
        )
    )


def self_registration() -> bool:
    return os.getenv("ALLOW_REGISTRATION", "true").lower() == "true"
