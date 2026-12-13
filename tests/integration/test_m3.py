"""SR-03, SR-05–07. До HTTP M2 общие входные данные создаются в PostgreSQL."""

import secrets
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from multiprocessing import get_context
from time import monotonic, sleep
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, event, insert, select, text, update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.main import create_app
from app.modules.queue.models import Assignment, HistoryEvent, HistoryPerformer
from app.modules.sessions.models import KaraokeSession, Participant, SongAnswer, SongRequest
from app.modules.users.dependencies import get_auth_db
from app.modules.users.models import User
from app.modules.users.service import hash_token

pytestmark = pytest.mark.integration
TABLES = (HistoryPerformer, HistoryEvent, Assignment, SongAnswer, SongRequest, Participant)


@dataclass
class Room:
    id: UUID = field(default_factory=uuid4)
    users: list = field(default_factory=lambda: [uuid4() for _ in range(4)])
    tokens: list = field(default_factory=lambda: [secrets.token_urlsafe(32) for _ in range(4)])
    people: list = field(default_factory=lambda: [uuid4() for _ in range(3)])
    songs: list = field(default_factory=lambda: [uuid4(), uuid4()])

    def seed(self, db):
        db.execute(
            insert(User),
            [
                dict(id=uid, token_hash=hash_token(tok))
                for uid, tok in zip(self.users, self.tokens, strict=True)
            ],
        )
        db.execute(insert(KaraokeSession).values(id=self.id, state="RUNNING", max_performers=2))
        db.execute(
            insert(Participant),
            [
                dict(
                    id=pid,
                    user_id=self.users[i],
                    session_id=self.id,
                    role="HOST" if i == 0 else "MEMBER",
                )
                for i, pid in enumerate(self.people)
            ],
        )
        db.execute(
            insert(SongRequest),
            [
                dict(
                    id=rid,
                    session_id=self.id,
                    author_id=self.people[0],
                    position=i + 1,
                    song=f"Песня {i + 1}",
                )
                for i, rid in enumerate(self.songs)
            ],
        )
        db.execute(
            insert(SongAnswer),
            [
                dict(session_id=self.id, request_id=rid, participant_id=pid, choice=choice)
                for rid, votes in zip(
                    self.songs, [["LISTEN", "SING", "SING"], ["SING", "NO", "SING"]], strict=True
                )
                for pid, choice in zip(self.people, votes, strict=True)
            ],
        )

    def send(self, client, action, *, actor=0, rid=None, payload=None, token=None):
        headers = {"Authorization": "Bearer " + (token or self.tokens[actor])} if actor >= 0 else {}
        base = f"/api/v1/sessions/{self.id}"
        if action in ("history", "queue"):
            return client.get(f"{base}/{action}", headers=headers)
        path = "next" if action == "next" else f"{rid or self.songs[0]}/{action}"
        if action == "skip" and payload is None:
            payload = {"refused_ids": [str(self.people[1])]}
        return client.post(f"{base}/queue/{path}", headers=headers, json=payload)

    def ok(self, client, action, **kw):
        response = self.send(client, action, **kw)
        assert response.status_code == 200, response.text
        assert response.headers["cache-control"] == "no-store"
        return response.json()

    def snapshot(self, db):
        return [
            set(db.execute(select(model.__table__).where(model.session_id == self.id)))
            for model in TABLES
        ] + [set(db.execute(select(KaraokeSession.__table__).where(KaraokeSession.id == self.id)))]


@pytest.fixture
def room(m1_connection):
    room = Room()
    room.seed(m1_connection)
    return room


