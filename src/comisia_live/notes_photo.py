from __future__ import annotations

"""Poza notițelor scrise de mână la pregătirea textului la prima vedere.

Candidatul poate fotografia notițele în loc să tasteze, în sala de
așteptare, în timpul pregătirii scrise (30 de minute, înainte de intrarea
în sală). Ca în metodologia oficială (Regulament, Anexa 2), la intrarea în
sală copiile analizei scrise ajung la comisie: textul OCR extras din poză
(când furnizorul real e conectat) intră atunci în contextul comisiei,
împreună cu notițele tastate, ca membrii să întrebe și din analiza scrisă.
Înainte de intrare, poza/OCR nu ajung la comisie.

Stocare: în memorie, pe procesul serverului (test/mock). Producția va folosi
stocare privată cu retenție scurtă + consimțământ explicit.
OCR: interfață cu implementare mock clar marcată; furnizorul real de OCR se
conectează ulterior prin aceeași interfață, fără schimbări în flux.
"""

import base64
import hashlib
import re
import uuid
from dataclasses import dataclass, field

MAX_PHOTO_BYTES = 8 * 1024 * 1024  # 8 MB, suficient pentru o poză de telefon
ALLOWED_MIME = {"image/jpeg", "image/png", "image/webp"}

_MAGIC = {
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/webp": (b"RIFF",),  # + "WEBP" la offset 8, verificat separat
}


class NotesPhotoError(ValueError):
    pass


@dataclass
class NotesPhoto:
    photo_id: str
    mime: str
    size_bytes: int
    sha256: str
    filename: str = ""
    data: bytes = field(default=b"", repr=False)

    def public_dict(self) -> dict[str, object]:
        # Fără conținutul imaginii: doar metadate de confirmare.
        return {
            "photo_id": self.photo_id,
            "mime": self.mime,
            "size_bytes": self.size_bytes,
            "sha256": self.sha256[:16],
        }


class NotesPhotoStore:
    """Stocare în memorie, per proces. Cheia e un id opac, nu numele candidatului."""

    def __init__(self) -> None:
        self._photos: dict[str, NotesPhoto] = {}

    def add(self, photo: NotesPhoto) -> NotesPhoto:
        self._photos[photo.photo_id] = photo
        while len(self._photos) > 20:  # cele mai vechi poze cad, nu se adună în memorie
            self._photos.pop(next(iter(self._photos)))
        return photo

    def get(self, photo_id: str) -> NotesPhoto | None:
        return self._photos.get(photo_id or "")

    def __len__(self) -> int:
        return len(self._photos)


def decode_photo_data_url(data_url: str, filename: str = "") -> NotesPhoto:
    """Validează un data URL de imagine (jpeg/png/webp, max 8 MB, magic bytes)."""
    match = re.match(r"^data:(image/[a-z0-9.+-]+);base64,([A-Za-z0-9+/=\s]+)$", data_url or "")
    if not match:
        raise NotesPhotoError("Trimite imaginea ca data URL base64 (jpeg/png/webp).")
    mime = match.group(1).lower()
    if mime not in ALLOWED_MIME:
        raise NotesPhotoError(f"Format neacceptat: {mime}. Folosește jpeg, png sau webp.")
    try:
        data = base64.b64decode(match.group(2), validate=False)
    except (ValueError, base64.binascii.Error) as exc:  # type: ignore[attr-defined]
        raise NotesPhotoError("Imaginea nu a putut fi decodată.") from exc
    if not data:
        raise NotesPhotoError("Imagine goală.")
    if len(data) > MAX_PHOTO_BYTES:
        raise NotesPhotoError("Imaginea depășește 8 MB.")
    if not any(data.startswith(magic) for magic in _MAGIC[mime]):
        raise NotesPhotoError("Conținutul nu corespunde formatului declarat.")
    if mime == "image/webp" and data[8:12] != b"WEBP":
        raise NotesPhotoError("Conținutul nu corespunde formatului declarat.")
    return NotesPhoto(
        photo_id=uuid.uuid4().hex,
        mime=mime,
        size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        filename=(filename or "")[:120],
        data=data,
    )


class OcrEngine:
    """Interfața OCR: primește poza, întoarce textul notițelor."""

    status = "abstract"

    def extract_text(self, photo: NotesPhoto) -> str:  # pragma: no cover - interfață
        raise NotImplementedError


class MockOcrEngine(OcrEngine):
    """OCR MOCK — placeholder clar marcat, NU citește scrisul de mână.

    Înlocuit ulterior cu un furnizor real (vision/OCR) prin aceeași
    interfață. Până atunci, scorul text_analysis se bazează pe notițele
    tastate + prezentarea orală; poza e confirmată ca primită, nu notată
    pe conținut inventat.
    """

    status = "mock_placeholder"

    def extract_text(self, photo: NotesPhoto) -> str:
        return (
            "[OCR MOCK: poza notițelor a fost primită "
            f"({photo.mime}, {photo.size_bytes} octeți), dar textul scris de mână "
            "nu este încă extras automat.]"
        )


def notes_for_scoring(typed_notes: str, photo: NotesPhoto | None,
                      ocr: OcrEngine | None = None) -> tuple[str, dict[str, object]]:
    """Combină notițele tastate + textul OCR = analiza scrisă a candidatului.

    Întoarce (analiza_scrisă, metadate_poza). Analiza se predă comisiei în
    copii la intrarea în sală (context_summary după intrare) și e avută în
    vedere și la scor; înainte de intrare nu ajunge la comisie.
    """
    engine = ocr or MockOcrEngine()
    parts = [(typed_notes or "").strip()]
    meta: dict[str, object] = {"received": False}
    if photo is not None:
        ocr_text = engine.extract_text(photo)
        # Placeholderul mock nu umflă scorul: îl marcăm, dar scoring-ul îl
        # ignoră ca conținut (vezi scoring: liniile [OCR MOCK ...] nu contează
        # ca argumente). Cu OCR real, textul extras intră normal la scor.
        if engine.status != "mock_placeholder":
            parts.append(ocr_text)
        meta = {"received": True, "ocr_status": engine.status, **photo.public_dict()}
    return "\n".join(p for p in parts if p)[:4000], meta
