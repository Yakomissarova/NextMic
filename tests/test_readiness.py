from unittest.mock import Mock

from sqlalchemy.exc import OperationalError

from app.db.session import get_db


def test_readiness_reports_database_failure_without_internal_details(client):
    db = Mock()
    db.execute.side_effect = OperationalError("SELECT 1", {}, Exception("private-db-details"))
    client.app.dependency_overrides[get_db] = lambda: db

    response = client.get("/ready")

    assert response.status_code == 503
    assert response.json() == {"detail": "Database is not ready"}
    assert "private-db-details" not in response.text
    # Живость процесса не зависит от доступности БД.
    assert client.get("/health").status_code == 200
