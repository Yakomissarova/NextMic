from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints


def validate_storage_text(value: str) -> str:
    if "\x00" in value:
        raise ValueError("Song must not contain NUL")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError("Song must be valid Unicode") from None
    return value


SongTitle = Annotated[
    str,
    StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=200),
    AfterValidator(validate_storage_text),
]


class SongCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    song: SongTitle


class SongRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    song: str
