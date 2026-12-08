from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.library import service
from app.modules.library.schemas import SongCreate, SongRead
from app.modules.users.dependencies import CurrentUser

router = APIRouter(prefix="/api/v1/library", tags=["library"])
DbSession = Annotated[Session, Depends(get_db)]


@router.get("", response_model=list[SongRead])
def read_library(user: CurrentUser, db: DbSession, response: Response) -> list[SongRead]:
    response.headers["Cache-Control"] = "no-store"
    return [SongRead.model_validate(song) for song in service.list_songs(db, user.id)]


@router.post("", status_code=status.HTTP_201_CREATED, response_model=SongRead)
def create_song(
    payload: SongCreate, user: CurrentUser, db: DbSession, response: Response
) -> SongRead:
    response.headers["Cache-Control"] = "no-store"
    return SongRead.model_validate(service.add_song(db, user.id, payload.song))


@router.delete("/{song_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_song(song_id: UUID, user: CurrentUser, db: DbSession) -> Response:
    if not service.delete_song(db, user.id, song_id):
        # Не сообщаем, существует ли запись у другого владельца.
        raise HTTPException(status_code=404, detail="Song not found")
    return Response(status_code=204, headers={"Cache-Control": "no-store"})
