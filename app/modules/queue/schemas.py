from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Skip(Command):
    refused_ids: list[UUID] = Field(min_length=1)

    @field_validator("refused_ids")
    @classmethod
    def distinct(cls, ids: list[UUID]) -> list[UUID]:
        if len(set(ids)) != len(ids):
            raise ValueError("Duplicate participant")
        return ids


class QueueItem(BaseModel):
    request_id: UUID
    song: str
    state: str
    position: int
    performer_ids: list[UUID]


class Event(BaseModel):
    id: UUID
    request_id: UUID
    song: str
    event_type: str
    occurred_at: datetime
    performer_ids: list[UUID]
    refused_ids: list[UUID]
