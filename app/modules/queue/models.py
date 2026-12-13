from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Identity,
    Index,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def participant_fk() -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["session_id", "participant_id"],
        ["participants.session_id", "participants.id"],
        ondelete="RESTRICT",
        onupdate="RESTRICT",
    )


def request_fk() -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["session_id", "request_id"],
        ["song_requests.session_id", "song_requests.id"],
        ondelete="RESTRICT",
        onupdate="RESTRICT",
    )


class Assignment(Base):
    __tablename__ = "assignments"
    __table_args__ = (request_fk(), participant_fk(), Index("ix_assignments_session", "session_id"))
    session_id: Mapped[UUID]
    request_id: Mapped[UUID] = mapped_column(primary_key=True)
    participant_id: Mapped[UUID] = mapped_column(primary_key=True)


class HistoryEvent(Base):
    __tablename__ = "history_events"
    __table_args__ = (
        request_fk(),
        UniqueConstraint("session_id", "id", name="uq_event_identity"),
        CheckConstraint("event_type IN ('COMPLETED','SKIPPED')", name="event_type"),
        Index(
            "one_completion_per_request",
            "request_id",
            unique=True,
            postgresql_where=text("event_type = 'COMPLETED'"),
        ),
        Index("ix_event_order", "session_id", "sequence", unique=True),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    session_id: Mapped[UUID]
    request_id: Mapped[UUID]
    song: Mapped[str] = mapped_column(String(200))
    event_type: Mapped[str] = mapped_column(String(10))
    sequence: Mapped[int] = mapped_column(BigInteger, Identity(always=True))
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class HistoryPerformer(Base):
    __tablename__ = "history_performers"
    __table_args__ = (
        participant_fk(),
        ForeignKeyConstraint(
            ["session_id", "history_event_id"],
            ["history_events.session_id", "history_events.id"],
            ondelete="RESTRICT",
            onupdate="RESTRICT",
        ),
        Index("ix_performers_session", "session_id"),
    )
    session_id: Mapped[UUID]
    history_event_id: Mapped[UUID] = mapped_column(primary_key=True)
    participant_id: Mapped[UUID] = mapped_column(primary_key=True)
    refused: Mapped[bool]