def test_duet_and_credits_drive_next_call(room, m1_client, m1_connection):
    client = m1_client
    called = room.ok(client, "next")
    assert called["state"] == "CALLED"
    singers = sorted(map(str, room.people[1:]))
    assert called["performer_ids"] == singers
    assert room.ok(client, "start") == dict(called, state="SINGING")
    assert room.ok(client, "complete") == dict(called, state="COMPLETED")
    history = room.ok(client, "history", actor=1)
    assert len(history) == 1
    assert history[0]["event_type"] == "COMPLETED"
    assert history[0]["performer_ids"] == singers
    assert history[0]["refused_ids"] == []
    assert history[0]["song"] == called["song"]
    # Добавляем третьего желающего и проверяем фактический зачёт из истории.
    m1_connection.execute(
        update(SongAnswer).where(SongAnswer.request_id == room.songs[1]).values(choice="SING")
    )
    second = room.ok(client, "next")
    assert second["request_id"] == str(room.songs[1])
    assert set(second["performer_ids"]) == {str(room.people[0]), min(singers)}


def test_skip_positions_refusals_and_snapshot(room, m1_client, m1_connection):
    client = m1_client
    old_answers = room.snapshot(m1_connection)[3]
    first = room.ok(client, "next")
    skipped = room.ok(client, "skip")
    assert skipped == dict(first, state="QUEUED", position=3, performer_ids=[])
    assert room.ok(client, "queue", actor=1)[-1] == skipped
    assert room.snapshot(m1_connection)[3] == old_answers
    second = room.ok(client, "next")
    assert second["request_id"] == str(room.songs[1])
    room.ok(client, "skip", rid=room.songs[1], payload={"refused_ids": second["performer_ids"]})
    room.ok(client, "next")
    room.ok(client, "skip")
    history = room.ok(client, "history")
    assert [row["event_type"] for row in history] == ["SKIPPED"] * 3
    assert history[0]["refused_ids"] == history[2]["refused_ids"] == [str(room.people[1])]
    assert history[0]["performer_ids"] == first["performer_ids"]
    assert history[1]["refused_ids"] == second["performer_ids"]
    m1_connection.execute(
        update(SongRequest)
        .where(SongRequest.id == room.songs[0])
        .values(song="Другая", withdrawn=True)
    )
    assert room.ok(client, "history") == history
    assert len(room.ok(client, "queue")) == 1


@pytest.mark.parametrize(
    ("state", "actions"),
    [
        ("QUEUED", ["start", "complete", "skip"]),
        ("CALLED", ["next", "complete"]),
        ("SINGING", ["next", "start", "skip"]),
        ("COMPLETED", ["start", "complete", "skip"]),
    ],
)
def test_forbidden_transitions(room, m1_client, m1_connection, state, actions):
    for action in ["next", "start", "complete"][
        : ["QUEUED", "CALLED", "SINGING", "COMPLETED"].index(state)
    ]:
        room.ok(m1_client, action)
    before = room.snapshot(m1_connection)
    for action in actions:
        assert room.send(m1_client, action).status_code == 409
        assert room.snapshot(m1_connection) == before


@pytest.mark.parametrize("action", ["history", "queue", "next", "start", "skip", "complete"])
def test_scope_and_roles(room, m1_client, m1_connection, action):
    other = Room()
    other.seed(m1_connection)
    read = action in ("history", "queue")
    for session in [room, other]:
        if action not in ("next",):
            session.ok(m1_client, "next")
        if action == "complete":
            session.ok(m1_client, "start")
        if read:
            session.ok(m1_client, "skip")
    for state in ["RUNNING", "CREATED", "FINISHED"]:
        m1_connection.execute(
            update(KaraokeSession).where(KaraokeSession.id == room.id).values(state=state)
        )
        before = room.snapshot(m1_connection)
        foreign = other.snapshot(m1_connection)
        assert room.send(m1_client, action, actor=-1).status_code == 401
        assert room.send(m1_client, action, token="x" * 43).status_code == 401
        assert room.send(m1_client, action, token=other.tokens[0]).status_code == 404
        assert room.send(m1_client, action, actor=1).status_code == (200 if read else 403)
        if state != "RUNNING" or read:
            assert room.send(m1_client, action).status_code == (200 if read else 409)
        elif action != "next":
            assert room.send(m1_client, action, rid=other.songs[0]).status_code == 404
        if not read:
            for name in ("role", "user_id", "state", "performer_ids"):
                assert room.send(m1_client, action, payload={name: "HOST"}).status_code == 422
        assert room.snapshot(m1_connection) == before
        assert other.snapshot(m1_connection) == foreign
    # Ведущий другой сессии присоединён как обычный участник.
    m1_connection.execute(insert(Participant).values(session_id=room.id, user_id=other.users[0]))
    m1_connection.execute(
        update(KaraokeSession).where(KaraokeSession.id == room.id).values(state="RUNNING")
    )
    assert room.send(m1_client, action, token=other.tokens[0]).status_code == (200 if read else 403)


