import pytest
from pydantic import ValidationError

from app.modules.library.schemas import SongCreate


@pytest.mark.parametrize("song", ["a", "Я" * 200, "🎤" * 200, "  " + "a" * 200 + "\t"])
def test_song_title_accepts_boundaries_and_normalizes_before_length(song):
    assert SongCreate(song=song).song == song.strip()


@pytest.mark.parametrize("song", ["", " \t\n", "a" * 201, None, 12, False, [], "a\x00b", "\ud800"])
def test_song_title_rejects_invalid_text_and_types(song):
    with pytest.raises(ValidationError):
        SongCreate(song=song)
