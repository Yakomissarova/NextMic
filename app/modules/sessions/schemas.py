from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from app.modules.library.schemas import SongTitle, validate_storage_text

Title = Annotated[
    str,
    StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=120),
    AfterValidator(validate_storage_text),
]
Nickname = Annotated[
    str,
    StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=80),
    AfterValidator(validate_storage_text),
]
JoinCode = Annotated[
    str, StringConstraints(strict=True, strip_whitespace=True, pattern=r"^[0-9a-f]{16}$")
]


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SessionCreate(Command):
    title: Title
    nickname: Nickname
    max_performers: Annotated[int, Field(strict=True, ge=1, le=2147483647)]


class SessionJoin(Command):
    join_code: JoinCode
    nickname: Nickname


class SessionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    title: str
    join_code: str
    state: str
    max_performers: int


class ParticipantRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    nickname: str
    role: str


class JoinRead(ParticipantRead):
    session_id: UUID


class RequestWrite(Command):
    song: SongTitle


class RequestRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    author_id: UUID
    song: str
    position: int
    state: str
    withdrawn: bool


class AnswerWrite(Command):
    choice: Literal["SING", "LISTEN", "NO"]


class AnswerRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    request_id: UUID
    participant_id: UUID
    choice: str