def test_invalid_refusals(room, m1_client, m1_connection):
    room.ok(m1_client, "next")
    before = room.snapshot(m1_connection)
    pid = str(room.people[1])
    for ids in [[], [pid, pid], [pid, str(room.people[0])], [str(uuid4())], ["broken"]]:
        assert room.send(m1_client, "skip", payload={"refused_ids": ids}).status_code == 422
        assert room.snapshot(m1_connection) == before


def test_no_candidate(room, m1_client, m1_connection):
    m1_connection.execute(
        update(SongRequest).where(SongRequest.id == room.songs[0]).values(withdrawn=True)
    )
    m1_connection.execute(
        update(SongAnswer).where(SongAnswer.request_id == room.songs[1]).values(choice="LISTEN")
    )
    before = room.snapshot(m1_connection)
    assert room.send(m1_client, "next").status_code == 409
    assert room.snapshot(m1_connection) == before


@pytest.mark.parametrize("action", ["skip", "complete"])
def test_rollback_on_partial_history(room, m1_client, m1_connection, action):
    room.ok(m1_client, "next")
    if action == "complete":
        room.ok(m1_client, "start")
    before = room.snapshot(m1_connection)

    def fail(conn, cursor, statement, *args):
        if statement.startswith("INSERT INTO history_performers"):
            raise OperationalError("private", {}, Exception("private"))

    event.listen(m1_connection, "after_cursor_execute", fail)
    try:
        result = room.send(m1_client, action)
        assert result.status_code == 503 and "private" not in result.text
    finally:
        event.remove(m1_connection, "after_cursor_execute", fail)
    assert room.snapshot(m1_connection) == before
    room.ok(m1_client, action)
    assert len(room.ok(m1_client, "history")) == 1


def test_database_constraints_and_immutable_http_history(room, m1_client, m1_connection):
    room.ok(m1_client, "next")
    with pytest.raises(IntegrityError), m1_connection.begin_nested():
        m1_connection.execute(
            update(SongRequest).where(SongRequest.id == room.songs[1]).values(state="SINGING")
        )
    room.ok(m1_client, "start")
    room.ok(m1_client, "complete")
    saved = room.ok(m1_client, "history")[0]
    before = room.snapshot(m1_connection)
    with pytest.raises(IntegrityError), m1_connection.begin_nested():
        m1_connection.execute(
            insert(HistoryEvent).values(
                session_id=room.id, request_id=room.songs[0], song="Повтор", event_type="COMPLETED"
            )
        )
    with pytest.raises(IntegrityError), m1_connection.begin_nested():
        m1_connection.execute(
            insert(HistoryPerformer).values(
                session_id=room.id,
                history_event_id=UUID(saved["id"]),
                participant_id=room.people[1],
                refused=False,
            )
        )
    for token in room.tokens[:3]:
        for method in ["PUT", "PATCH", "DELETE"]:
            for suffix in ["", "/" + saved["id"]]:
                result = m1_client.request(
                    method,
                    f"/api/v1/sessions/{room.id}/history{suffix}",
                    headers={"Authorization": "Bearer " + token},
                    json={"song": "Изменение"},
                )
                assert result.status_code in (404, 405)
    assert room.snapshot(m1_connection) == before


