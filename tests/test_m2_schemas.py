import pytest
from pydantic import ValidationError

from app.modules.sessions.schemas import AnswerWrite, RequestWrite, SessionCreate, SessionJoin


@pytest.mark.parametrize("song", ["a", "Я" * 200, "🎤" * 200, "  Песня  "])
def test_request_text_boundaries(song):
    assert RequestWrite(song=song).song == song.strip()


@pytest.mark.parametrize("song", ["", " ", "x" * 201, "\ud800", "a\x00b", None, False])
def test_request_rejects_bad_text(song):
    with pytest.raises(ValidationError):
        RequestWrite(song=song)


@pytest.mark.parametrize("choice", ["SING", "LISTEN", "NO"])
def test_valid_choices(choice):
    assert AnswerWrite(choice=choice).choice == choice


@pytest.mark.parametrize("choice", ["sing", "", None, True, "HOST"])
def test_invalid_choices(choice):
    with pytest.raises(ValidationError):
        AnswerWrite(choice=choice)


def test_session_and_join_schemas_forbid_extra_fields():
    with pytest.raises(ValidationError):
        SessionCreate(title="X", nickname="X", max_performers=2, role="HOST")
    with pytest.raises(ValidationError):
        SessionJoin(join_code="a" * 16, nickname="X", user_id="other")
