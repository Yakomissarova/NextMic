"""Регистрация моделей для Alembic."""

from app.modules.library.models import SavedSong
from app.modules.queue.models import Assignment, HistoryEvent, HistoryPerformer
from app.modules.sessions.models import KaraokeSession, Participant, SongAnswer, SongRequest
from app.modules.users.models import User

__all__ = [
    "SavedSong",
    "User",
    "KaraokeSession",
    "Participant",
    "SongAnswer",
    "SongRequest",
    "Assignment",
    "HistoryEvent",
    "HistoryPerformer",
]
