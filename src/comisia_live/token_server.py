from __future__ import annotations

import base64
import hashlib
import hmac
import json
import mimetypes
import random
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from .anam import AnamError, create_anam_session
from .budget import budget_snapshot
from .config import Settings
from .gate import SessionGate
from .content import (PRESENTATION_SHEET_FIELDS, REALISTIC_TIMING, TEXT_ANALYSIS_CRITERIA,
                      choose_ethics_case, choose_unseen_text, ethics_case_context,
                      formal_opening, stage_transition, unseen_text_context)
from .grading import grade_conversations, grade_transcript
from .notes_photo import (NotesPhotoError, NotesPhotoStore, decode_photo_data_url,
                          notes_for_scoring)

FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def create_livekit_token(settings: Settings, room: str, identity: str, name: str = "Candidat") -> str:
    """Creează un JWT LiveKit HS256 fără dependențe externe.

    Tokenul include dispatch către agentul Comisia, ca frontendul să nu aibă
    nevoie de cheile LiveKit. Nu folosi serverul acesta public fără autentificare.
    """
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "iss": settings.livekit_api_key,
        "sub": identity,
        "name": name,
        "nbf": now - 10,
        "exp": now + 60 * 60,
        "video": {
            "roomJoin": True,
            "room": room,
            "canPublish": True,
            "canSubscribe": True,
            "canPublishData": True,
        },
        "roomConfig": {
            "agents": [
                {
                    "agentName": settings.agent_name,
                    "metadata": json.dumps({"product": "comisia", "language": "ro"}),
                }
            ]
        },
    }
    signing_input = ".".join(
        [
            _b64url(json.dumps(header, separators=(",", ":")).encode()),
            _b64url(json.dumps(payload, separators=(",", ":")).encode()),
        ]
    )
    signature = hmac.new(
        settings.livekit_api_secret.encode(),
        signing_input.encode(),
        hashlib.sha256,
    ).digest()
    return f"{signing_input}.{_b64url(signature)}"


def is_authorized(authorization: str | None, access_code: str) -> bool:
    """Basic Auth cu parolă = codul de acces (utilizatorul e ignorat).

    Fără cod setat (rulare locală) totul e permis. Cu cod setat, fără
    header valid nu se servește nimic în afară de /api/health.
    """
    if not access_code:
        return True
    if not authorization or not authorization.startswith("Basic "):
        return False
    try:
        decoded = base64.b64decode(authorization[6:], validate=True).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return False
    _, _, password = decoded.partition(":")
    return hmac.compare_digest(password, access_code)


def _make_gate(settings: Settings) -> SessionGate:
    return SessionGate(
        max_concurrent=settings.max_concurrent_sessions,
        heartbeat_timeout_seconds=settings.session_heartbeat_timeout_seconds,
        expected_session_seconds=settings.expected_session_seconds,
    )


