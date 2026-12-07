import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.main import create_app
from app.modules.users.dependencies import get_auth_db


@pytest.fixture(scope="session")
def database_engine():
    url = os.environ.get("NEXTMIC_TEST_DATABASE_URL")
    if not url:
        if os.environ.get("CI"):
            pytest.fail("CI must configure NEXTMIC_TEST_DATABASE_URL")
        pytest.skip("Set NEXTMIC_TEST_DATABASE_URL to a dedicated PostgreSQL test database")
    engine = create_engine(url, isolation_level="READ COMMITTED")
    if engine.dialect.name != "postgresql":
        pytest.fail("Integration tests require PostgreSQL, not SQLite")
    yield engine
    engine.dispose()


@pytest.fixture
def m1_connection(database_engine):
    # API делает настоящие INSERT/DELETE и commit в SAVEPOINT.
    # Внешний rollback изолирует тест, не очищая чужие таблицы/TRUNCATE.
    with database_engine.connect() as connection:
        transaction = connection.begin()
        try:
            yield connection
        finally:
            transaction.rollback()


@pytest.fixture
def m1_client(m1_connection):
    app = create_app()

    def override_db():
        with Session(
            m1_connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
        ) as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_auth_db] = override_db
    with TestClient(app) as client:
        yield client
