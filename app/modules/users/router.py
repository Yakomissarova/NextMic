from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.users.schemas import ProfileCreate, ProfileCreated
from app.modules.users.service import create_profile

router = APIRouter(prefix="/api/v1/profiles", tags=["profiles"])


@router.post("", status_code=status.HTTP_201_CREATED, response_model=ProfileCreated)
def register_profile(
    db: Annotated[Session, Depends(get_db)],
    response: Response,
    payload: ProfileCreate | None = None,
) -> ProfileCreated:
    """Создать профиль без входа. Сохраните токен: повторная выдача не предусмотрена."""
    response.headers["Cache-Control"] = "no-store"
    return create_profile(db)
