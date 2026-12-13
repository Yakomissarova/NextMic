import base64
import hashlib
from uuid import UUID, uuid4

import pytest
from sqlalchemy import event, insert, inspect, select
from sqlalchemy.exc import DBAPIError, OperationalError

from app.modules.library.models import SavedSong
from app.modules.users.dependencies import get_auth_db
from app.modules.users.models import User

pytestmark = pytest.mark.integration
LIBRARY = "/api/v1/library"


def profile(client):
    response = client.post("/api/v1/profiles")
    assert response.status_code == 201
    assert response.headers["cache-control"] == "no-store"
    return response.json()


def auth(user):
    return {"Authorization": "Bearer " + user["access_token"]}


def song(client, user, title="Кино — Кукушка"):
    response = client.post(LIBRARY, headers=auth(user), json={"song": title})
    assert response.status_code == 201
    return response.json()


def snapshot(connection):
    return (
        connection.execute(select(User.id, User.token_hash).order_by(User.id)).all(),
        connection.execute(
            select(SavedSong.id, SavedSong.owner_id, SavedSong.song).order_by(SavedSong.id)
        ).all(),
    )


def test_profile_issues_token_but_stores_only_hash(m1_client, m1_connection):
    a = profile(m1_client)
    b = profile(m1_client)

    assert set(a) == {"id", "access_token", "token_type"}
    assert a["token_type"] == "bearer"
    assert a["id"] != b["id"]
    assert a["access_token"] != b["access_token"]
    assert len(base64.urlsafe_b64decode(a["access_token"] + "=")) == 32
    stored = m1_connection.scalar(select(User.token_hash).where(User.id == UUID(a["id"])))
    assert stored == hashlib.sha256(a["access_token"].encode("utf-8")).hexdigest()
    assert stored != a["access_token"]
    assert {column["name"] for column in inspect(m1_connection).get_columns("users")} == {
        "id",
        "token_hash",
    }
    # Выданный токен действует, хеш в качестве токена не принимается.
    assert m1_client.get(LIBRARY, headers=auth(a)).status_code == 200
    before = snapshot(m1_connection)
    response = m1_client.get(LIBRARY, headers={"Authorization": "Bearer " + stored})
    assert response.status_code == 401
    assert snapshot(m1_connection) == before


@pytest.mark.parametrize("field", ["id", "token_hash", "role", "owner_id"])
def test_profile_does_not_accept_client_assigned_identity(m1_client, m1_connection, field):
    before = snapshot(m1_connection)

    response = m1_client.post("/api/v1/profiles", json={field: str(uuid4())})

    assert response.status_code == 422
    assert snapshot(m1_connection) == before


@pytest.mark.parametrize("method", ["GET", "POST", "DELETE"])
@pytest.mark.parametrize(
    "authorization",
    [None, "Bearer " + "x" * 43, "Basic example", "Bearer", "nonsense", "Bearer " + "x" * 1000],
)
def test_all_library_operations_reject_bad_auth_without_changes(
    m1_client, m1_connection, method, authorization
):
    a = profile(m1_client)
    saved = song(m1_client, a)
    before = snapshot(m1_connection)
    headers = {} if authorization is None else {"Authorization": authorization}
    path = LIBRARY + "/" + saved["id"] if method == "DELETE" else LIBRARY
    kwargs = {"json": {"song": "Другой трек"}} if method == "POST" else {}

    response = m1_client.request(method, path, headers=headers, **kwargs)

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.json() == {"detail": "Invalid or missing bearer token"}
    assert snapshot(m1_connection) == before


def test_two_users_have_isolated_lists_and_owner_can_delete(m1_client, m1_connection):
    a, b = profile(m1_client), profile(m1_client)
    song_a, song_b = song(m1_client, a, "Песня A"), song(m1_client, b, "Песня B")
    assert set(song_a) == {"id", "song"}
    assert m1_client.get(LIBRARY, headers=auth(a)).json() == [song_a]
    assert m1_client.get(LIBRARY, headers=auth(b)).json() == [song_b]
    # Подставленный query parameter не меняет текущего владельца.
    assert m1_client.get(LIBRARY, headers=auth(b), params={"owner_id": a["id"]}).json() == [song_b]
    before = snapshot(m1_connection)

    forbidden = m1_client.delete(LIBRARY + "/" + song_a["id"], headers=auth(b))
    missing = m1_client.delete(LIBRARY + "/" + str(uuid4()), headers=auth(b))

    assert forbidden.status_code == missing.status_code == 404
    assert forbidden.json() == missing.json() == {"detail": "Song not found"}
    assert snapshot(m1_connection) == before
    allowed = m1_client.delete(LIBRARY + "/" + song_a["id"], headers=auth(a))
    assert allowed.status_code == 204
    assert allowed.content == b""
    assert m1_client.get(LIBRARY, headers=auth(a)).json() == []
    assert m1_client.get(LIBRARY, headers=auth(b)).json() == [song_b]
    assert m1_client.delete(LIBRARY + "/" + song_a["id"], headers=auth(a)).status_code == 404


