from uuid import UUID, uuid4

import pytest
from sqlalchemy import event, select, update
from sqlalchemy.exc import OperationalError

from app.modules.queue.models import Assignment, HistoryEvent, HistoryPerformer
from app.modules.sessions.models import KaraokeSession, Participant, SongAnswer, SongRequest

pytestmark = pytest.mark.integration
BASE = "/api/v1/sessions"


def profile(client):
    response = client.post("/api/v1/profiles")
    assert response.status_code == 201
    return response.json()


def auth(user):
    return {"Authorization": "Bearer " + user["access_token"]}


def create(client, host):
    response = client.post(
        BASE,
        headers=auth(host),
        json={"title": "  Вечер  ", "nickname": "  Ведущий  ", "max_performers": 2},
    )
    assert response.status_code == 201, response.text
    assert response.headers["cache-control"] == "no-store"
    return response.json()


def propose(client, room, user, song="Песня"):
    response = client.post(f"{BASE}/{room['id']}/requests", headers=auth(user), json={"song": song})
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture
def world(m1_client):
    host, member, outsider = [profile(m1_client) for _ in range(3)]
    room = create(m1_client, host)
    response = m1_client.post(
        BASE + "/join",
        headers=auth(member),
        json={"join_code": room["join_code"], "nickname": "Участник"},
    )
    assert response.status_code == 200
    return host, member, outsider, room, response.json()


def snapshot(connection):
    tables = [
        KaraokeSession,
        Participant,
        SongRequest,
        SongAnswer,
        Assignment,
        HistoryEvent,
        HistoryPerformer,
    ]
    return [set(connection.execute(select(table.__table__))) for table in tables]


def test_member_can_continue_with_join_response_only(m1_client):
    host, member = profile(m1_client), profile(m1_client)
    invite = {"join_code": create(m1_client, host)["join_code"], "nickname": "Гость"}
    headers = auth(member)
    result = m1_client.post(BASE + "/join", headers=headers, json=invite)
    assert result.status_code == 200
    joined = result.json()
    assert set(joined) == {"id", "session_id", "nickname", "role"}
    prefix = f"{BASE}/{joined['session_id']}"
    assert m1_client.get(prefix + "/queue", headers=headers).json() == []
    song = m1_client.post(prefix + "/requests", headers=headers, json={"song": "Новая"})
    assert song.status_code == 201 and song.json()["author_id"] == joined["id"]
    assert m1_client.post(BASE + "/join", headers=headers, json=invite).json() == joined


def test_create_join_identity_and_one_participation(world, m1_client, m1_connection):
    host, member, _, room, person = world
    assert room["title"] == "Вечер"
    assert room["state"] == "CREATED"
    assert room["max_performers"] == 2
    people = m1_client.get(f"{BASE}/{room['id']}/participants", headers=auth(host)).json()
    assert {p["role"] for p in people} == {"HOST", "MEMBER"}
    assert next(p for p in people if p["role"] == "HOST")["nickname"] == "Ведущий"
    assert person["id"] != member["id"]
    before = snapshot(m1_connection)
    response = m1_client.post(
        BASE + "/join",
        headers=auth(member),
        json={"join_code": room["join_code"], "nickname": "Другое имя"},
    )
    assert response.json() == person
    assert snapshot(m1_connection) == before


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("GET", "", None),
        ("GET", "/participants", None),
        ("POST", "/start", {}),
        ("POST", "/finish", {}),
        ("POST", "/requests", {"song": "X"}),
        ("PATCH", "/requests/{rid}", {"song": "X"}),
        ("DELETE", "/requests/{rid}", None),
        ("PUT", "/requests/{rid}/answer", {"choice": "NO"}),
    ],
)
@pytest.mark.parametrize("actor,expected", [("outsider", 404), ("anonymous", 401)])
def test_protected_routes_deny_without_changes(
    world, m1_client, m1_connection, method, path, body, actor, expected
):
    host, _, outsider, room, _ = world
    song = propose(m1_client, room, host)
    before = snapshot(m1_connection)
    response = m1_client.request(
        method,
        f"{BASE}/{room['id']}" + path.format(rid=song["id"]),
        headers=auth(outsider) if actor == "outsider" else {},
        json=body,
    )
    assert response.status_code == expected, response.text
    assert snapshot(m1_connection) == before


@pytest.mark.parametrize("action", ["start", "finish"])
def test_member_and_host_elsewhere_cannot_command(world, m1_client, m1_connection, action):
    host, member, outsider, room, _ = world
    create(m1_client, member)
    create(m1_client, outsider)
    before = snapshot(m1_connection)
    for user, code in [(member, 403), (outsider, 404)]:
        response = m1_client.post(f"{BASE}/{room['id']}/{action}", headers=auth(user), json={})
        assert response.status_code == code
        assert snapshot(m1_connection) == before
    assert m1_client.get(f"{BASE}/{room['id']}", headers=auth(host)).status_code == 200


