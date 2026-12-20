from __future__ import annotations

import base64
import gzip
import hashlib
import hmac
import html
import ipaddress
import json
import os
import random
import re
import signal
import sys
import threading
import time
import traceback
import uuid
from collections import deque
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from .anam import AnamError, create_anam_session
from .accounts import Accounts
from .simli_face import create_simli_session
from .firestore_ledger import open_ledger
from .billing import PACKS, TRIALS_PER_ADDRESS, BillingError, Ledger, checkout_icon, clean_code, create_checkout, fetch_checkout, new_code, read_webhook
from .budget import budget_snapshot
from .config import Settings
from .evaluator import apply_evaluation, ask_evaluator, case_file
from .gate import SessionGate
from .content import (PRESENTATION_SHEET_FIELDS, REALISTIC_TIMING, TEXT_ANALYSIS_CRITERIA,
                      choose_ethics_case, choose_unseen_text, ethics_case_context,
                      formal_opening, stage_transition, unseen_text_context)
from .grading import grade_conversations, grade_transcript, only_members
from .jurors import react
from .listening import listening_token
from .interview import InterviewStore
from .notes_photo import NotesPhotoError, check_photo, read_notes
from .withdrawal import Withdrawals

FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"
# Pagina de verificare a animațiilor: doar în modul mock, niciodată pe site.
DEV_PAGES = {name: FRONTEND_DIR.parent / "tools" / "animatii" / name for name in ("animatii.html", "animatii.js")}
PAGES = {"/": "index.html", **{f"/{name}": f"pages/{name}.html" for name in ("confidentialitate", "cookies", "termeni", "contact", "retragere")}}
LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")
# Tipurile servite, scrise aici: pe Windows, mimetypes le ia din registru.
TYPES = {
    ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
    ".txt": "text/plain; charset=utf-8", ".svg": "image/svg+xml", ".webp": "image/webp", ".jpg": "image/jpeg",
    ".png": "image/png", ".ico": "image/x-icon", ".woff2": "font/woff2", ".mp4": "video/mp4",
}
# Numai restricțiile care nu ating drumul live: gazdele WebRTC ale furnizorilor nu sunt fixe.
CSP = "base-uri 'self'; object-src 'none'; form-action 'self'; frame-ancestors 'none'"
# Paginile de text nu au nevoie de nimic din afară.
PAGE_CSP = "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; " + CSP
ACCOUNT_NEEDED = "Creați un cont gratuit sau autentificați-vă: proba gratuită și simulările cumpărate rămân în cont."
# Cereri permise unei adrese IP (număr, secunde). Larg: o facultate întreagă poate ieși prin aceeași adresă.
LIMITS = {
    "/api/auth/session": (60, 600),
    "/api/auth/delete": (5, 3600),
    "/api/billing/checkout": (30, 600),
    "/api/billing/confirm": (60, 600),
    "/api/billing/redeem": (20, 600),
    "/api/billing/withdrawal": (10, 3600),
    "/api/session/acquire": (120, 600),
    "/api/interview/start": (60, 3600),
    "/api/interview/improvise": (1500, 3600),
    "/api/interview/listen": (600, 3600),
    "/api/face/session": (600, 3600),
    "/api/anam/session-token": (600, 3600),
    "/api/notes-photo": (60, 3600),
    "/api/report/evaluation": (30, 3600),
    "/api/report": (120, 3600),
}


class RateLimiter:
    """Câte cereri a făcut fiecare adresă, în memorie."""

    def __init__(self, clock=time.monotonic) -> None:
        self._clock, self._lock = clock, threading.Lock()
        self._seen: dict[tuple[str, str], deque[float]] = {}
        self._pruned = clock()

    def wait(self, route: str, ip: str, count: int, seconds: int) -> int:
        """0 = cererea trece (și se numără); altfel, secundele de așteptat."""
        with self._lock:
            now = self._clock()
            if now - self._pruned > 600:
                self._pruned = now
                self._seen = {k: times for k, times in self._seen.items() if now - times[-1] < 3600}
            times = self._seen.setdefault((route, ip), deque())
            while times and now - times[0] >= seconds:
                times.popleft()
            if len(times) >= count:
                return int(seconds - (now - times[0])) + 1
            times.append(now)
            return 0


_gzip = lru_cache(maxsize=64)(lambda data: gzip.compress(data, 6, mtime=0))


def render(source: str, values: dict[str, str]) -> str:
    """Completează {{NUME}}, cu valorile scăpate; blocurile LEGAL dispar dacă nu există date."""
    source = re.sub(r"<!--LEGAL-->(.*?)<!--/LEGAL-->", (lambda m: m[1]) if values["LEGAL_DETAILS"] else "", source, flags=re.S)
    return re.sub(r"\{\{([A-Z_]+)\}\}", lambda m: html.escape(values[m[1]]) if m[1] in values else m[0], source)


