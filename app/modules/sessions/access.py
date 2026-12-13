"""Вызывается внутри транзакции сервиса. Сначала сессия, затем заявка."""

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.sessions.models import KaraokeSession, Participant, SongRequest


def session_for_member(
    db: Session, session_id: UUID, user_id: UUID, *, write: bool, host: bool = False
) -> KaraokeSession:
    room = db.scalar(
        select(KaraokeSession)
        .where(KaraokeSession.id == session_id)
        .with_for_update(read=not write)
        .execution_options(populate_existing=True)
    )
    role = db.scalar(
        select(Participant.role).where(
            Participant.session_id == session_id, Participant.user_id == user_id
        )
    )
    if room is None or role is None:
        raise HTTPException(404, "Session not found")
    if host and role != "HOST":
        raise HTTPException(403, "Host required")
    if write and room.state == "FINISHED":
        raise HTTPException(409, "Session is finished")
    return room


def lock_request(db: Session, session_id: UUID, request_id: UUID) -> SongRequest:
    request = db.scalar(
        select(SongRequest)
        .where(SongRequest.session_id == session_id, SongRequest.id == request_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if request is None:
        raise HTTPException(404, "Request not found")
    return request


def next_position(db: Session, session_id: UUID) -> int:
    last = db.scalar(
        select(func.max(SongRequest.position)).where(SongRequest.session_id == session_id)
    )
    return (last or 0) + 1
