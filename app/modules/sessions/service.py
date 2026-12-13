from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.modules.sessions.access import lock_request, next_position, session_for_member
from app.modules.sessions.models import KaraokeSession, Participant, SongAnswer, SongRequest
from app.modules.sessions.schemas import (
    AnswerRead,
    ParticipantRead,
    RequestRead,
    SessionCreate,
    SessionJoin,
    SessionRead,
)


def create(db: Session, user_id: UUID, payload: SessionCreate) -> SessionRead:
    with db.begin():
        room = KaraokeSession(title=payload.title, max_performers=payload.max_performers)
        db.add(room)
        db.flush()
        db.add(
            Participant(session_id=room.id, user_id=user_id, role="HOST", nickname=payload.nickname)
        )
        db.flush()
        return SessionRead.model_validate(room)


def join(db: Session, user_id: UUID, payload: SessionJoin) -> ParticipantRead:
    with db.begin():
        room = db.scalar(
            select(KaraokeSession)
            .where(KaraokeSession.join_code == payload.join_code)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if room is None:
            raise HTTPException(404, "Session not found")
        if room.state == "FINISHED":
            raise HTTPException(409, "Session is finished")
        participant = db.scalar(
            select(Participant).where(
                Participant.session_id == room.id, Participant.user_id == user_id
            )
        )
        if participant is None:
            participant = Participant(
                session_id=room.id, user_id=user_id, role="MEMBER", nickname=payload.nickname
            )
            db.add(participant)
            db.flush()
        return ParticipantRead.model_validate(participant)


def read(db: Session, session_id: UUID, user_id: UUID) -> SessionRead:
    with db.begin():
        return SessionRead.model_validate(session_for_member(db, session_id, user_id, write=False))


def participants(db: Session, session_id: UUID, user_id: UUID) -> list[ParticipantRead]:
    with db.begin():
        session_for_member(db, session_id, user_id, write=False)
        rows = db.scalars(
            select(Participant).where(Participant.session_id == session_id).order_by(Participant.id)
        )
        return [ParticipantRead.model_validate(row) for row in rows]


def change_state(db: Session, session_id: UUID, user_id: UUID, finishing: bool) -> SessionRead:
    with db.begin():
        room = session_for_member(db, session_id, user_id, write=True, host=True)
        required = "RUNNING" if finishing else "CREATED"
        if room.state != required:
            raise HTTPException(409, "Invalid session transition")
        active = db.scalar(
            select(SongRequest.id)
            .where(
                SongRequest.session_id == session_id, SongRequest.state.in_(("CALLED", "SINGING"))
            )
            .limit(1)
        )
        if finishing and active is not None:
            raise HTTPException(409, "Performance already active")
        room.state = "FINISHED" if finishing else "RUNNING"
        return SessionRead.model_validate(room)


def _participant(db: Session, session_id: UUID, user_id: UUID) -> Participant:
    return db.scalars(
        select(Participant).where(
            Participant.session_id == session_id, Participant.user_id == user_id
        )
    ).one()


def add_request(db: Session, session_id: UUID, user_id: UUID, song: str) -> RequestRead:
    with db.begin():
        session_for_member(db, session_id, user_id, write=True)
        author = _participant(db, session_id, user_id)
        count = db.scalar(
            select(func.count())
            .select_from(SongRequest)
            .where(
                SongRequest.session_id == session_id,
                SongRequest.author_id == author.id,
                ~SongRequest.withdrawn,
                SongRequest.state.in_(("QUEUED", "CALLED", "SINGING")),
            )
        )
        if count is not None and count >= 10:
            raise HTTPException(409, "Request limit reached")
        request = SongRequest(
            session_id=session_id,
            author_id=author.id,
            song=song,
            position=next_position(db, session_id),
            state="QUEUED",
            withdrawn=False,
        )
        db.add(request)
        db.flush()
        return RequestRead.model_validate(request)


def _queued(request: SongRequest) -> None:
    if request.withdrawn or request.state != "QUEUED":
        raise HTTPException(409, "Request unavailable")


def edit_request(
    db: Session, session_id: UUID, user_id: UUID, request_id: UUID, song: str | None
) -> RequestRead:
    with db.begin():
        session_for_member(db, session_id, user_id, write=True)
        author = _participant(db, session_id, user_id)
        request = lock_request(db, session_id, request_id)
        if request.author_id != author.id:
            raise HTTPException(403, "Author required")
        _queued(request)
        if song is None:
            request.withdrawn = True
        elif song != request.song:
            request.song = song
            db.execute(
                delete(SongAnswer).where(
                    SongAnswer.session_id == session_id, SongAnswer.request_id == request_id
                )
            )
        return RequestRead.model_validate(request)


def answer(
    db: Session, session_id: UUID, user_id: UUID, request_id: UUID, choice: str
) -> AnswerRead:
    with db.begin():
        session_for_member(db, session_id, user_id, write=True)
        participant = _participant(db, session_id, user_id)
        request = lock_request(db, session_id, request_id)
        _queued(request)
        row = db.get(SongAnswer, (request_id, participant.id))
        if row is None:
            row = SongAnswer(
                session_id=session_id,
                request_id=request_id,
                participant_id=participant.id,
                choice=choice,
            )
            db.add(row)
        else:
            row.choice = choice
        db.flush()
        return AnswerRead.model_validate(row)
