import base64
import io
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from comisia_live.content import TEXTS, unseen_text_context
from comisia_live.notes_photo import NotesPhotoError, check_photo, read_notes

# JPEG minim valid ca magic bytes (conținutul nu e decodat ca imagine reală)
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64 + b"\xff\xd9"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def data_url(mime: str, raw: bytes) -> str:
    return f"data:{mime};base64," + base64.b64encode(raw).decode()


def test_valid_photo_passes():
    assert check_photo(data_url("image/jpeg", JPEG)) == data_url("image/jpeg", JPEG)


@pytest.mark.parametrize("bad", ["", "nu-e-data-url", data_url("image/gif", b"GIF89a"),
                                 data_url("image/jpeg", PNG), data_url("image/png", b"")])
def test_bad_photos_are_rejected(bad):
    with pytest.raises(NotesPhotoError):
        check_photo(bad)


def reply(text, sent=None):
    def opener(request, timeout):
        if sent is not None:
            sent.update(json.loads(request.data))
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": text}}]}).encode())
    return opener


def test_notes_are_read_from_the_photo():
    sent = {}
    photo = data_url("image/jpeg", JPEG)
    assert read_notes("k", "m", photo, opener=reply("Teza: legea [neclar] frică", sent)) == "Teza: legea [neclar] frică"
    assert sent["messages"][1]["content"][1]["image_url"]["url"] == photo


@pytest.mark.parametrize("text", ["FĂRĂ TEXT", "Fără text.", "[neclar]", ""])
def test_photo_without_text_is_refused(text):
    with pytest.raises(NotesPhotoError):
        read_notes("k", "m", "data:", opener=reply(text))


def test_written_analysis_reaches_the_committee_only_after_entry():
    before = unseen_text_context(TEXTS[0], written_analysis="analiza din poza", entered=False)
    after = unseen_text_context(TEXTS[0], written_analysis="analiza din poza", entered=True)
    assert "analiza din poza" not in before and "analiza din poza" in after
