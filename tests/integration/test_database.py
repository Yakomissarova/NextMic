import os
from collections.abc import Iterator

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.db.session import get_db

pytestmark = pytest.mark.integration


@pytest.fixture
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


def test_readiness_with_postgresql(client, database_engine):
    def override_db() -> Iterator[Session]:
        with Session(database_engine) as session:
            yield session

    client.app.dependency_overrides[get_db] = override_db

    response = client.get("/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_postgresql_uses_read_committed(database_engine):
    with database_engine.connect() as connection:
        assert connection.scalar(text("SHOW transaction_isolation")) == "read committed"
