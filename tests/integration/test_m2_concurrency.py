from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from sqlalchemy import delete, event, func, select
from sqlalchemy.orm import Session
from test_m3 import TABLES, Room, real_client, wait_until_blocked

from app.modules.sessions.models import KaraokeSession, Participant, SongRequest
from app.modules.users.models import User

pytestmark = pytest.mark.integration


@pytest.fixture
def committed_room(database_engine):
    room = Room()
    with database_engine.begin() as connection:
        room.seed(connection)
    try:
        yield room
    finally:
        with database_engine.begin() as connection:
            for model in TABLES:
                connection.execute(delete(model).where(model.session_id == room.id))
            connection.execute(delete(KaraokeSession).where(KaraokeSession.id == room.id))
            connection.execute(delete(User).where(User.id.in_(room.users)))


@pytest.mark.parametrize(
    "method,suffix,body",
    [
        ("PATCH", "", {"song": "Смена во время вызова"}),
        ("DELETE", "", None),
        ("PUT", "/answer", {"choice": "NO"}),
    ],
)
def test_call_blocks_edit_withdraw_and_answer(
    database_engine, committed_room, method, suffix, body
):
    room = committed_room
    ready, release = Event(), Event()
    blocker = []

    def paused_session():
        with Session(database_engine, expire_on_commit=False) as db:

            def pause(session):
                from sqlalchemy import text

                session.flush()
                blocker.append(session.scalar(text("SELECT pg_backend_pid()")))
                ready.set()
                if not release.wait(15):
                    raise RuntimeError("No commit signal")

            event.listen(db, "before_commit", pause, once=True)
            yield db

    def stale_session():
        with Session(database_engine, expire_on_commit=False) as db:
            previous = db.get(SongRequest, room.songs[0])
            db.commit()
            assert previous.state == "QUEUED"
            yield db

    with (
        real_client(database_engine, paused_session) as first,
        real_client(database_engine, stale_session) as second,
        ThreadPoolExecutor(2) as pool,
    ):
        calling = pool.submit(room.send, first, "next")
        try:
            assert ready.wait(10)
            path = f"/api/v1/sessions/{room.id}/requests/{room.songs[0]}" + suffix
            changing = pool.submit(
                second.request,
                method,
                path,
                headers={"Authorization": "Bearer " + room.tokens[0]},
                json=body,
            )
            wait_until_blocked(database_engine, blocker[0])
            assert not changing.done()
        finally:
            release.set()
        assert calling.result(timeout=10).status_code == 200
        assert changing.result(timeout=10).status_code == 409
    with database_engine.connect() as connection:
        row = connection.execute(
            select(SongRequest.__table__).where(SongRequest.id == room.songs[0])
        ).one()
        assert row.song == "Песня 1" and row.state == "CALLED" and row.withdrawn is False


def test_parallel_requests_cannot_exceed_ten(database_engine, committed_room):
    room = committed_room
    path = f"/api/v1/sessions/{room.id}/requests"
    headers = {"Authorization": "Bearer " + room.tokens[0]}
    with real_client(database_engine) as first, real_client(database_engine) as second:
        for i in range(7):
            assert first.post(path, headers=headers, json={"song": str(i)}).status_code == 201
        with ThreadPoolExecutor(2) as pool:
            calls = [
                pool.submit(client.post, path, headers=headers, json={"song": "Еще"})
                for client in (first, second)
            ]
            assert sorted(call.result(timeout=10).status_code for call in calls) == [201, 409]
    with database_engine.connect() as connection:
        assert (
            connection.scalar(
                select(func.count())
                .select_from(SongRequest)
                .where(SongRequest.session_id == room.id, SongRequest.author_id == room.people[0])
            )
            == 10
        )


def test_parallel_join_creates_one_member(database_engine, committed_room):
    room = committed_room
    with Session(database_engine) as db:
        code = db.get(KaraokeSession, room.id).join_code
    headers = {"Authorization": "Bearer " + room.tokens[3]}
    with (
        real_client(database_engine) as first,
        real_client(database_engine) as second,
        ThreadPoolExecutor(2) as pool,
    ):
        calls = [
            pool.submit(
                client.post,
                "/api/v1/sessions/join",
                headers=headers,
                json={"join_code": code, "nickname": "Новый"},
            )
            for client in (first, second)
        ]
        responses = [call.result(timeout=10) for call in calls]
        assert [response.status_code for response in responses] == [200, 200]
        assert responses[0].json() == responses[1].json()
    with database_engine.connect() as connection:
        assert (
            connection.scalar(
                select(func.count())
                .select_from(Participant)
                .where(Participant.session_id == room.id, Participant.user_id == room.users[3])
            )
            == 1
        )


@pytest.mark.parametrize("first,second", [("finish", "queue/next"), ("queue/next", "finish")])
def test_finish_and_next_have_one_winner(database_engine, committed_room, first, second):
    """Одна команда удерживает запись до commit, другая видит старое RUNNING."""
    from sqlalchemy import text

    room = committed_room
    ready, release = Event(), Event()
    blocker = []

    def paused_session():
        with Session(database_engine, expire_on_commit=False) as db:

            def pause(session):
                session.flush()
                blocker.append(session.scalar(text("select pg_backend_pid()")))
                ready.set()
                if not release.wait(20):
                    raise RuntimeError("Commit signal missing")

            event.listen(db, "before_commit", pause, once=True)
            yield db

    def stale_session():
        with Session(database_engine, expire_on_commit=False) as db:
            previous = db.get(KaraokeSession, room.id)
            db.commit()
            assert previous.state == "RUNNING"
            yield db

    base = f"/api/v1/sessions/{room.id}/"
    headers = {"Authorization": "Bearer " + room.tokens[0]}
    with (
        real_client(database_engine, paused_session) as leader,
        real_client(database_engine, stale_session) as follower,
        real_client(database_engine) as reader,
        ThreadPoolExecutor(2) as pool,
    ):
        one = pool.submit(leader.post, base + first, headers=headers)
        try:
            assert ready.wait(10)
            two = pool.submit(follower.post, base + second, headers=headers)
            wait_until_blocked(database_engine, blocker[0])
            assert not two.done()
        finally:
            release.set()
        assert one.result(timeout=10).status_code == 200
        assert two.result(timeout=10).status_code == 409
        state = reader.get(base.rstrip("/"), headers=headers).json()["state"]
        queue = room.ok(reader, "queue")
        assert room.ok(reader, "history") == []
        assert len(queue) == 2
        if first == "finish":
            assert state == "FINISHED"
            assert all(item["state"] == "QUEUED" and not item["performer_ids"] for item in queue)
        else:
            assert state == "RUNNING"
            assert queue[0]["state"] == "CALLED"
            assert set(queue[0]["performer_ids"]) == set(map(str, room.people[1:]))
            assert queue[1]["state"] == "QUEUED" and not queue[1]["performer_ids"]