def test_history_grants_under_runtime_role(room, m1_connection, m1_client):
    from sqlalchemy.exc import ProgrammingError

    from app.db.api_role import provision

    provision(m1_connection.connection.driver_connection, secrets.token_urlsafe(24))
    m1_connection.execute(text("SET LOCAL ROLE nextmic_api"))
    for action in ("next", "start", "complete"):
        room.ok(m1_client, action)
    before = room.snapshot(m1_connection)
    for table in ("history_events", "history_performers"):
        for statement in (
            f"UPDATE {table} SET session_id=session_id WHERE false",
            f"DELETE FROM {table} WHERE false",
            f"TRUNCATE {table}",
        ):
            with pytest.raises(ProgrammingError) as error, m1_connection.begin_nested():
                m1_connection.execute(text(statement))
            assert error.value.orig.sqlstate == "42501"
    assert room.snapshot(m1_connection) == before


@pytest.fixture
def committed_rooms(database_engine):
    # Внешний SAVEPOINT не подходит для нескольких подключений.
    rooms = Room(), Room()
    with database_engine.begin() as conn:
        for room in rooms:
            room.seed(conn)
    try:
        yield rooms
    finally:
        with database_engine.begin() as conn:
            for room in rooms:
                for model in TABLES:
                    conn.execute(delete(model).where(model.session_id == room.id))
                conn.execute(delete(KaraokeSession).where(KaraokeSession.id == room.id))
                conn.execute(delete(User).where(User.id.in_(room.users)))


def real_client(engine, override=None):
    app = create_app()

    def session():
        with Session(engine, expire_on_commit=False) as db:
            yield db

    app.dependency_overrides[get_auth_db] = session
    app.dependency_overrides[get_db] = override or session
    return TestClient(app)


def _first_process(url, room, action, pipe):
    # Останавливаем настоящую команду после записи, до COMMIT.
    engine = create_engine(url, isolation_level="READ COMMITTED")

    def pause(db):
        db.flush()
        pipe.send(db.scalar(text("select pg_backend_pid()")))
        if not pipe.poll(25) or not pipe.recv():
            raise OperationalError("rollback", {}, Exception("test"))

    def session():
        with Session(engine, expire_on_commit=False) as db:
            event.listen(db, "before_commit", pause, once=True)
            yield db

    try:
        with real_client(engine, session) as client:
            pipe.send(room.send(client, action).status_code)
    finally:
        engine.dispose()
        pipe.close()


def wait_until_blocked(engine, blocker):
    deadline = monotonic() + 10
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as observer:
        while monotonic() < deadline:
            waiting = observer.scalar(
                text("SELECT query FROM pg_stat_activity WHERE :pid=ANY(pg_blocking_pids(pid))"),
                dict(pid=blocker),
            )
            if waiting:
                assert "karaoke_sessions" in waiting and "FOR UPDATE" in waiting
                return
            sleep(0.02)
    pytest.fail("No session lock wait observed")