def client_ip(forwarded: str, peer: str, hops: int) -> str:
    """Adresa vizitatorului. Fiecare proxy adaugă la dreapta adresa pe care o vede;
    ce e mai la stânga a scris chiar vizitatorul, deci nu contează."""
    chain = [part.strip() for part in forwarded.split(",") if part.strip()]
    raw = chain[-hops] if hops and len(chain) >= hops else peer
    for text in (raw, raw.rpartition(":")[0].strip("[]"), peer):
        try:
            address = ipaddress.ip_address(text)
        except ValueError:
            continue
        address = getattr(address, "ipv4_mapped", None) or address
        # un abonat IPv6 are de obicei o rețea /64 întreagă
        return str(address) if address.version == 4 else str(ipaddress.ip_network((int(address), 64), strict=False))
    return peer


def _brief(error: BaseException) -> str:
    """Pentru jurnal: felul erorii, fără mesaj (poate cuprinde răspunsuri sau adrese cu chei)."""
    return f"{type(error).__name__} {getattr(error, 'code', '')}".strip()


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
        idle_timeout_seconds=120,
        max_active_seconds=3600,
    )


class Handler(BaseHTTPRequestHandler):
    timeout = 60  # o legătură care tace nu ține un fir ocupat
    server_version, sys_version = "Comisia", ""
    csp = CSP
    replied = False
    busy, busy_lock = 0, threading.Lock()  # cereri în lucru, pentru oprirea curată
    limiter = RateLimiter()
    settings = Settings.from_env()
    gate = _make_gate(settings)
    # Plafon de porniri Anam per bilet admis: fiecare pornire consumă minute
    # gratuite Anam + ElevenLabs, deci ruta nu e un robinet deschis.
    anam_starts: dict[str, int] = {}
    # Pozele notițelor din pregătirea în sala de așteptare; analiza scrisă
    # ajunge la comisie în copii la intrarea în sală (metodologia oficială).
    ANAM_MAX_STARTS_PER_TICKET = 60
    interviews = InterviewStore()
    ledger: Ledger | None = None  # numai cu plata pornită
    accounts: Accounts | None = None
    withdrawals: Withdrawals | None = None
    improvise_times: list[float] = []
    IMPROVISE_PER_HOUR = 3000  # plafon global, indiferent câte interviuri se deschid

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

    do_HEAD = do_GET  # _write nu trimite corpul

    def do_POST(self) -> None:  # noqa: N802 - API http.server
        self._guarded(self._post)

    def _same_site(self) -> bool:
        """Doar pagina noastră: altă pagină deschisă în același browser nu are
        voie să pornească sesiuni plătite pe un server local."""
        origin = self.headers.get("Origin")
        return not origin or origin == self._base_url()

    def _guarded(self, handle) -> None:
        if hasattr(self, "_account_cache"):
            del self._account_cache
        with self.busy_lock:
            Handler.busy += 1
        try:
            handle()
        except (ConnectionError, TimeoutError) as error:
            self._fail(503, "Legătura s-a întrerupt. Încercați din nou.", error)
        except (ValueError, TypeError, OverflowError) as error:
            self._fail(400, "Cerere invalidă", error)
        except Exception as error:  # noqa: BLE001 - vizitatorul nu vede detalii
            self._fail(500, "Eroare pe server. Încercați din nou.", error)
        finally:
            with self.busy_lock:
                Handler.busy -= 1

    def _fail(self, status: int, message: str, error: Exception) -> None:
        frames = traceback.extract_tb(error.__traceback__)
        place = next((f for f in reversed(frames) if "comisia_live" in f.filename), frames[-1])
        print(f"{self.command} {self._route()} a eșuat: {_brief(error)} ({Path(place.filename).name}:{place.lineno})")
        self.close_connection = True
        if not self.replied:
            try:
                self._json({"error": message}, status=status)
            except OSError:
                pass  # browserul a plecat

    def _route(self) -> str:
        """Adresa cerută, fără parametri: pot cuprinde bilete sau plăți."""
        return repr(getattr(self, "path", "").split("?")[0][:80])

    def _refuse(self, status: int, message: str) -> None:
        """Refuzăm corpuri prea mari fără a aștepta datele rămase."""
        self.close_connection = True
        self._json({"error": message}, status=status)

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        self._json({"error": "Adresă negăsită" if code == 404 else "Cerere invalidă"}, status=int(code))

    def end_headers(self) -> None:
        """Antetele de siguranță, pe orice răspuns."""
        self.replied = True
        self.send_header("Content-Security-Policy", self.csp)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("Permissions-Policy", "microphone=(self), camera=(self), geolocation=(), payment=(), usb=()")
        if self.settings.public_url.startswith("https://"):
            self.send_header("Strict-Transport-Security", "max-age=31536000")
        super().end_headers()

    def _write(self, data: bytes) -> None:
        if self.command == "HEAD":
            return
        try:
            for start in range(0, len(data), 65536):  # termenul de 60 s e pe bucată, nu pe tot fișierul
                self.wfile.write(data[start:start + 65536])
        except (ConnectionError, TimeoutError):
            self.close_connection = True  # browserul a renunțat

    def _get(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path != "/api/health" and not self._require_auth():
            return
        if parsed.path == "/api/health":
            self._json({"ok": True, "mock": self.settings.mock, "ip": self._ip()})
            return
        if parsed.path == "/api/config":
            self._json(
                {
                    "mock": self.settings.mock,
                    "billing_enabled": self.ledger is not None,
                    "auth_enabled": self.accounts is not None,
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
                    "notes_photo": bool(self.settings.openrouter_api_key) and not self.settings.mock,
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
        if parsed.path == "/api/billing":
            self._json(self._billing_state(self._code()))
            return
        if parsed.path == "/api/auth":
            self._json({"enabled": self.accounts is not None,
                        "firebase": self.accounts.config if self.accounts else {}, **Accounts.public(self._account())})
            return
        if parsed.path == "/api/session/status":
            ticket = parse_qs(parsed.query).get("ticket_id", [""])[0]
            if not self._owns_ticket(ticket):
                self._json({"error": "Bilet inactiv"}, status=404)
                return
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
        if parsed.path.startswith("/api/"):
            self.send_error(404)
            return
        self._site(parsed.path, parsed.query)

    def _post(self) -> None:
        if not self._same_site():
            self._refuse(403, "Origine nepermisă")
            return
        if self.path == "/api/billing/webhook":  # semnat de Stripe, fără parola sălii
            self._billing_webhook()
            return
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
            "/api/report/evaluation",
            "/api/notes-photo",
            "/api/billing/checkout",
            "/api/billing/confirm",
            "/api/billing/redeem",
            "/api/billing/withdrawal",
            "/api/auth/session",
            "/api/auth/logout",
            "/api/auth/delete",
            "/api/interview/start",
            "/api/interview/answer",
            "/api/interview/end",
            "/api/interview/improvise",
            "/api/interview/listen",
        ):
            self._refuse(404, "Adresă negăsită")
            return
        limit = {"/api/notes-photo": 12 * 1024 * 1024, "/api/report": 1024 * 1024, "/api/report/evaluation": 1024 * 1024}.get(parsed.path, 65536)
        if int(self.headers.get("Content-Length") or 0) > limit:
            self._refuse(413, "Cererea este prea mare")
            return
        body = self._read_json(max_bytes=limit)
        if body is None:
            self._json({"error": "JSON invalid"}, status=400)
            return
        if parsed.path in LIMITS and not self.settings.mock:
            wait = self.limiter.wait(parsed.path, self._ip(), *LIMITS[parsed.path])
            if wait:
                self._json({"error": "Prea multe cereri. Încercați din nou peste câteva minute."}, status=429, headers={"Retry-After": str(wait)})
                return
        if parsed.path.startswith("/api/billing/"):
            self._billing(parsed.path.rsplit("/", 1)[1], body)
            return
        if parsed.path.startswith("/api/auth/"):
            self._auth_session(parsed.path.rsplit("/", 1)[1], body)
            return
        if self.ledger and self.accounts and not self._account() and parsed.path in (
                "/api/notes-photo", "/api/session/acquire", "/api/interview/start"):
            # Și proba gratuită cere un cont: una pe cont, nu una pe browser.
            self._json({"error": ACCOUNT_NEEDED, "account": True}, status=401)
            return
        if parsed.path == "/api/notes-photo" and self.ledger:
            if not self.ledger.can_start(self._code(), self._ip()):
                self._json({"error": "Nu mai aveți simulări.", "pay": True}, status=402)
                return
        if self.ledger and parsed.path in ("/api/interview/answer", "/api/interview/end", "/api/report/evaluation", "/api/report", "/api/interview/improvise",
                                          "/api/interview/listen", "/api/face/session", "/api/anam/session-token"):
            check = self.ledger.can_report if parsed.path in ("/api/interview/answer", "/api/interview/end", "/api/report/evaluation", "/api/report") else self.ledger.is_open
            if not check(str(body.get("interview_id") or ""), self._code()):
                self._json({"error": "Simularea nu mai este deschisă.", "pay": True}, status=402)
                return
        if parsed.path == "/api/interview/start":
            self._interview_start(body)
            return
        if parsed.path == "/api/interview/listen":
            self._listen_token(body)
            return
        if parsed.path == "/api/interview/improvise":
            self._interview_improvise(body)
            return
        if parsed.path == "/api/interview/answer":
            self._interview_answer(body)
            return
        if parsed.path == "/api/interview/end":
            interview_id = str(body.get("interview_id") or "")
            if not self.interviews.finish(interview_id):
                self._json({"error": "Interviu necunoscut sau expirat"}, status=404)
                return
            if self.ledger:
                self.ledger.finish(interview_id)
            self._json({"done": True})
            return
        if parsed.path == "/api/notes-photo":
            self._notes_photo(body)
            return
        if parsed.path == "/api/report/evaluation":
            self._report_evaluation(body)
            return
        if parsed.path == "/api/report":
            self._report(body)
            return
        if parsed.path in ("/api/anam/session-token", "/api/face/session"):
            self._face_session(body)
            return
        if parsed.path == "/api/session/acquire":
            client_id = str(body.get("client_id") or "")[:128] or None
            cookie, reconnect = "", False
            group_id = ""
            if self.ledger:
                code = self._code() or new_code()
                interview_id = str(body.get("interview_id") or "")
                reconnect = bool(interview_id and self.ledger.is_open(interview_id, code) and self.interviews.members(interview_id))
                state = self.ledger.state(code, self._ip())
                if not reconnect and not (state["sessions"] or state["trial"]):
                    self._json({"error": "Nu mai aveți simulări.", "pay": True}, status=402)
                    return
                if not state["sessions"] and not (reconnect and self.ledger.known(code)):
                    group_id = self._ip()
                client_id, cookie = code, self._cookie(code)
            status = self.gate.acquire(client_id, priority=reconnect, group_id=group_id, group_limit=TRIALS_PER_ADDRESS)
            if status is None:
                self._json({"error": "Sunt prea multe solicitări de probă gratuită din această rețea. Încercați mai târziu."}, status=429, cookie=cookie)
                return
            self._json(status.as_dict(), cookie=cookie)
            return
        ticket = str(body.get("ticket_id") or "")
        if not ticket:
            self._json({"error": "ticket_id lipsă"}, status=400)
            return
        if not self._owns_ticket(ticket):
            self._json({"error": "Bilet inactiv"}, status=404)
            return
        if parsed.path == "/api/session/heartbeat":
            status = self.gate.heartbeat(ticket)
            self._json(status.as_dict(), status=200 if status.state != "unknown" else 404)
            return
        released = self.gate.release(ticket)
        self.anam_starts.pop(ticket, None)
        self._json({"released": released, **self.gate.snapshot()})

    def _owns_ticket(self, ticket: str) -> bool:
        return not self.ledger or bool(self._code() and self.gate.owns(ticket, self._code()))

    def _admitted_ticket(self, ticket: str) -> bool:
        return bool(ticket and self._owns_ticket(ticket) and self.gate.is_admitted(ticket))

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
        first_line = str(body.get("first_line") or "")
        instruction = str(body.get("director_instruction") or "")
        if not self.settings.mock:
            if not self._admitted_ticket(ticket):
                self._json({"error": "Comisia e ocupată", "session_gate": self.gate.snapshot()}, status=409)
                return
            starts = self.anam_starts.get(ticket, 0)
            if starts >= self.ANAM_MAX_STARTS_PER_TICKET:
                self._json({"error": "Plafon de porniri ale fețelor atins pentru sesiunea aceasta"}, status=429)
                return
            self.anam_starts[ticket] = starts + 1
            if self.ledger:
                interview_id = str(body.get("interview_id") or "")
                if not self.interviews.may_speak(interview_id, member_id, first_line) or not self.ledger.take_face(interview_id):
                    self._json({"error": "Membrul nu poate primi cuvântul"}, status=409)
                    return
                instruction = ""
        try:
            create = create_simli_session if self.settings.face_provider == "simli" else create_anam_session
            result = create(
                self.settings,
                member_id,
                context_summary=str(body.get("context_summary") or ""),
                first_line=first_line,
                director_instruction=instruction,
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
        interview_id, kind, cookie = uuid.uuid4().hex, "", ""
        ticket = str(body.get("ticket_id") or "")
        if ticket and not self._admitted_ticket(ticket):
            self._json({"error": "Bilet inactiv"}, status=409)
            return
        if self.ledger:
            code = self._code() or new_code()
            try:
                kind = self.ledger.begin(code, self._ip(), interview_id)
            except BillingError as error:
                self._json({"error": error.message, "pay": True}, status=error.status)
                return
            cookie = self._cookie(code)
        interview_id, decision = self.interviews.start(
            interview_id=interview_id,
            trial=kind == "trial",
            sheet=sheet,
            text_id=str(body.get("text_id") or ""),
            written_analysis=str(body.get("written_analysis") or ""),
            prep_overtime_seconds=overtime,
        )
        if ticket:
            self.gate.mark_started(ticket)
        self._json({"interview_id": interview_id, "decision": decision, "trial": kind == "trial"}, cookie=cookie)

    def _interview_improvise(self, body: dict[str, object]) -> None:
        """Replica următoare, formulată din discuție. Cu `answer`: reacția la un răspuns
        pe care candidatul poate încă îl continuă, fără ca directorul să avanseze."""
        settings = self.settings
        interview_id, member_id = str(body.get("interview_id") or ""), str(body.get("member_id") or "")
        answer = str(body.get("answer") or "").strip()[:6000]
        if not settings.mock and answer and not self._admitted_ticket(str(body.get("ticket_id") or "")):
            self._json({"error": "Bilet inactiv"}, status=409)
            return
        upcoming = self.interviews.preview(interview_id, answer) if answer else self.interviews.upcoming(interview_id)
        if upcoming is None:
            self._json({"error": "Interviu necunoscut sau expirat"}, status=404)
            return
        plain = {"decision": upcoming, "text": "", "finished": True, "follow_up": False}  # întrebarea directorului
        now = time.monotonic()
        self.improvise_times[:] = [t for t in self.improvise_times if now - t < 3600]
        if settings.mock or not settings.openrouter_api_key or len(self.improvise_times) >= self.IMPROVISE_PER_HOUR:
            self._json(plain)
            return
        if not self.interviews.may_improvise(interview_id, member_id):
            self._json({"error": "Membrul nu are cuvântul"}, status=409)
            return
        if not answer and not upcoming["brief"]:
            self._json(plain)
            return
        self.improvise_times.append(now)
        try:
            reply = react(settings.openrouter_api_key, settings.text_model, str(body.get("context") or "")[:16000], member_id,
                          str(body.get("said") or answer)[:6000] if answer else "", upcoming, body.get("may_follow_up") is True)
        except (OSError, ValueError) as error:
            print(f"Replica nu a putut fi formulată: {_brief(error)}")
            self._json(plain)
            return
        self.interviews.remember_line(interview_id, str(reply["member_id"]), str(reply.get("text") or ""))
        self._json({"decision": upcoming, **reply})

    def _listen_token(self, body: dict[str, object]) -> None:
        if not self.settings.mock and not self._admitted_ticket(str(body.get("ticket_id") or "")):
            self._json({"error": "Bilet inactiv"}, status=409)
            return
        if not self.interviews.may_listen(str(body.get("interview_id") or "")):
            self._json({"error": "Interviu necunoscut sau prea lung"}, status=409)
            return
        try:
            self._json(listening_token(self.settings))
        except AnamError as error:
            self._json({"error": error.message}, status=error.status)

    def _interview_answer(self, body: dict[str, object]) -> None:
        """Răspunsul candidatului -> decizia următoare a directorului."""
        interview_id = str(body.get("interview_id") or "")
        decision, advanced = self.interviews.answer_once(interview_id, str(body.get("text") or ""), str(body.get("request_id") or "")[:128])
        if decision is None:
            self._json({"error": "Interviu necunoscut sau expirat"}, status=404)
            return
        if self.ledger:
            if advanced:
                self.ledger.answered(interview_id)
            if decision.get("done"):
                self.ledger.finish(interview_id)
        self._json({"decision": decision})

    def _notes_photo(self, body: dict[str, object]) -> None:
        """Transcrie poza notițelor scrise de mână. Poza nu se păstrează."""
        settings = self.settings
        if settings.mock or not settings.openrouter_api_key:
            self._json({"error": "Citirea pozelor nu e configurată pe acest server."}, status=503)
            return
        try:
            photo = check_photo(str(body.get("image_data_url") or ""))
            self._json({"text": read_notes(settings.openrouter_api_key, settings.text_model, photo)})
        except NotesPhotoError as error:
            self._json({"error": str(error)}, status=400)
        except (OSError, ValueError) as error:
            print(f"Poza notițelor nu a putut fi citită: {_brief(error)}")
            self._json({"error": "Poza nu a putut fi citită. Încercați din nou."}, status=502)

    def _report_evaluation(self, body: dict[str, object]) -> None:
        """Evaluarea AI a interviului, ca text brut; /api/report o verifică.

        Fără cheie (sau în mock): text gol, iar raportul rămâne estimarea după
        cuvinte-cheie.
        """
        settings = self.settings
        if settings.mock or not settings.openrouter_api_key:
            self._json({"evaluation": ""})
            return
        rows = grade_transcript(body.get("transcript"))["transcript"]
        material = self.interviews.evaluation_material(str(body.get("interview_id") or "")) if rows else None
        if material is None:
            self._json({"evaluation": ""})
            return
        try:
            evaluation = ask_evaluator(settings.openrouter_api_key, settings.text_model, case_file(rows, **material))
        except (OSError, ValueError) as error:
            print(f"Evaluarea AI a eșuat: {_brief(error)}")
            self._json({"error": "Evaluarea AI nu a reușit"}, status=502)
            return
        self._json({"evaluation": evaluation})

    def _report(self, body: dict[str, object]) -> None:
        """Raport 20/40/40 calculat în backend din transcript.

        Live: conversation_ids ElevenLabs, transcript luat server-side cu
        cheia din env, bilet admis în gate. Mock/test: transcript trimis de
        frontend (evenimentele SDK Anam), notat tot în backend.
        """
        conversation_ids = [str(x) for x in (body.get("conversation_ids") if isinstance(body.get("conversation_ids"), list) else []) if str(x)]
        transcript = body.get("transcript")
        if conversation_ids and self.ledger:
            self._json({"error": "Raportul necesită transcrierea simulării."}, status=400)
            return
        try:
            if conversation_ids and not self.settings.mock:
                ticket = str(body.get("ticket_id") or "")
                if not self._admitted_ticket(ticket):
                    self._json({"error": "Comisia e ocupată", "session_gate": self.gate.snapshot()}, status=409)
                    return
                report = grade_conversations(self.settings, conversation_ids)
                source = "elevenlabs"
            elif transcript:
                report = grade_transcript(transcript, text_notes=str(body.get("text_notes") or ""))
                report = only_members(report, self.interviews.members(str(body.get("interview_id") or "")))
                if body.get("evaluation"):
                    try:
                        report = apply_evaluation(report, str(body["evaluation"]))
                    except ValueError as error:
                        print(f"Evaluarea AI nu a putut fi folosită: {_brief(error)}")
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
        if self.ledger and transcript and self.interviews.finish(str(body.get("interview_id") or "")):
            self.ledger.finish(str(body.get("interview_id") or ""))
        self._json({"report": report, "source": source})

    def _token(self, query: str) -> None:
        if self.ledger:
            self._json({"error": "Această metodă de conectare nu este disponibilă pentru simulările plătite."}, status=403)
            return
        if self.settings.mock:
            self._json({"mock": True, "message": "Mod mock: nu se emite token LiveKit."})
            return
        missing = self.settings.missing_live()
        if missing:
            self._json({"error": "Configurație live incompletă", "missing": missing}, status=503)
            return
        params = parse_qs(query)
        ticket = params.get("ticket_id", [""])[0]
        if not self._admitted_ticket(ticket):
            # Niciodată un token peste o sesiune activă: fără loc admis în
            # gate, candidatul rămâne în coadă, sesiunea în curs neatinsă.
            status = self.gate.status(ticket) if ticket and self._owns_ticket(ticket) else None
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

    # ---------- Site-ul ----------

    def _site(self, path: str, query: str) -> None:
        home = "/" if path == "/index.html" else path.rstrip("/")
        if path != "/" and path != home and home in (*PAGES, ""):  # numai adrese știute: „//alt.site/” nu ajunge în Location
            self.send_response(301)
            self.send_header("Location", (home or "/") + (f"?{query}" if query else ""))
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif path in PAGES and (FRONTEND_DIR / PAGES[path]).is_file():
            self._page(PAGES[path])
        elif path == "/robots.txt":
            self._content(f"User-agent: *\nAllow: /\nDisallow: /api/\n\nSitemap: {self._base_url()}/sitemap.xml\n".encode(), TYPES[".txt"])
        elif path == "/sitemap.xml":
            rows = "".join(f"<url><loc>{html.escape(self._base_url() + page)}</loc></url>\n" for page in PAGES)
            self._content(f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{rows}</urlset>\n'.encode(),
                          "application/xml; charset=utf-8")
        elif path == "/site.webmanifest":
            self._content(json.dumps({
                "name": "Comisia", "short_name": "Comisia", "lang": "ro", "id": "/", "start_url": f"{self._base_url()}/", "scope": f"{self._base_url()}/",
                "display": "browser", "background_color": "#0d0f10", "theme_color": "#0d0f10",
                "icons": [{"src": f"/assets/brand/icon-{n}.png", "sizes": f"{n}x{n}", "type": "image/png"} for n in (192, 512)],
            }, ensure_ascii=False).encode(), "application/manifest+json")
        else:
            self._static(path)

    def _page(self, name: str, status: int = 200) -> None:
        settings = self.settings
        text = render((FRONTEND_DIR / name).read_text(encoding="utf-8"), {
            "PUBLIC_URL": self._base_url(), "YEAR": time.strftime("%Y"),
            "LEGAL_NAME": settings.legal_name, "LEGAL_DETAILS": settings.legal_details})
        if name != "index.html":
            self.csp = PAGE_CSP
        self._content(text.encode(), TYPES[".html"], status=status)

    def _not_found(self) -> None:
        if (FRONTEND_DIR / "pages" / "404.html").is_file():
            self._page("pages/404.html", 404)
        else:
            self._content("Pagina nu a fost găsită.".encode(), TYPES[".txt"], status=404)

    def _file(self, path: str) -> Path | None:
        """Fișierul public de la adresa aceasta. Orice altceva din proiect nu există pentru vizitator."""
        name = unquote(path).lstrip("/")
        local = self.settings.mock or self.settings.host in LOCAL_HOSTS and not self.settings.public_url.startswith("https:")
        if self.settings.mock and name in DEV_PAGES:
            return DEV_PAGES[name]
        if local and name in ("anam-test.html", "anam-test.js"):  # pagina de probă din README
            return FRONTEND_DIR / name
        if re.fullmatch(r"[\w-]+\.(js|css)", name) and not name.lower().startswith("anam-test"):
            root = FRONTEND_DIR
        elif re.fullmatch(r"assets(/[\w-][\w.-]*)+", name) and Path(name).suffix in TYPES:
            root = FRONTEND_DIR / "public"
        else:
            return None
        file = (root / name).resolve()
        return file if root.resolve() in file.parents else None

    def _static(self, path: str) -> None:
        file = self._file(path)
        if file is None or not file.is_file():
            self._not_found()
            return
        # Imaginile și clipurile își păstrează numele când se schimbă: o oră, apoi se verifică.
        cache = {".woff2": "max-age=31536000, immutable", ".html": "no-cache", ".js": "no-cache", ".css": "no-cache"}
        self._content(file.read_bytes(), TYPES[file.suffix], cache=cache.get(file.suffix, "max-age=3600"))

    def _content(self, data: bytes, content_type: str, cache: str = "no-cache", status: int = 200) -> None:
        video = content_type.startswith("video/")
        text = not video and not re.match(r"image/(?!svg)|font/", content_type)
        etag = f'"{hashlib.sha256(data).hexdigest()[:20]}"'
        known = [tag.strip().removeprefix("W/") for tag in (self.headers.get("If-None-Match") or "").split(",")]
        if self.settings.access_code:
            cache = f"private, {cache}"
        headers = {"ETag": f"W/{etag}" if text else etag, "Cache-Control": cache if status == 200 else "no-store"}
        if text:
            headers["Vary"] = "Accept-Encoding"
        if video:
            headers["Accept-Ranges"] = "bytes"
        if status == 200 and (etag in known or "*" in known):
            self.send_response(304)
            data = b""
        else:
            # Safari redă video doar cu cereri parțiale (Range).
            part = byte_range(self.headers.get("Range"), len(data)) if video and self.headers.get("If-Range", etag) == etag else None
            if part == ():
                status, headers["Content-Range"], data = 416, f"bytes */{len(data)}", b""
            elif part:
                status, headers["Content-Range"], data = 206, f"bytes {part[0]}-{part[1]}/{len(data)}", data[part[0]:part[1] + 1]
            elif text and re.search(r"\bgzip\b(?!\s*;\s*q=0(\.0*)?\s*(,|$))", self.headers.get("Accept-Encoding") or ""):
                headers["Content-Encoding"], data = "gzip", _gzip(data)
            self.send_response(status)
            headers |= {"Content-Type": content_type, "Content-Length": str(len(data))}
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        self._write(data)

    # ---------- Plata ----------

    def _raw_code(self) -> str:
        match = re.search(r"(?:^|;\s*)comisia=([A-Z0-9-]+)(?:;|$)", self.headers.get("Cookie") or "")
        return clean_code(match[1]) if match else ""

    def _session_token(self) -> str:
        match = re.search(r"(?:^|;\s*)comisia_auth=([A-Za-z0-9_-]{43})(?:;|$)", self.headers.get("Cookie") or "")
        return match[1] if match else ""

    def _account(self) -> dict | None:
        if not hasattr(self, "_account_cache"):
            self._account_cache = self.accounts.session(self._session_token()) if self.accounts else None
        return self._account_cache

    def _code(self) -> str:
        account = self._account()
        if account:
            return account["code"]
        code = self._raw_code()
        return self.accounts.ledger.guest_code(code) if self.accounts else code

    def _cookie(self, code: str) -> str:
        if self.accounts and self._account():
            return ""
        secure = "; Secure" if self._base_url().startswith("https:") else ""
        return f"comisia={code}; Path=/; Max-Age=31536000; HttpOnly; SameSite=Lax{secure}"

    def _auth_cookie(self, token: str, duration: int) -> str:
        secure = "; Secure" if self._base_url().startswith("https:") else ""
        return f"comisia_auth={token}; Path=/; Max-Age={duration}; HttpOnly; SameSite=Lax{secure}"

    def _auth_session(self, action: str, body: dict[str, object]) -> None:
        if not self.accounts:
            self._json({"error": "Autentificarea nu este disponibilă pe acest server."}, status=503)
            return
        if action == "logout":
            self.accounts.sign_out(self._session_token())
            self._account_cache = None
            self._json(Accounts.public(None), cookie=self._auth_cookie("", 0))
            return
        if action == "delete":
            if body.get("confirm") is not True or not self.accounts.delete(self._session_token()):
                self._json({"error": "Autentificați-vă din nou, apoi ștergeți contul."}, status=401)
                return
            self._account_cache = None
            self._json(Accounts.public(None), cookie=self._auth_cookie("", 0))
            return
        try:
            account, token, duration = self.accounts.sign_in(str(body.get("id_token") or ""), self._session_token(), self._raw_code())
        except BillingError as error:
            self._json({"error": error.message}, status=error.status)
            return
        self._account_cache = account
        self._json(Accounts.public(account), cookie=self._auth_cookie(token, duration))

    def _ip(self) -> str:
        return client_ip(",".join(self.headers.get_all("X-Forwarded-For") or []), self.client_address[0], self.settings.proxy_hops)

    def _base_url(self) -> str:
        host = self.headers.get("Host") or ""
        safe_host = host if re.fullmatch(r"(?:[A-Za-z0-9.-]+|\[[0-9a-fA-F:]+\])(?::[0-9]{1,5})?", host) else "localhost"
        return self.settings.public_url or f"http://{safe_host}"

    def _billing_state(self, code: str) -> dict[str, object]:
        if not self.ledger:
            return {"enabled": False, "account_required": self.accounts is not None, **Accounts.public(self._account())}
        state = self.ledger.state(code, self._ip())
        return {"enabled": True, **state, "code": code if not self.accounts and self.ledger.known(code) else "",
                "account_required": self.accounts is not None, **Accounts.public(self._account()),
                "legacy_available": bool(self.accounts and self.ledger.unclaimed_purchase(self._raw_code())),
                "packs": {name: {"sessions": n, "lei": bani // 100} for name, (n, bani, _) in PACKS.items()}}

    def _billing(self, action: str, body: dict[str, object]) -> None:
        if action == "withdrawal":
            if not self.withdrawals:
                self._json({"error": "Confirmarea online nu este disponibilă momentan. Trimiteți cererea la adresa de contact."}, status=503)
                return
            try:
                self._json(self.withdrawals.submit(body))
            except BillingError as error:
                self._json({"error": error.message}, status=error.status)
            return
        if not self.ledger:
            self._json({"error": "Plata nu e pornită pe acest server"}, status=404)
            return
        key, code = self.settings.stripe_secret_key, self._code()
        account = self._account()
        try:
            if self.accounts and not account:
                raise BillingError(401, "Autentificați-vă pentru a continua cu achiziția.")
            if self.accounts and action in ("checkout", "redeem") and not account["verified"]:
                raise BillingError(403, "Confirmați adresa de e-mail înainte de a cumpăra sau asocia simulări.")
            if action == "checkout":
                if body.get("accept_terms") is not True:
                    raise BillingError(400, "Pentru a continua, acceptați termenii și începerea imediată a serviciului.")
                code = code or new_code()
                self._json({"url": create_checkout(key, str(body.get("pack") or ""), code, self._base_url(),
                                                    checkout_icon(key, self.ledger), **({"account_uid": account["uid"], "account_email": account["email"]} if account else {}))},
                           cookie=self._cookie(code))
                return
            if action == "confirm":
                paid_code = self.ledger.fulfil(fetch_checkout(key, str(body.get("session_id") or "")))
                if not paid_code:
                    raise BillingError(409, "Plata nu este încă încheiată.")
                if self.accounts and paid_code != code:
                    raise BillingError(403, "Această plată aparține altui cont. Autentificați-vă în contul folosit la cumpărare.")
                code = paid_code
            else:  # redeem
                legacy = self._raw_code() if self.accounts and body.get("from_browser") is True else clean_code(body.get("code"))
                if self.accounts:
                    code = self.ledger.claim(account["uid"], legacy)
                elif not self.ledger.known(legacy):
                    raise BillingError(404, "Codul nu a fost găsit. Verificați-l pe chitanță.")
                else:
                    code = legacy
        except BillingError as error:
            self._json({"error": error.message}, status=error.status)
            return
        self._json(self._billing_state(code), cookie=self._cookie(code))

    def _billing_webhook(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        if not self.ledger or not 0 < length <= 512 * 1024:
            self.send_error(404)
            return
        try:
            event = read_webhook(self.rfile.read(length), self.headers.get("Stripe-Signature"), self.settings.stripe_webhook_secret)
        except BillingError as error:
            self._json({"error": error.message}, status=error.status)
            return
        if event.get("type") in ("checkout.session.completed", "checkout.session.async_payment_succeeded"):
            self.ledger.fulfil((event.get("data") or {}).get("object") or {})
        self._json({"received": True})

    def _json(self, payload: dict[str, object], status: int = 200, cookie: str = "", headers: dict[str, str] | None = None) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self._write(data)

    def log_request(self, code: object = "-", size: object = "-") -> None:
        # fără adresa IP și fără parametri; healthcheck-ul ar umple jurnalul
        if self._route() != "'/api/health'":
            print(f"{self.command} {self._route()} {int(code) if isinstance(code, int) else code}")

    def log_message(self, format: str, *args: object) -> None:
        pass  # erorile se scriu în _fail


class Server(ThreadingHTTPServer):
    request_queue_size = 128

    def handle_error(self, request: object, client_address: object) -> None:
        print(f"Legătură întreruptă: {_brief(sys.exc_info()[1])}")


def serve(server: ThreadingHTTPServer, grace: float = 25) -> None:
    """Rulează până la SIGTERM sau Ctrl+C; cererile începute au timp să se termine."""
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=server.shutdown, daemon=True).start())
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    server.server_close()
    until = time.monotonic() + grace
    while Handler.busy and time.monotonic() < until:
        time.sleep(.1)
    print("Server oprit.")


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")  # consola Windows nu știe toate diacriticele
    settings = Settings.from_env()
    public = not settings.mock and settings.host not in LOCAL_HOSTS
    if public and not settings.access_code and not settings.billing:
        raise SystemExit("Refuz să pornesc live pe o adresă publică fără COMISIA_ACCESS_CODE sau STRIPE_SECRET_KEY: oricine ar putea consuma minutele.")
    if settings.public_url and not re.fullmatch(r"https?://[A-Za-z0-9.-]+(:\d+)?", settings.public_url):
        raise SystemExit("COMISIA_PUBLIC_URL trebuie să fie adresa întreagă, fără cale: https://comisia.ro")
    if settings.billing:
        if not settings.firebase_config:
            raise SystemExit("Plățile Comisia necesită configurarea Firebase Authentication (COMISIA_FIREBASE_CONFIG).")
        stored = settings.firestore_project or os.getenv("COMISIA_DATA_DIR")
        if public and not (stored and settings.public_url and settings.stripe_webhook_secret):
            raise SystemExit("Plata pe o adresă publică cere COMISIA_FIRESTORE_PROJECT (sau COMISIA_DATA_DIR pe disc permanent), "
                             "COMISIA_PUBLIC_URL și STRIPE_WEBHOOK_SECRET.")
        Handler.ledger = open_ledger(settings)
        print("Registrul simulărilor: " + (f"Firestore, proiectul {settings.firestore_project}." if settings.firestore_project else "fișier SQLite."))
        Handler.withdrawals = Withdrawals(Handler.ledger)
        print("Plata e pornită, " + ("cu bani reali." if "_live_" in settings.stripe_secret_key else "în modul de test Stripe."))
    if settings.firebase_config and not settings.mock:
        account_ledger = Handler.ledger or open_ledger(settings)
        Handler.accounts = Accounts(account_ledger, settings.firebase_config)
    Handler.settings = settings
    Handler.gate = _make_gate(settings)
    server = Server((settings.host, settings.token_port), Handler)
    display_host = "localhost" if settings.host == "127.0.0.1" else settings.host
    print(f"Comisia Live frontend: http://{display_host}:{settings.token_port}")
    print("Mod mock activ." if settings.mock else f"Mod live: furnizor de fețe {settings.face_provider}.")
    serve(server)


if __name__ == "__main__":
    main()
