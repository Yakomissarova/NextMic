"""Регистрация моделей для Alembic. Таблицы определяются в своих модулях."""

from app.modules.library.models import SavedSong
from app.modules.users.models import User

__all__ = ["SavedSong", "User"]