@pytest.mark.parametrize("field", ["owner_id", "user_id", "id", "role", "token_hash"])
def test_song_owner_and_internal_fields_cannot_be_forged(m1_client, m1_connection, field):
    a, b = profile(m1_client), profile(m1_client)
    before = snapshot(m1_connection)

    response = m1_client.post(LIBRARY, headers=auth(b), json={"song": "Песня", field: a["id"]})

    assert response.status_code == 422
    assert snapshot(m1_connection) == before


@pytest.mark.parametrize("title", ["a", "Я" * 200, "🎤" * 200, "  " + "a" * 200 + "\t"])
def test_song_boundaries_work_through_real_api(m1_client, title):
    a = profile(m1_client)
    saved = song(m1_client, a, title)

    response = m1_client.get(LIBRARY, headers=auth(a))

    assert response.status_code == 200
    assert response.json() == [{"id": saved["id"], "song": title.strip()}]
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("title", ["", " \t\n", "a" * 201, None, 12, False, [], "a\x00b"])
def test_invalid_song_does_not_change_database(m1_client, m1_connection, title):
    a = profile(m1_client)
    before = snapshot(m1_connection)

    response = m1_client.post(LIBRARY, headers=auth(a), json={"song": title})

    assert response.status_code == 422
    assert snapshot(m1_connection) == before


@pytest.mark.parametrize(
    "payload", [b'{"song":"\\ud800"}', b'{"song":"ok","\\ud800":"x"}', b'{"song":']
)
def test_invalid_unicode_json_is_rejected_without_server_error(m1_client, m1_connection, payload):
    a = profile(m1_client)
    before = snapshot(m1_connection)

    response = m1_client.post(
        LIBRARY,
        headers={**auth(a), "Content-Type": "application/json"},
        content=payload,
    )

    assert response.status_code == 422
    assert all(set(item) == {"type", "loc", "msg"} for item in response.json()["detail"])
    assert snapshot(m1_connection) == before


def test_sql_like_song_is_stored_as_text(m1_client, m1_connection):
    a = profile(m1_client)
    payload = "'); DELETE FROM users; --"
    saved = song(m1_client, a, payload)

    assert m1_client.get(LIBRARY, headers=auth(a)).json() == [saved]
    assert m1_connection.scalar(select(User.id).where(User.id == UUID(a["id"]))) is not None


def test_auth_database_failure_denies_access_without_internal_details(m1_client, m1_connection):
    a = profile(m1_client)
    saved = song(m1_client, a)
    before = snapshot(m1_connection)

    def unavailable():
        raise OperationalError("private SQL", {}, Exception("private driver details"))

    m1_client.app.dependency_overrides[get_auth_db] = unavailable
    for method, path, kwargs in [
        ("GET", LIBRARY, {}),
        ("POST", LIBRARY, {"json": {"song": "Песня"}}),
        ("DELETE", LIBRARY + "/" + saved["id"], {}),
    ]:
        response = m1_client.request(method, path, headers=auth(a), **kwargs)
        assert response.status_code == 503
        assert response.json() == {"detail": "Database is not available"}
    assert snapshot(m1_connection) == before


def test_insert_failure_rolls_back_actual_insert_and_hides_driver_details(m1_client, m1_connection):
    a = profile(m1_client)
    before = snapshot(m1_connection)

    def fail_after_insert(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO saved_songs"):
            raise OperationalError("private SQL", {}, Exception("private driver details"))

    event.listen(m1_connection, "after_cursor_execute", fail_after_insert)
    try:
        response = m1_client.post(LIBRARY, headers=auth(a), json={"song": "Песня"})
    finally:
        event.remove(m1_connection, "after_cursor_execute", fail_after_insert)

    assert response.status_code == 503
    assert response.json() == {"detail": "Database is not available"}
    assert snapshot(m1_connection) == before


@pytest.mark.parametrize("bad_value", ["", "a" * 201])
def test_migrated_database_enforces_song_length(m1_client, m1_connection, bad_value):
    a = profile(m1_client)
    before = snapshot(m1_connection)

    with pytest.raises(DBAPIError), m1_connection.begin_nested():
        m1_connection.execute(
            insert(SavedSong).values(id=uuid4(), owner_id=UUID(a["id"]), song=bad_value)
        )

    assert snapshot(m1_connection) == before


def test_migrated_database_rejects_nonexistent_owner(m1_connection):
    before = snapshot(m1_connection)

    with pytest.raises(DBAPIError), m1_connection.begin_nested():
        m1_connection.execute(insert(SavedSong).values(id=uuid4(), owner_id=uuid4(), song="Песня"))

    assert snapshot(m1_connection) == before
