"""Общая часть схемы M2/M3. Контракт в docs/m3-contract.md."""

import secrets
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def new_join_code() -> str:
    return secrets.token_hex(8)


class KaraokeSession(Base):
    __tablename__ = "karaoke_sessions"
    __table_args__ = (
        CheckConstraint("state IN ('CREATED','RUNNING','FINISHED')", name="state"),
        CheckConstraint("max_performers >= 1", name="positive_limit"),
        CheckConstraint("char_length(title) BETWEEN 1 AND 120", name="title_length"),
        CheckConstraint("join_code ~ '^[0-9a-f]{16}$'", name="join_code_format"),
        UniqueConstraint("join_code", name="uq_session_join_code"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    state: Mapped[str] = mapped_column(String(10), default="CREATED")
    max_performers: Mapped[int]
    title: Mapped[str] = mapped_column(String(120), default="Встреча")
    join_code: Mapped[str] = mapped_column(String(16), default=new_join_code)


class Participant(Base):
    __tablename__ = "participants"
    __table_args__ = (
        UniqueConstraint("session_id", "id", name="uq_participant_identity"),
        UniqueConstraint("session_id", "user_id", name="uq_session_user"),
        CheckConstraint("role IN ('HOST','MEMBER')", name="role"),
        CheckConstraint("char_length(nickname) BETWEEN 1 AND 80", name="nickname_length"),
        Index(
            "one_host_per_session",
            "session_id",
            unique=True,
            postgresql_where=text("role = 'HOST'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(ForeignKey("karaoke_sessions.id", ondelete="RESTRICT"))
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    role: Mapped[str] = mapped_column(String(10), default="MEMBER")
    nickname: Mapped[str] = mapped_column(String(80), default="Участник")


class SongRequest(Base):
    __tablename__ = "song_requests"
    __table_args__ = (
        UniqueConstraint("session_id", "id", name="uq_request_identity"),
        UniqueConstraint("session_id", "position", name="uq_queue_position"),
        ForeignKeyConstraint(
            ["session_id", "author_id"],
            ["participants.session_id", "participants.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("char_length(song) BETWEEN 1 AND 200", name="song_length"),
        CheckConstraint("state IN ('QUEUED','CALLED','SINGING','COMPLETED')", name="state"),
        CheckConstraint("NOT withdrawn OR state = 'QUEUED'", name="withdrawn"),
        Index(
            "one_active_request_per_session",
            "session_id",
            unique=True,
            postgresql_where=text("state IN ('CALLED','SINGING')"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    session_id: Mapped[UUID]
    author_id: Mapped[UUID]
    song: Mapped[str] = mapped_column(String(200))
    position: Mapped[int] = mapped_column(BigInteger)
    state: Mapped[str] = mapped_column(String(10), default="QUEUED")
    withdrawn: Mapped[bool] = mapped_column(default=False)


class SongAnswer(Base):
    __tablename__ = "song_answers"
    __table_args__ = (
        ForeignKeyConstraint(
            ["session_id", "request_id"],
            ["song_requests.session_id", "song_requests.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["session_id", "participant_id"],
            ["participants.session_id", "participants.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("choice IN ('SING','LISTEN','NO')", name="choice"),
        Index("ix_answers_session", "session_id"),
    )
    session_id: Mapped[UUID]
    request_id: Mapped[UUID] = mapped_column(primary_key=True)
    participant_id: Mapped[UUID] = mapped_column(primary_key=True)
    choice: Mapped[str] = mapped_column(String(6))
