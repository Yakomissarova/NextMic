from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from app.core.config import get_settings


@lru_cache
def get_engine() -> Engine:
    return create_engine(
        get_settings().database_url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": 5},
        isolation_level="READ COMMITTED",
    )


def get_db() -> Iterator[Session]:
    # Успешный HTTP-ответ сам по себе не является основанием для commit.
    # Границу транзакции явно задаёт сервис одного действия.
    with Session(get_engine(), expire_on_commit=False) as session:
        yield session
