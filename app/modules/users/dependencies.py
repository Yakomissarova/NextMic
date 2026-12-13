import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_engine
from app.modules.users.models import User
from app.modules.users.service import hash_token

bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True, slots=True)
class UserIdentity:
    id: UUID


def get_auth_db() -> Iterator[Session]:
    # Отдельное короткое чтение: get_db остаётся свободен для транзакции сервиса.
    with Session(get_engine()) as db:
        yield db


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    db: Annotated[Session, Depends(get_auth_db)],
) -> UserIdentity:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or missing bearer token",
        headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"},
    )
    if credentials is None:
        raise unauthorized
    token = credentials.credentials
    # secrets.token_urlsafe(32) выдаёт 43 URL-safe символа. Хеш не является токеном.
    if re.fullmatch(r"[A-Za-z0-9_-]{43}", token) is None:
        raise unauthorized
    with db.begin():
        user_id = db.scalar(select(User.id).where(User.token_hash == hash_token(token)))
    if user_id is None:
        raise unauthorized
    return UserIdentity(id=user_id)


CurrentUser = Annotated[UserIdentity, Depends(get_current_user)]
