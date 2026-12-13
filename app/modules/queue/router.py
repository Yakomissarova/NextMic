from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.queue import service
from app.modules.queue.schemas import Command, Event, QueueItem, Skip
from app.modules.users.dependencies import CurrentUser


def private_response(request: Request, response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"
    if request.method == "POST" and request.query_params:
        raise HTTPException(422, "Unexpected query parameters")


router = APIRouter(
    prefix="/api/v1/sessions/{session_id}", tags=["queue"], dependencies=[Depends(private_response)]
)
DbSession = Annotated[Session, Depends(get_db)]


@router.get("/queue")
def read_queue(session_id: UUID, user: CurrentUser, db: DbSession) -> list[QueueItem]:
    return service.queue(db, session_id, user.id)


@router.get("/history")
def read_history(session_id: UUID, user: CurrentUser, db: DbSession) -> list[Event]:
    return service.history(db, session_id, user.id)


@router.post("/queue/next")
def call_next(
    session_id: UUID, user: CurrentUser, db: DbSession, payload: Command | None = None
) -> QueueItem:
    return service.call_next(db, session_id, user.id)


@router.post("/queue/{request_id}/start")
def start(
    session_id: UUID,
    request_id: UUID,
    user: CurrentUser,
    db: DbSession,
    payload: Command | None = None,
) -> QueueItem:
    return service.transition(db, session_id, user.id, request_id, "start")


@router.post("/queue/{request_id}/complete")
def complete(
    session_id: UUID,
    request_id: UUID,
    user: CurrentUser,
    db: DbSession,
    payload: Command | None = None,
) -> QueueItem:
    return service.transition(db, session_id, user.id, request_id, "complete")


@router.post("/queue/{request_id}/skip")
def skip(
    session_id: UUID, request_id: UUID, user: CurrentUser, db: DbSession, payload: Skip
) -> QueueItem:
    return service.transition(
        db, session_id, user.id, request_id, "skip", tuple(payload.refused_ids)
    )