@pytest.mark.parametrize("field", ["role", "user_id", "state", "id", "max_performers"])
def test_join_rejects_identity_and_role_injection(world, m1_client, m1_connection, field):
    _, _, outsider, room, _ = world
    before = snapshot(m1_connection)
    response = m1_client.post(
        BASE + "/join",
        headers=auth(outsider),
        json={"join_code": room["join_code"], "nickname": "X", field: "HOST"},
    )
    assert response.status_code == 422
    assert snapshot(m1_connection) == before


@pytest.mark.parametrize(
    "field,value",
    [
        ("max_performers", 0),
        ("max_performers", True),
        ("max_performers", 1.5),
        ("title", " "),
        ("nickname", " "),
        ("title", "x" * 121),
        ("nickname", "x" * 81),
        ("title", "a\x00b"),
        ("role", "MEMBER"),
        ("user_id", "fake"),
    ],
)
def test_create_rejects_invalid_fields(world, m1_client, m1_connection, field, value):
    host, _, _, _, _ = world
    body = {"title": "X", "nickname": "X", "max_performers": 1, field: value}
    before = snapshot(m1_connection)
    response = m1_client.post(BASE, headers=auth(host), json=body)
    assert response.status_code == 422
    assert snapshot(m1_connection) == before


def test_request_author_and_answer_owner_from_token(world, m1_client, m1_connection):
    host, member, _, room, person = world
    song = propose(m1_client, room, member, "  Моя песня  ")
    assert song["author_id"] == person["id"]
    assert song["song"] == "Моя песня"
    assert song["state"] == "QUEUED" and song["withdrawn"] is False
    assert song["position"] == 1
    path = f"{BASE}/{room['id']}/requests/{song['id']}"
    for choice in ["SING", "LISTEN", "NO"]:
        response = m1_client.put(path + "/answer", headers=auth(member), json={"choice": choice})
        assert response.status_code == 200
        assert response.json() == {
            "request_id": song["id"],
            "participant_id": person["id"],
            "choice": choice,
        }
    assert len(m1_connection.execute(select(SongAnswer)).all()) == 1
    before = snapshot(m1_connection)
    assert m1_client.patch(path, headers=auth(host), json={"song": "Чужая"}).status_code == 403
    assert m1_client.delete(path, headers=auth(host)).status_code == 403
    assert (
        m1_client.put(
            path + "/answer",
            headers=auth(host),
            json={"choice": "NO", "participant_id": person["id"]},
        ).status_code
        == 422
    )
    assert snapshot(m1_connection) == before


def test_real_rename_resets_answers_but_noop_does_not(world, m1_client, m1_connection):
    host, member, _, room, _ = world
    song = propose(m1_client, room, member)
    path = f"{BASE}/{room['id']}/requests/{song['id']}"
    for user in [host, member]:
        assert (
            m1_client.put(path + "/answer", headers=auth(user), json={"choice": "SING"}).status_code
            == 200
        )
    assert m1_client.patch(path, headers=auth(member), json={"song": " Песня "}).status_code == 200
    assert len(m1_connection.execute(select(SongAnswer)).all()) == 2
    assert m1_client.patch(path, headers=auth(member), json={"song": "Новая"}).status_code == 200
    assert not m1_connection.execute(select(SongAnswer)).all()
    response = m1_client.delete(path, headers=auth(member))
    assert response.status_code == 200 and response.json()["withdrawn"] is True
    assert (
        m1_connection.scalar(select(SongRequest.song).where(SongRequest.id == UUID(song["id"])))
        == "Новая"
    )
    for method, suffix, body in [
        ("PATCH", "", {"song": "Еще"}),
        ("DELETE", "", None),
        ("PUT", "/answer", {"choice": "NO"}),
    ]:
        before = snapshot(m1_connection)
        assert (
            m1_client.request(method, path + suffix, headers=auth(member), json=body).status_code
            == 409
        )
        assert snapshot(m1_connection) == before


def test_limit_counts_active_and_excludes_withdrawn_completed(world, m1_client, m1_connection):
    host, member, _, room, _ = world
    songs = [propose(m1_client, room, member, f"Песня {i}") for i in range(10)]
    m1_connection.execute(
        update(SongRequest).where(SongRequest.id == UUID(songs[0]["id"])).values(state="CALLED")
    )
    before = snapshot(m1_connection)
    assert (
        m1_client.post(
            f"{BASE}/{room['id']}/requests", headers=auth(member), json={"song": "11"}
        ).status_code
        == 409
    )
    assert snapshot(m1_connection) == before
    propose(m1_client, room, host)
    assert (
        m1_client.delete(
            f"{BASE}/{room['id']}/requests/{songs[1]['id']}", headers=auth(member)
        ).status_code
        == 200
    )
    new = propose(m1_client, room, member)
    assert new["position"] == 12
    m1_connection.execute(
        update(SongRequest).where(SongRequest.id == UUID(songs[0]["id"])).values(state="COMPLETED")
    )
    propose(m1_client, room, member)