@pytest.mark.parametrize(
    ("first", "second", "commit", "expected"),
    [
        ("next", "next", True, "CALLED"),
        ("next", "next", False, "CALLED"),
        ("start", "skip", True, "SINGING"),
        ("complete", "complete", True, "COMPLETED"),
    ],
)
def test_two_processes_wait_and_refresh(
    database_engine, committed_rooms, first, second, commit, expected
):
    room, other = committed_rooms
    with real_client(database_engine) as client:
        if first != "next":
            room.ok(client, "next")
        if first == "complete":
            room.ok(client, "start")

        def stale_session():
            with Session(database_engine, expire_on_commit=False) as db:
                # Сохраняем сильную ссылку, чтобы identity map не потеряла старую строку.
                previous = db.get(SongRequest, room.songs[0])
                db.commit()
                assert previous.state != expected
                yield db

        ctx = get_context("spawn")
        parent, child = ctx.Pipe()
        worker = ctx.Process(target=_first_process, args=(database_engine.url, room, first, child))
        worker.start()
        child.close()
        try:
            assert parent.poll(25)
            blocker = parent.recv()
            with (
                real_client(database_engine, stale_session) as contender,
                ThreadPoolExecutor(2) as pool,
            ):
                future = pool.submit(room.send, contender, second)
                try:
                    wait_until_blocked(database_engine, blocker)
                    assert not future.done()
                    assert (
                        pool.submit(other.ok, client, "next").result(timeout=5)["state"] == "CALLED"
                    )
                finally:
                    parent.send(commit)
                assert future.result(timeout=10).status_code == (409 if commit else 200)
                assert parent.poll(10)
                assert parent.recv() == (200 if commit else 503)
        finally:
            parent.close()
            worker.join(timeout=10)
            if worker.is_alive():
                worker.terminate()
                worker.join()
        assert worker.exitcode == 0
        queue = room.ok(client, "queue")
        history = room.ok(client, "history")
        assert queue[-1]["state"] == "QUEUED" and not queue[-1]["performer_ids"]
        singers = sorted(map(str, room.people[1:]))
        if expected == "COMPLETED":
            assert len(queue) == len(history) == 1
            assert history[0]["event_type"] == expected and history[0]["performer_ids"] == singers
        else:
            assert len(queue) == 2 and not history
            assert queue[0]["state"] == expected and queue[0]["performer_ids"] == singers


@pytest.mark.parametrize("action", ["next", "complete"])
def test_simultaneous_commands(database_engine, committed_rooms, action):
    from threading import Barrier

    room, _ = committed_rooms
    start = Barrier(2)
    with real_client(database_engine) as client:
        if action == "complete":
            room.ok(client, "next")
            room.ok(client, "start")

        def attempt():
            start.wait(timeout=5)
            return room.send(client, action).status_code

        with ThreadPoolExecutor(2) as pool:
            futures = [pool.submit(attempt) for _ in range(2)]
            assert sorted(f.result(timeout=10) for f in futures) == [200, 409]
        queue = room.ok(client, "queue")
        history = room.ok(client, "history")
        assert len(history) == int(action == "complete")
        assert sum(row["state"] == "CALLED" for row in queue) == int(action == "next")


def test_solo_and_completed_excluded(room, m1_connection, m1_client):
    m1_connection.execute(
        update(KaraokeSession).where(KaraokeSession.id == room.id).values(max_performers=1)
    )
    m1_connection.execute(
        update(SongRequest).where(SongRequest.id == room.songs[1]).values(withdrawn=True)
    )
    assert room.ok(m1_client, "next")["performer_ids"] == [str(min(room.people[1:]))]
    room.ok(m1_client, "start")
    room.ok(m1_client, "complete")
    assert room.ok(m1_client, "queue") == []
    before = room.snapshot(m1_connection)
    assert room.send(m1_client, "next").status_code == 409
    assert room.snapshot(m1_connection) == before


def test_other_session_cannot_supply_a_singer(room, m1_connection):
    other = Room()
    other.seed(m1_connection)
    with pytest.raises(IntegrityError), m1_connection.begin_nested():
        m1_connection.execute(
            insert(SongAnswer).values(
                session_id=room.id,
                request_id=room.songs[0],
                participant_id=other.people[1],
                choice="SING",
            )
        )


def test_role_read_error_fails_closed(room, m1_client, m1_connection):
    before = room.snapshot(m1_connection)

    def unavailable(conn, cursor, statement, *args):
        if "SELECT participants.role" in statement:
            raise OperationalError("private", {}, Exception("private"))

    event.listen(m1_connection, "before_cursor_execute", unavailable)
    try:
        result = room.send(m1_client, "next")
        assert result.status_code == 503 and "private" not in result.text
    finally:
        event.remove(m1_connection, "before_cursor_execute", unavailable)
    assert room.snapshot(m1_connection) == before
