from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .database import now
from .models import Token, User
from .security import (
    DUMMY_HASH,
    EMAIL,
    PASSWORDS,
    CurrentUser,
    Db,
    audit,
    create_tokens,
    hash_token,
    password_ok,
    self_registration,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


class Credentials(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=12, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        value = value.strip().lower()
        if not EMAIL.fullmatch(value):
            raise ValueError("Invalid email address")
        return value


class Refresh(BaseModel):
    refresh_token: str = Field(min_length=64, max_length=64)


class Preferences(BaseModel):
    theme: Literal["light", "dark", "system"] = "system"
    notifications: bool = True


def profile(user: User) -> dict:
    return {"id": user.id, "email": user.email, "role": user.role, "preferences": user.preferences}


@router.post("/register", status_code=201)
def register(body: Credentials, request: Request, db: Db):
    if not self_registration():
        raise HTTPException(403, "Registration is disabled")
    user = User(email=body.email, password=PASSWORDS.hash(body.password))
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Email is already registered") from exc
    audit(db, request, user, "auth.register")
    result = create_tokens(db, user.id)
    db.commit()
    return result


@router.post("/login")
def login(body: Credentials, request: Request, db: Db):
    user = db.scalar(select(User).where(User.email == body.email))
    valid = password_ok(user.password if user else DUMMY_HASH, body.password)
    if not user or not valid:
        raise HTTPException(401, "Invalid email or password")
    if PASSWORDS.check_needs_rehash(user.password):
        user.password = PASSWORDS.hash(body.password)
    audit(db, request, user, "auth.login")
    result = create_tokens(db, user.id)
    db.commit()
    return result


@router.post("/refresh")
def refresh(body: Refresh, db: Db):
    token = db.scalar(
        select(Token)
        .where(Token.refresh == hash_token(body.refresh_token), Token.refresh_expires > now())
        .with_for_update()
    )
    if not token:
        raise HTTPException(401, "Session expired")
    result = create_tokens(db, token.user_id)
    db.delete(token)
    db.commit()
    return result


@router.post("/logout", status_code=204)
def logout(body: Refresh, db: Db):
    token = db.scalar(select(Token).where(Token.refresh == hash_token(body.refresh_token)).with_for_update())
    if token:
        db.delete(token)
        db.commit()


@router.get("/me")
def me(user: CurrentUser):
    return profile(user)


@router.patch("/me")
def preferences(body: Preferences, user: CurrentUser, db: Db):
    user.preferences = body.model_dump()
    result = profile(user)
    db.commit()
    return result