class Handler(BaseHTTPRequestHandler):
    settings = Settings.from_env()
    gate = _make_gate(settings)
    # Plafon de porniri Anam per bilet admis: fiecare pornire consumă minute
    # gratuite Anam + ElevenLabs, deci ruta nu e un robinet deschis.
    anam_starts: dict[str, int] = {}
    # Pozele notițelor din pregătirea în sala de așteptare; analiza scrisă
    # ajunge la comisie în copii la intrarea în sală (metodologia oficială).
    notes_photos = NotesPhotoStore()
    ANAM_MAX_STARTS_PER_TICKET = 40

    def _require_auth(self) -> bool:
        if is_authorized(self.headers.get("Authorization"), self.settings.access_code):
            return True
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="Comisia"')
        self.send_header("Content-Length", "0")
        self.end_headers()
        return False

    def do_GET(self) -> None:  # noqa: N802 - API http.server
        parsed = urlparse(self.path)
        if parsed.path != "/api/health" and not self._require_auth():
            return
        if parsed.path == "/api/health":
            self._json({"ok": True, "mock": self.settings.mock})
            return
        if parsed.path == "/api/config":
            self._json(
                {
                    "mock": self.settings.mock,
                    "agent_name": self.settings.agent_name,
                    "room_prefix": self.settings.room_prefix,
                    "livekit_url": self.settings.livekit_url,
                    "missing_live": self.settings.missing_live(),
                    "av_sync_ms": self.settings.av_sync_ms,
                    "text_prep_seconds": self.settings.text_prep_seconds,
                    "deliberation_seconds": self.settings.deliberation_seconds,
                    "realistic_timing": REALISTIC_TIMING,
                    "presentation_sheet_fields": list(PRESENTATION_SHEET_FIELDS),
                    "formal_opening": formal_opening(),
                    "transitions": {k: stage_transition(k) for k in ("text", "etica", "deliberare", "final")},
                    "anam": {
                        "enabled": self.settings.anam_enabled,
                        "mock": self.settings.mock,
                        "missing": self.settings.missing_anam(),
                        # Doar disponibilitatea feței, nu ID-urile/cheile.
                        "members": {
                            member_id: bool(avatar_id)
                            for member_id, avatar_id in self.settings.anam_avatars.items()
                        },
                    },
                    "session_gate": self.gate.snapshot(),
                    "simli": {
                        "enabled": self.settings.simli_enabled,
                        **budget_snapshot(
                            budget_usd=self.settings.simli_budget_usd,
                            rate_usd_per_min=self.settings.simli_rate_usd_per_min,
                            max_session_seconds=self.settings.simli_max_session_seconds,
                            state_file=self.settings.simli_budget_state_file or None,
                        ),
                    },
                }
            )
            return
        if parsed.path == "/api/session/status":
            ticket = parse_qs(parsed.query).get("ticket_id", [""])[0]
            status = self.gate.status(ticket)
            self._json(status.as_dict(), status=200 if status.state != "unknown" else 404)
            return
        if parsed.path == "/api/unseen-text":
            # Text la prima vedere extras aleatoriu (mock și live; nu consumă
            # minute). exclude=id1,id2 evită repetarea în aceeași sesiune.
            params = parse_qs(parsed.query)
            exclude = tuple(x for x in params.get("exclude", [""])[0].split(",") if x)
            seed_raw = params.get("seed", [""])[0]
            rng = random.Random(int(seed_raw)) if seed_raw.isdigit() else random.Random()
            case = choose_unseen_text(rng, exclude)
            self._json({
                "phase": "waiting_room",  # pregătire înainte de intrare, fără gate
                "gate_required": False,
                "prep_seconds": self.settings.text_prep_seconds,
                "text": {k: case[k] for k in ("id", "kind", "title", "text")},
                "themes": list(case.get("themes", ())),
                "criteria": list(TEXT_ANALYSIS_CRITERIA),
                "context_template": unseen_text_context(case),
            })
            return
        if parsed.path == "/api/ethics-case":
            # Speța se extrage abia la etapa eticii (nu e cunoscută înainte).
            params = parse_qs(parsed.query)
            seed_raw = params.get("seed", [""])[0]
            rng = random.Random(int(seed_raw)) if seed_raw.isdigit() else random.Random()
            case = choose_ethics_case(rng)
            self._json({"case": case, "context_template": ethics_case_context(case),
                        "transition": stage_transition("etica")})
            return
        if parsed.path == "/api/token":
            self._token(parsed.query)
            return
        self._static(parsed.path)

    def do_POST(self) -> None:  # noqa: N802 - API http.server
        if not self._require_auth():
            return
        parsed = urlparse(self.path)
        if parsed.path not in (
            "/api/session/acquire",
            "/api/session/heartbeat",
            "/api/session/release",
            "/api/anam/session-token",
            "/api/report",
            "/api/notes-photo",
        ):
            self.send_error(404)
            return
        body = self._read_json(max_bytes=12 * 1024 * 1024 if parsed.path == "/api/notes-photo" else 65536)
        if body is None:
            self._json({"error": "JSON invalid"}, status=400)
            return
        if parsed.path == "/api/notes-photo":
            self._notes_photo(body)
            return
        if parsed.path == "/api/report":
            self._report(body)
            return
        if parsed.path == "/api/anam/session-token":
            self._anam_session_token(body)
            return
        if parsed.path == "/api/session/acquire":
            client_id = str(body.get("client_id") or "")[:128] or None
            self._json(self.gate.acquire(client_id).as_dict())
            return
        ticket = str(body.get("ticket_id") or "")
        if not ticket:
            self._json({"error": "ticket_id lipsă"}, status=400)
            return
        if parsed.path == "/api/session/heartbeat":
            status = self.gate.heartbeat(ticket)
            self._json(status.as_dict(), status=200 if status.state != "unknown" else 404)
            return
        released = self.gate.release(ticket)
        self._json({"released": released, **self.gate.snapshot()})

    def _read_json(self, max_bytes: int = 65536) -> dict[str, object] | None:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return None
        if length <= 0 or length > max_bytes:
            return {} if length == 0 else None
        try:
            data = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return None
        return data if isinstance(data, dict) else None

    def _anam_session_token(self, body: dict[str, object]) -> None:
        """O sesiune Anam per tur de vorbire, pentru membrul cerut.

        Live: cere bilet admis în gate (nimeni peste sesiunea activă) și
        cheile din env. Membru fără avatar încă -> fallback pe loop, nu eroare.
        """
        if not self.settings.anam_enabled:
            self._json({"fallback": True, "reason": "anam_disabled"}, status=200)
            return
        member_id = str(body.get("member_id") or "")
        ticket = str(body.get("ticket_id") or "")
        if not self.settings.mock:
            if not ticket or not self.gate.is_admitted(ticket):
                self._json({"error": "Comisia e ocupată", "session_gate": self.gate.snapshot()}, status=409)
                return
            starts = self.anam_starts.get(ticket, 0)
            if starts >= self.ANAM_MAX_STARTS_PER_TICKET:
                self._json({"error": "Plafon de porniri Anam atins pentru sesiunea aceasta"}, status=429)
                return
            self.anam_starts[ticket] = starts + 1
        try:
            result = create_anam_session(
                self.settings,
                member_id,
                context_summary=str(body.get("context_summary") or ""),
            )
        except AnamError as error:
            self._json({"error": error.message}, status=error.status)
            return
        self._json(result)

    def _notes_photo(self, body: dict[str, object]) -> None:
        """Primește poza notițelor scrise de mână (data URL base64), din
        pregătirea în sala de așteptare. Stocare în memorie. La intrarea în
        sală, analiza scrisă (OCR real când există + notițe tastate) se predă
        comisiei în copii, ca în proba reală; înainte de intrare nu ajunge
        la comisie. OCR-ul mock nu inventează text (ocr_text gol).
        """
        try:
            photo = decode_photo_data_url(
                str(body.get("image_data_url") or ""),
                filename=str(body.get("filename") or ""),
            )
        except NotesPhotoError as error:
            self._json({"error": str(error)}, status=400)
            return
        self.notes_photos.add(photo)
        self._json({"ok": True, "notes_photo": photo.public_dict(),
                    "ocr_status": "mock_placeholder", "ocr_text": "",
                    "note": "La intrarea în sală, copiile analizei scrise ajung la comisie, ca în proba reală."})

    def _report(self, body: dict[str, object]) -> None:
        """Raport 20/40/40 calculat în backend din transcript.

        Live: conversation_ids ElevenLabs, transcript luat server-side cu
        cheia din env, bilet admis în gate. Mock/test: transcript trimis de
        frontend (evenimentele SDK Anam), notat tot în backend.
        """
        conversation_ids = [str(x) for x in body.get("conversation_ids") or [] if str(x)]
        transcript = body.get("transcript")
        try:
            if conversation_ids and not self.settings.mock:
                ticket = str(body.get("ticket_id") or "")
                if not ticket or not self.gate.is_admitted(ticket):
                    self._json({"error": "Comisia e ocupată", "session_gate": self.gate.snapshot()}, status=409)
                    return
                report = grade_conversations(self.settings, conversation_ids)
                source = "elevenlabs"
            elif transcript:
                photo = self.notes_photos.get(str(body.get("notes_photo_id") or ""))
                notes_text, photo_meta = notes_for_scoring(str(body.get("text_notes") or ""), photo)
                report = grade_transcript(transcript, text_notes=notes_text)
                report["notes_photo"] = photo_meta
                # Depășirea timpului oficial de pregătire (30 min), marcată,
                # fără mutare forțată în coadă la expirare.
                try:
                    report["prep_overtime_seconds"] = max(0, int(body.get("prep_overtime_seconds") or 0))
                except (TypeError, ValueError):
                    report["prep_overtime_seconds"] = 0
                source = "frontend_transcript"
            elif conversation_ids:
                report = grade_conversations(self.settings, conversation_ids)
                source = "elevenlabs"
            else:
                self._json({"error": "Trimite conversation_ids sau transcript"}, status=400)
                return
        except AnamError as error:
            self._json({"error": error.message}, status=error.status)
            return
        self._json({"report": report, "source": source})

    def _token(self, query: str) -> None:
        if self.settings.mock:
            self._json({"mock": True, "message": "Mod mock: nu se emite token LiveKit."})
            return
        missing = self.settings.missing_live()
        if missing:
            self._json({"error": "Configurație live incompletă", "missing": missing}, status=503)
            return
        params = parse_qs(query)
        ticket = params.get("ticket_id", [""])[0]
        if not ticket or not self.gate.is_admitted(ticket):
            # Niciodată un token peste o sesiune activă: fără loc admis în
            # gate, candidatul rămâne în coadă, sesiunea în curs neatinsă.
            status = self.gate.status(ticket) if ticket else None
            self._json(
                {
                    "error": "Comisia e ocupată",
                    "session_gate": status.as_dict() if status else self.gate.snapshot(),
                },
                status=409,
            )
            return
        room = params.get("room", [f"{self.settings.room_prefix}-{uuid.uuid4().hex[:8]}"])[0]
        identity = params.get("identity", [f"candidat-{uuid.uuid4().hex[:8]}"])[0]
        token = create_livekit_token(self.settings, room=room, identity=identity)
        self._json(
            {
                "mock": False,
                "url": self.settings.livekit_url,
                "room": room,
                "identity": identity,
                "token": token,
            }
        )

    def _static(self, request_path: str) -> None:
        relative = unquote(request_path).lstrip("/") or "index.html"
        if relative.startswith("assets/"):
            candidate = (FRONTEND_DIR / "public" / relative).resolve()
            root = (FRONTEND_DIR / "public").resolve()
        else:
            candidate = (FRONTEND_DIR / relative).resolve()
            root = FRONTEND_DIR.resolve()
        if root not in candidate.parents and candidate != root:
            self.send_error(403)
            return
        if not candidate.is_file():
            self.send_error(404)
            return
        content_type = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
        data = candidate.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _json(self, payload: dict[str, object], status: int = 200) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args: object) -> None:
        print(f"{self.address_string()} - {format % args}")


def main() -> None:
    settings = Settings.from_env()
    Handler.settings = settings
    Handler.gate = _make_gate(settings)
    server = ThreadingHTTPServer((settings.host, settings.token_port), Handler)
    print(f"Comisia Live frontend: http://{settings.host}:{settings.token_port}")
    print("Mod mock activ." if settings.mock else "Mod live: tokenurile includ dispatch către agent.")
    server.serve_forever()


if __name__ == "__main__":
    main()