@pytest.mark.parametrize("state", ["CALLED", "SINGING", "COMPLETED"])
def test_cannot_change_nonqueued_request(world, m1_client, m1_connection, state):
    host, member, _, room, _ = world
    song = propose(m1_client, room, member)
    m1_connection.execute(
        update(SongRequest).where(SongRequest.id == UUID(song["id"])).values(state=state)
    )
    before = snapshot(m1_connection)
    path = f"{BASE}/{room['id']}/requests/{song['id']}"
    assert m1_client.patch(path, headers=auth(member), json={"song": "X"}).status_code == 409
    assert m1_client.delete(path, headers=auth(member)).status_code == 409
    assert (
        m1_client.put(path + "/answer", headers=auth(host), json={"choice": "NO"}).status_code
        == 409
    )
    assert snapshot(m1_connection) == before


def test_cross_session_request_and_extra_parameters_rejected(world, m1_client, m1_connection):
    host, member, _, room, _ = world
    other = create(m1_client, host)
    song = propose(m1_client, other, host)
    before = snapshot(m1_connection)
    path = f"{BASE}/{room['id']}/requests/{song['id']}"
    assert m1_client.patch(path, headers=auth(host), json={"song": "X"}).status_code == 404
    assert (
        m1_client.put(path + "/answer", headers=auth(member), json={"choice": "SING"}).status_code
        == 404
    )
    assert (
        m1_client.post(f"{BASE}/{room['id']}/start?role=HOST", headers=auth(host)).status_code
        == 422
    )
    assert snapshot(m1_connection) == before


def test_full_api_journey_and_read_only_finished(world, m1_client, m1_connection):
    host, member, outsider, room, _ = world
    prefix = f"{BASE}/{room['id']}"
    song = propose(m1_client, room, member)
    assert (
        m1_client.put(
            prefix + f"/requests/{song['id']}/answer", headers=auth(member), json={"choice": "SING"}
        ).status_code
        == 200
    )
    assert m1_client.post(prefix + "/finish", headers=auth(host)).status_code == 409
    assert m1_client.post(prefix + "/start", headers=auth(host)).json()["state"] == "RUNNING"
    assert m1_client.post(prefix + "/start", headers=auth(host)).status_code == 409
    called = m1_client.post(prefix + "/queue/next", headers=auth(host))
    assert called.status_code == 200
    assert m1_client.post(prefix + "/finish", headers=auth(host)).status_code == 409
    assert (
        m1_client.post(prefix + f"/queue/{song['id']}/start", headers=auth(host)).status_code == 200
    )
    assert m1_client.post(prefix + "/finish", headers=auth(host)).status_code == 409
    assert (
        m1_client.post(prefix + f"/queue/{song['id']}/complete", headers=auth(host)).status_code
        == 200
    )
    assert m1_client.post(prefix + "/finish", headers=auth(host)).json()["state"] == "FINISHED"
    history = m1_client.get(prefix + "/history", headers=auth(member)).json()
    assert len(history) == 1 and history[0]["song"] == song["song"]
    for path in ["", "/participants", "/queue", "/history"]:
        assert m1_client.get(prefix + path, headers=auth(member)).status_code == 200
        assert m1_client.get(prefix + path, headers=auth(outsider)).status_code == 404
    before = snapshot(m1_connection)
    assert (
        m1_client.post(prefix + "/requests", headers=auth(member), json={"song": "X"}).status_code
        == 409
    )
    assert (
        m1_client.post(
            BASE + "/join",
            headers=auth(outsider),
            json={"join_code": room["join_code"], "nickname": "X"},
        ).status_code
        == 409
    )
    assert m1_client.post(prefix + "/queue/next", headers=auth(host)).status_code == 409
    assert snapshot(m1_connection) == before


def test_rename_failure_rolls_back_song_and_answers(world, m1_client, m1_connection):
    _, member, _, room, _ = world
    song = propose(m1_client, room, member)
    path = f"{BASE}/{room['id']}/requests/{song['id']}"
    assert (
        m1_client.put(path + "/answer", headers=auth(member), json={"choice": "SING"}).status_code
        == 200
    )
    before = snapshot(m1_connection)

    def fail(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("DELETE FROM song_answers"):
            raise OperationalError("private SQL", {}, Exception("private details"))

    event.listen(m1_connection, "after_cursor_execute", fail)
    try:
        response = m1_client.patch(path, headers=auth(member), json={"song": "Новая"})
    finally:
        event.remove(m1_connection, "after_cursor_execute", fail)
    assert response.status_code == 503
    assert response.json() == {"detail": "Database is not available"}
    assert snapshot(m1_connection) == before


def test_missing_code_and_missing_session_same_404(world, m1_client):
    _, member, _, _, _ = world
    assert (
        m1_client.post(
            BASE + "/join", headers=auth(member), json={"join_code": "0" * 16, "nickname": "X"}
        ).status_code
        == 404
    )
    assert m1_client.get(f"{BASE}/{uuid4()}", headers=auth(member)).status_code == 404
