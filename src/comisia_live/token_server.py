from __future__ import annotations

import base64
import hashlib
import hmac
import json
import mimetypes
import random
import re
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from .anam import AnamError, agent_signed_url, create_anam_session
from .simli_face import create_simli_session
from .budget import budget_snapshot
from .config import Settings
from .gate import SessionGate
from .content import (PRESENTATION_SHEET_FIELDS, REALISTIC_TIMING, TEXT_ANALYSIS_CRITERIA,
                      choose_ethics_case, choose_unseen_text, ethics_case_context,
                      formal_opening, stage_transition, unseen_text_context)
from .grading import grade_conversations, grade_transcript
from .interview import InterviewStore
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


def byte_range(header: str | None, size: int) -> tuple[int, ...] | None:
    """„bytes=a-b” -> (start, end) inclusiv; None = tot fișierul; () = în afara lui."""
    match = re.fullmatch(r"bytes=(\d*)-(\d*)", (header or "").strip())
    if not match or not any(match.groups()):
        return None
    first, last = match.groups()
    if not first:
        start, end = max(0, size - int(last)), size - 1
    else:
        start, end = int(first), min(int(last), size - 1) if last else size - 1
        if last and int(last) < start:
            return None
    return (start, end) if start <= end else ()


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
    return hmac.compare_digest(password.encode("utf-8"), access_code.encode("utf-8"))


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
    interviews = InterviewStore()
    improvise_times: list[float] = []
    IMPROVISE_PER_HOUR = 400  # plafon global, indiferent câte interviuri se deschid

    def _require_auth(self) -> bool:
        if is_authorized(self.headers.get("Authorization"), self.settings.access_code):
            return True
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="Comisia"')
        self.send_header("Content-Length", "0")
        self.end_headers()
        return False

    def do_GET(self) -> None:  # noqa: N802 - API http.server
        self._guarded(self._get)

    def do_POST(self) -> None:  # noqa: N802 - API http.server
        # Doar pagina noastră: altă pagină deschisă în același browser nu are
        # voie să pornească sesiuni plătite pe un server local.
        origin = self.headers.get("Origin")
        if origin and urlparse(origin).netloc != (self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or ""):
            self._json({"error": "Origine nepermisă"}, status=403)
            return
        self._guarded(self._post)

    def _guarded(self, handle) -> None:
        try:
            handle()
        except (ValueError, TypeError, OverflowError) as error:
            print(f"Cerere invalidă {self.path[:80]!r}: {type(error).__name__}: {error}")
            self._json({"error": "Cerere invalidă"}, status=400)

    def _get(self) -> None:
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
                    "face_provider": self.settings.face_provider,
                    # Cheia rămâne "anam" pentru frontendul existent, dar descrie
                    # furnizorul activ de fețe (COMISIA_FACE_PROVIDER).
                    "anam": self._faces_config(),
                    "faces": self._faces_config(),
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
            rng = random.Random(int(seed_raw)) if seed_raw.isdecimal() else random.Random()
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
            rng = random.Random(int(seed_raw)) if seed_raw.isdecimal() else random.Random()
            case = choose_ethics_case(rng)
            self._json({"case": case, "context_template": ethics_case_context(case),
                        "transition": stage_transition("etica")})
            return
        if parsed.path == "/api/token":
            self._token(parsed.query)
            return
        self._static(parsed.path)

    def _post(self) -> None:
        if not self._require_auth():
            return
        parsed = urlparse(self.path)
        if parsed.path not in (
            "/api/session/acquire",
            "/api/session/heartbeat",
            "/api/session/release",
            "/api/anam/session-token",
            "/api/face/session",
            "/api/report",
            "/api/notes-photo",
            "/api/interview/start",
            "/api/interview/answer",
            "/api/interview/improvise",
        ):
            self.send_error(404)
            return
        limit = {"/api/notes-photo": 12 * 1024 * 1024, "/api/report": 1024 * 1024}.get(parsed.path, 65536)
        if int(self.headers.get("Content-Length") or 0) > limit:
            self._json({"error": "Cererea este prea mare"}, status=413)
            return
        body = self._read_json(max_bytes=limit)
        if body is None:
            self._json({"error": "JSON invalid"}, status=400)
            return
        if parsed.path == "/api/interview/start":
            self._interview_start(body)
            return
        if parsed.path == "/api/interview/improvise":
            self._interview_improvise(body)
            return
        if parsed.path == "/api/interview/answer":
            self._interview_answer(body)
            return
        if parsed.path == "/api/notes-photo":
            self._notes_photo(body)
            return
        if parsed.path == "/api/report":
            self._report(body)
            return
        if parsed.path in ("/api/anam/session-token", "/api/face/session"):
            self._face_session(body)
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
        self.anam_starts.pop(ticket, None)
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

    def _faces_config(self) -> dict[str, object]:
        return {
            "provider": self.settings.face_provider,
            "enabled": self.settings.anam_enabled,
            "mock": self.settings.mock,
            "missing": self.settings.missing_faces(),
            # Doar disponibilitatea feței, nu ID-urile/cheile.
            "members": {member_id: bool(face_id) for member_id, face_id in self.settings.face_ids().items()},
        }

    def _face_session(self, body: dict[str, object]) -> None:
        """O sesiune de față per tur de vorbire, la furnizorul activ (Anam/Simli).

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
                self._json({"error": "Plafon de porniri ale fețelor atins pentru sesiunea aceasta"}, status=429)
                return
            self.anam_starts[ticket] = starts + 1
        try:
            create = create_simli_session if self.settings.face_provider == "simli" else create_anam_session
            result = create(
                self.settings,
                member_id,
                context_summary=str(body.get("context_summary") or ""),
                first_line=str(body.get("first_line") or ""),
                director_instruction=str(body.get("director_instruction") or ""),
            )
        except AnamError as error:
            self._json({"error": error.message}, status=error.status)
            return
        self._json(result)

    def _interview_start(self, body: dict[str, object]) -> None:
        """Intrarea în sală: fișa + textul extras + analiza scrisă ajung la
        comisie; directorul dă deschiderea formală a președintei. Nu consumă
        minute (doar logică locală); fețele se cer separat, pe gate."""
        sheet = body.get("sheet") if isinstance(body.get("sheet"), dict) else {}
        try:
            overtime = int(body.get("prep_overtime_seconds") or 0)
        except (TypeError, ValueError):
            overtime = 0
        interview_id, decision = self.interviews.start(
            sheet=sheet,
            text_id=str(body.get("text_id") or ""),
            written_analysis=str(body.get("written_analysis") or ""),
            prep_overtime_seconds=overtime,
        )
        self._json({"interview_id": interview_id, "decision": decision})

    def _interview_improvise(self, body: dict[str, object]) -> None:
        """Legătura text prin care membrul își formulează singur întrebarea."""
        member_id = str(body.get("member_id") or "")
        settings = self.settings
        interview_id = str(body.get("interview_id") or "")
        preview = None
        if body.get("answer"):
            if not settings.mock and not self.gate.is_admitted(str(body.get("ticket_id") or "")):
                self._json({"error": "Bilet inactiv"}, status=409)
                return
            preview = self.interviews.preview(interview_id, str(body["answer"]))
            if not preview or not preview["brief"]:
                self._json({"url": ""})
                return
        target = str(preview["member_id"]) if preview else member_id
        if settings.mock or not settings.elevenlabs_api_key or not settings.eleven_agents.get(target):
            self._json({"url": ""})  # se folosește întrebarea de rezervă
            return
        now = time.monotonic()
        self.improvise_times[:] = [t for t in self.improvise_times if now - t < 3600]
        if len(self.improvise_times) >= self.IMPROVISE_PER_HOUR:
            self._json({"url": ""})
            return
        self.improvise_times.append(now)
        if not self.interviews.may_improvise(interview_id, member_id):
            self._json({"error": "Membrul nu are cuvântul"}, status=409)
            return
        try:
            self._json({"url": agent_signed_url(settings, target), "decision": preview})
        except AnamError as error:
            self._json({"error": error.message}, status=error.status)

    def _interview_answer(self, body: dict[str, object]) -> None:
        """Răspunsul candidatului -> decizia următoare a directorului."""
        decision = self.interviews.answer(str(body.get("interview_id") or ""), str(body.get("text") or ""))
        if decision is None:
            self._json({"error": "Interviu necunoscut sau expirat"}, status=404)
            return
        self._json({"decision": decision})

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
        conversation_ids = [str(x) for x in (body.get("conversation_ids") if isinstance(body.get("conversation_ids"), list) else []) if str(x)]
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
        video = content_type.startswith("video/")
        # Safari redă video doar cu cereri parțiale (Range).
        part = byte_range(self.headers.get("Range"), len(data)) if video else None
        if part == ():
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{len(data)}")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send_response(206 if part else 200)
        if part:
            start, end = part
            self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
            data = data[start:end + 1]
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        if video:
            self.send_header("Accept-Ranges", "bytes")
        # Gesturile comisiei se reiau des: nu le descărcăm de fiecare dată.
        self.send_header("Cache-Control", "private, max-age=3600" if video else "no-store")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
            pass  # browserul a renunțat la clip

    def _json(self, payload: dict[str, object], status: int = 200) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args: object) -> None:
        print(f"{self.address_string()} - {format % args}")


def main() -> None:
    settings = Settings.from_env()
    if not settings.mock and not settings.access_code and settings.host not in ("127.0.0.1", "localhost", "::1"):
        raise SystemExit("Refuz să pornesc live pe o adresă publică fără COMISIA_ACCESS_CODE: oricine ar putea consuma minutele.")
    Handler.settings = settings
    Handler.gate = _make_gate(settings)
    server = ThreadingHTTPServer((settings.host, settings.token_port), Handler)
    print(f"Comisia Live frontend: http://{settings.host}:{settings.token_port}")
    print("Mod mock activ." if settings.mock else f"Mod live: furnizor de fețe {settings.face_provider}.")
    server.serve_forever()


if __name__ == "__main__":
    main()
