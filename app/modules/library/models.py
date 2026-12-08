from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class SavedSong(Base):
    __tablename__ = "saved_songs"
    __table_args__ = (CheckConstraint("char_length(song) BETWEEN 1 AND 200", name="song_length"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    song: Mapped[str] = mapped_column(String(200), nullable=False)
