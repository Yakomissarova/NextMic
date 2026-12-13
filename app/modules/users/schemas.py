from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ProfileCreate(BaseModel):
    """Профиль анонимный: ID, роль и токен клиент не назначает."""

    model_config = ConfigDict(extra="forbid")


class ProfileCreated(BaseModel):
    id: UUID
    access_token: str
    token_type: Literal["bearer"] = "bearer"
