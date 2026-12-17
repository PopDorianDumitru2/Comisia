import base64
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from comisia_live.content import TEXTS, unseen_text_context
from comisia_live.notes_photo import (
    MockOcrEngine,
    NotesPhotoError,
    NotesPhotoStore,
    decode_photo_data_url,
    notes_for_scoring,
)

# JPEG minim valid ca magic bytes (conținutul nu e decodat ca imagine reală)
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64 + b"\xff\xd9"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def data_url(mime: str, raw: bytes) -> str:
    return f"data:{mime};base64," + base64.b64encode(raw).decode()


def test_decode_valid_photo():
    photo = decode_photo_data_url(data_url("image/jpeg", JPEG), "notite.jpg")
    assert photo.mime == "image/jpeg" and photo.size_bytes == len(JPEG)
    assert photo.photo_id and len(photo.sha256) == 64
    assert "data" not in photo.public_dict()


def test_decode_rejects_bad_inputs():
    for bad in ("", "nu-e-data-url", data_url("image/gif", b"GIF89a"),
                data_url("image/jpeg", PNG),  # magic nu corespunde
                data_url("image/png", b"")):
        try:
            decode_photo_data_url(bad)
        except NotesPhotoError:
            continue
        raise AssertionError(f"trebuia respins: {bad[:40]}")


def test_store_roundtrip():
    store = NotesPhotoStore()
    photo = store.add(decode_photo_data_url(data_url("image/png", PNG)))
    assert store.get(photo.photo_id) is photo
    assert store.get("inexistent") is None


def test_mock_ocr_is_clearly_placeholder_and_does_not_inflate_score():
    photo = decode_photo_data_url(data_url("image/jpeg", JPEG))
    assert MockOcrEngine().status == "mock_placeholder"
    assert "OCR MOCK" in MockOcrEngine().extract_text(photo)
    text, meta = notes_for_scoring("teza mea", photo)
    assert text == "teza mea"  # placeholderul nu intră ca argument
    assert meta["received"] is True and meta["ocr_status"] == "mock_placeholder"


def test_photo_never_enters_commission_context():
    photo = decode_photo_data_url(data_url("image/jpeg", JPEG), "secret-notite.jpg")
    ctx = unseen_text_context(TEXTS[0])
    for marker in (photo.photo_id, photo.sha256[:16], "secret-notite", "OCR"):
        assert marker not in ctx
