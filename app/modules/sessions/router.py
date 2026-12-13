from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.sessions import service
from app.modules.sessions.schemas import (
    AnswerRead,
    AnswerWrite,
    Command,
    JoinRead,
    ParticipantRead,
    RequestRead,
    RequestWrite,
    SessionCreate,
    SessionJoin,
    SessionRead,
)
from app.modules.users.dependencies import CurrentUser


def private_response(request: Request, response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"
    if request.method != "GET" and request.query_params:
        raise HTTPException(422, "Unexpected query parameters")


router = APIRouter(
    prefix="/api/v1/sessions", tags=["sessions"], dependencies=[Depends(private_response)]
)
DbSession = Annotated[Session, Depends(get_db)]


@router.post("", status_code=201)
def create(payload: SessionCreate, user: CurrentUser, db: DbSession) -> SessionRead:
    return service.create(db, user.id, payload)


@router.post("/join")
def join(payload: SessionJoin, user: CurrentUser, db: DbSession) -> JoinRead:
    return service.join(db, user.id, payload)


@router.get("/{session_id}")
def read(session_id: UUID, user: CurrentUser, db: DbSession) -> SessionRead:
    return service.read(db, session_id, user.id)


@router.get("/{session_id}/participants")
def participants(session_id: UUID, user: CurrentUser, db: DbSession) -> list[ParticipantRead]:
    return service.participants(db, session_id, user.id)


@router.post("/{session_id}/start")
def start(
    session_id: UUID, user: CurrentUser, db: DbSession, payload: Command | None = None
) -> SessionRead:
    return service.change_state(db, session_id, user.id, False)


@router.post("/{session_id}/finish")
def finish(
    session_id: UUID, user: CurrentUser, db: DbSession, payload: Command | None = None
) -> SessionRead:
    return service.change_state(db, session_id, user.id, True)


@router.post("/{session_id}/requests", status_code=201)
def add_request(
    session_id: UUID, payload: RequestWrite, user: CurrentUser, db: DbSession
) -> RequestRead:
    return service.add_request(db, session_id, user.id, payload.song)


@router.patch("/{session_id}/requests/{request_id}")
def edit_request(
    session_id: UUID, request_id: UUID, payload: RequestWrite, user: CurrentUser, db: DbSession
) -> RequestRead:
    return service.edit_request(db, session_id, user.id, request_id, payload.song)


@router.delete("/{session_id}/requests/{request_id}")
def withdraw(session_id: UUID, request_id: UUID, user: CurrentUser, db: DbSession) -> RequestRead:
    return service.edit_request(db, session_id, user.id, request_id, None)


@router.put("/{session_id}/requests/{request_id}/answer")
def answer(
    session_id: UUID, request_id: UUID, payload: AnswerWrite, user: CurrentUser, db: DbSession
) -> AnswerRead:
    return service.answer(db, session_id, user.id, request_id, payload.choice)
