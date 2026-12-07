from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.modules.library.models import SavedSong


def list_songs(db: Session, owner_id: UUID) -> list[SavedSong]:
    with db.begin():
        return list(
            db.scalars(
                select(SavedSong).where(SavedSong.owner_id == owner_id).order_by(SavedSong.id)
            )
        )


def add_song(db: Session, owner_id: UUID, song: str) -> SavedSong:
    with db.begin():
        saved = SavedSong(owner_id=owner_id, song=song)
        db.add(saved)
        db.flush()
    return saved


def delete_song(db: Session, owner_id: UUID, song_id: UUID) -> bool:
    with db.begin():
        deleted_id = db.scalar(
            delete(SavedSong)
            .where(SavedSong.id == song_id, SavedSong.owner_id == owner_id)
            .returning(SavedSong.id)
        )
    return deleted_id is not None
