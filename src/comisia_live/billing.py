"""Plata simulărilor: o probă gratuită în doi, apoi simulări cumpărate prin Stripe.

Fiecare simulare cumpărată e un rând în `passes`, legat de codul intern al
contului. Codurile emise anterior pot fi asociate unui singur cont.

O simulare plătită se consideră folosită la finalul interviului sau după trei
ore de la prima pornire. În acest interval poate fi luată de la capăt. Proba
gratuită se consideră folosită de la al treilea răspuns.

Plata se trece o singură dată, oricine o anunță primul: webhook-ul Stripe sau
pagina la care se întoarce clientul. Cardul nu ajunge niciodată la acest server.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
from contextlib import contextmanager
from pathlib import Path

PACKS = {  # id -> (simulări, preț în bani, nume pe chitanță)
    "una": (1, 14900, "Comisia: o simulare completă"),
    "cinci": (5, 54900, "Comisia: cinci simulări complete"),
}
DETAILS = (
    "Interviu în fața celor cinci membri ai comisiei: prezentare și motivație, text la prima vedere, speță de etică. "
    "La final primiți fișa de evaluare, cu nota fiecărui membru."
)
CURRENCY = "ron"
TERMS_VERSION = "2026-12-20"  # versiunea din /termeni pe care o acceptă clientul
# Pagina de plată arată ca site-ul, oricum s-ar numi contul Stripe.
BRANDING = {
    "display_name": "Comisia", "background_color": "#161412", "button_color": "#e6c793",
    "border_style": "rectangular", "font_family": "source_sans_pro",
}
ICON = Path(__file__).resolve().parents[2] / "frontend" / "public" / "assets" / "plata" / "sigla.png"
COMMIT_ANSWERS = 3   # proba gratuită
MAX_STARTS = 4       # de câte ori poate fi luată de la capăt înainte de asta
MAX_FACES = 60       # porniri de fețe live într-o simulare
MAX_TRIAL_FACES = 15
PASS_SECONDS = 3 * 3600  # cât rămâne deschisă o simulare începută
TRIALS_PER_ADDRESS = 5   # într-o lună; facultățile împart aceeași adresă
MONTH = 30 * 86400

STRIPE_API = "https://api.stripe.com/v1"
STRIPE_FILES = "https://files.stripe.com/v1/files"
STRIPE_VERSION = "2025-09-30.clover"  # prima cu branding_settings
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # fără caractere care se confundă

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (name TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS orders (
    session_id TEXT PRIMARY KEY, code TEXT NOT NULL, pack TEXT NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS passes (
    id INTEGER PRIMARY KEY, code TEXT NOT NULL, kind TEXT NOT NULL, address TEXT NOT NULL DEFAULT '',
    interview_id TEXT, answers INTEGER NOT NULL DEFAULT 0, starts INTEGER NOT NULL DEFAULT 0,
    faces INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL, started REAL,
    completed INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS passes_code ON passes (code);
CREATE INDEX IF NOT EXISTS passes_interview ON passes (interview_id);
CREATE TABLE IF NOT EXISTS accounts (
    uid TEXT PRIMARY KEY, code TEXT NOT NULL UNIQUE, email TEXT NOT NULL,
    verified INTEGER NOT NULL, created REAL NOT NULL, updated REAL NOT NULL);
CREATE TABLE IF NOT EXISTS claimed_codes (
    code TEXT PRIMARY KEY, uid TEXT NOT NULL REFERENCES accounts(uid));
CREATE TABLE IF NOT EXISTS auth_sessions (
    digest TEXT PRIMARY KEY, uid TEXT NOT NULL REFERENCES accounts(uid), expires REAL NOT NULL);
CREATE INDEX IF NOT EXISTS auth_sessions_expiry ON auth_sessions (expires);
CREATE TABLE IF NOT EXISTS withdrawals (
    reference TEXT PRIMARY KEY, code TEXT NOT NULL, name TEXT NOT NULL,
    email TEXT NOT NULL, details TEXT NOT NULL, purchase_version TEXT NOT NULL, received_at TEXT NOT NULL,
    acknowledged INTEGER NOT NULL DEFAULT 0, operator_notified INTEGER NOT NULL DEFAULT 0,
    UNIQUE(code, name, email, details, purchase_version));
"""
OPEN = (f"completed = 0 AND starts < {MAX_STARTS} AND "
        f"((kind = 'trial' AND answers < {COMMIT_ANSWERS}) OR "
        "(kind = 'paid' AND (started IS NULL OR started > ?)))")


class BillingError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def new_code() -> str:
    raw = "".join(secrets.choice(ALPHABET) for _ in range(16))
    return "-".join(raw[i:i + 4] for i in range(0, 16, 4))


def clean_code(value: object) -> str:
    """Codul așa cum l-a scris omul (spații, litere mici) -> forma lui, sau ''."""
    raw = re.sub(r"[^A-Z0-9]", "", str(value or "").upper())
    if len(raw) != 16 or set(raw) - set(ALPHABET):
        return ""
    return "-".join(raw[i:i + 4] for i in range(0, 16, 4))


class Ledger:
    """Simulările cumpărate și folosite, într-un fișier SQLite."""

    def __init__(self, path: Path, trials_per_day: int = 40, clock=time.time) -> None:
        self.path, self.trials_per_day, self._clock = Path(path), trials_per_day, clock
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            for statement in SCHEMA.split(";"):
                db.execute(statement)
            if "completed" not in {row["name"] for row in db.execute("PRAGMA table_info(passes)")}:
                db.execute("ALTER TABLE passes ADD COLUMN completed INTEGER NOT NULL DEFAULT 0")
                # Simulările consumate după regula anterioară rămân consumate.
                db.execute("UPDATE passes SET completed = 1 WHERE kind = 'paid' AND answers >= ?", (COMMIT_ANSWERS,))
            db.execute("INSERT OR IGNORE INTO meta VALUES ('salt', ?)", (secrets.token_hex(16),))
            self._salt = db.execute("SELECT value FROM meta WHERE name = 'salt'").fetchone()[0]

    @contextmanager
    def _db(self):
        """O tranzacție: două cereri simultane nu pot folosi aceeași simulare."""
        db = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
        finally:
            db.close()

    def _address(self, ip: str) -> str:
        return hmac.new(self._salt.encode(), ip.encode(), hashlib.sha256).hexdigest()[:24]

    def account(self, uid: str, email: str, verified: bool, guest_code: str = "") -> dict:
        now = self._clock()
        with self._db() as db:
            db.execute("INSERT INTO accounts VALUES (?, ?, ?, ?, ?, ?) "
                       "ON CONFLICT(uid) DO UPDATE SET email = excluded.email, verified = excluded.verified, updated = excluded.updated",
                       (uid, new_code(), email, int(verified), now, now))
            account = dict(db.execute("SELECT * FROM accounts WHERE uid = ?", (uid,)).fetchone())
            if guest_code and guest_code != account["code"] and self._guest_code(db, guest_code):
                # O probă începută înainte de autentificare aparține aceluiași vizitator.
                if db.execute("SELECT 1 FROM passes WHERE code = ? AND kind = 'trial'", (guest_code,)).fetchone():
                    db.execute("INSERT INTO claimed_codes VALUES (?, ?)", (guest_code, uid))
                    had_trial = db.execute("SELECT 1 FROM passes WHERE code = ? AND kind = 'trial'", (account["code"],)).fetchone()
                    if had_trial:
                        db.execute("UPDATE passes SET completed = 1 WHERE code = ? AND kind = 'trial'", (guest_code,))
                    db.execute("UPDATE passes SET code = ? WHERE code = ? AND kind = 'trial'", (account["code"], guest_code))
            return account

    @staticmethod
    def _canonical_code(db, code: str) -> str:
        row = db.execute("SELECT accounts.code FROM claimed_codes JOIN accounts USING(uid) WHERE claimed_codes.code = ?", (code,)).fetchone()
        return row[0] if row else code

    def canonical_code(self, code: str) -> str:
        with self._db() as db:
            return self._canonical_code(db, code)

    def _guest_code(self, db, code: str) -> bool:
        return bool(code and not db.execute("SELECT 1 FROM accounts WHERE code = ? UNION SELECT 1 FROM claimed_codes WHERE code = ? "
                                            "UNION SELECT 1 FROM passes WHERE code = ? AND kind = 'paid'", (code, code, code)).fetchone())

    def guest_code(self, code: str) -> str:
        with self._db() as db:
            return code if self._guest_code(db, code) else ""

    def unclaimed_purchase(self, code: str) -> bool:
        if not code:
            return False
        with self._db() as db:
            return bool(db.execute("SELECT 1 FROM passes WHERE code = ? AND kind = 'paid' AND "
                                   "NOT EXISTS (SELECT 1 FROM accounts WHERE code = ?) AND "
                                   "NOT EXISTS (SELECT 1 FROM claimed_codes WHERE code = ?)", (code, code, code)).fetchone())

    def claim(self, uid: str, code: str) -> str:
        with self._db() as db:
            account = db.execute("SELECT code FROM accounts WHERE uid = ?", (uid,)).fetchone()
            if not account:
                raise BillingError(401, "Autentificați-vă în cont.")
            target = account["code"]
            owner = db.execute("SELECT uid FROM accounts WHERE code = ? UNION SELECT uid FROM claimed_codes WHERE code = ?", (code, code)).fetchone()
            if owner:
                if owner["uid"] == uid:
                    return target
                raise BillingError(409, "Acest cod este deja asociat altui cont.")
            if not code or not db.execute("SELECT 1 FROM passes WHERE code = ? AND kind = 'paid'", (code,)).fetchone():
                raise BillingError(404, "Codul nu a fost găsit. Verificați chitanța.")
            db.execute("INSERT INTO claimed_codes VALUES (?, ?)", (code, uid))
            if db.execute("SELECT 1 FROM passes WHERE code = ? AND kind = 'trial'", (target,)).fetchone():
                db.execute("UPDATE passes SET completed = 1 WHERE code = ? AND kind = 'trial'", (code,))
            db.execute("UPDATE passes SET code = ? WHERE code = ?", (target, code))
            db.execute("UPDATE orders SET code = ? WHERE code = ?", (target, code))
            return target

    def create_session(self, uid: str, expires: float, previous: str = "") -> str:
        now = self._clock()
        with self._db() as db:
            db.execute("DELETE FROM auth_sessions WHERE expires <= ?", (now,))
            digest = hashlib.sha256(previous.encode()).hexdigest()
            existing = db.execute("SELECT uid FROM auth_sessions WHERE digest = ?", (digest,)).fetchone() if previous else None
            if existing and existing["uid"] == uid:
                db.execute("UPDATE auth_sessions SET expires = ? WHERE digest = ?", (expires, digest))
                return previous
            if existing:
                db.execute("DELETE FROM auth_sessions WHERE digest = ?", (digest,))
            token = secrets.token_urlsafe(32)
            db.execute("INSERT INTO auth_sessions VALUES (?, ?, ?)", (hashlib.sha256(token.encode()).hexdigest(), uid, expires))
            return token

    def session_account(self, token: str) -> dict | None:
        if not token:
            return None
        with self._db() as db:
            row = db.execute("SELECT accounts.* FROM accounts JOIN auth_sessions USING(uid) WHERE digest = ? AND expires > ?",
                             (hashlib.sha256(token.encode()).hexdigest(), self._clock())).fetchone()
            return dict(row) if row else None

    def delete_account(self, uid: str) -> None:
        """Contul dispare: e-mailul, sesiunile și legătura cu codurile. Achizițiile
        rămân sub cod, fără date personale, pentru evidența contabilă."""
        with self._db() as db:
            db.execute("DELETE FROM auth_sessions WHERE uid = ?", (uid,))
            db.execute("DELETE FROM claimed_codes WHERE uid = ?", (uid,))
            db.execute("DELETE FROM accounts WHERE uid = ?", (uid,))

    def end_session(self, token: str) -> None:
        if token:
            with self._db() as db:
                db.execute("DELETE FROM auth_sessions WHERE digest = ?", (hashlib.sha256(token.encode()).hexdigest(),))

    def _trial_free(self, db, code: str, ip: str) -> bool:
        now = self._clock()
        db.execute("UPDATE passes SET address = '' WHERE kind = 'trial' AND address != '' AND created <= ?", (now - MONTH,))
        if code and db.execute("SELECT 1 FROM passes WHERE code = ? AND kind = 'trial'", (code,)).fetchone():
            return False
        here = db.execute("SELECT COUNT(*) FROM passes WHERE kind = 'trial' AND address = ? AND created > ?",
                          (self._address(ip), now - MONTH)).fetchone()[0]
        today = db.execute("SELECT COUNT(*) FROM passes WHERE kind = 'trial' AND created > ?", (now - 86400,)).fetchone()[0]
        return here < TRIALS_PER_ADDRESS and today < self.trials_per_day

    def state(self, code: str, ip: str) -> dict[str, object]:
        with self._db() as db:
            rows = db.execute(f"SELECT kind, COUNT(*) AS n FROM passes WHERE code = ? AND {OPEN} GROUP BY kind",
                              (code, self._clock() - PASS_SECONDS))
            left = {row["kind"]: row["n"] for row in rows}
            return {"sessions": left.get("paid", 0), "trial": bool(left.get("trial")) or self._trial_free(db, code, ip)}

    def can_start(self, code: str, ip: str) -> bool:
        state = self.state(code, ip)
        return bool(state["sessions"] or state["trial"])

    def begin(self, code: str, ip: str, interview_id: str) -> str:
        """Leagă interviul de o simulare: 'paid' sau 'trial'. Întâi cea începută, apoi una nouă."""
        with self._db() as db:
            now = self._clock()
            row = db.execute(f"SELECT id, kind FROM passes WHERE code = ? AND {OPEN} "
                             "ORDER BY kind = 'trial', starts DESC, id LIMIT 1", (code, now - PASS_SECONDS)).fetchone()
            if row is None:
                if not self._trial_free(db, code, ip):
                    raise BillingError(402, "Nu mai aveți simulări.")
                cursor = db.execute("INSERT INTO passes (code, kind, address, created) VALUES (?, 'trial', ?, ?)",
                                    (code, self._address(ip), self._clock()))
                row = {"id": cursor.lastrowid, "kind": "trial"}
            db.execute("UPDATE passes SET interview_id = ?, answers = 0, starts = starts + 1, "
                       "started = CASE WHEN kind = 'paid' THEN COALESCE(started, ?) ELSE ? END WHERE id = ?",
                       (interview_id, now, now, row["id"]))
            return row["kind"]

    def is_open(self, interview_id: str, code: str) -> bool:
        with self._db() as db:
            return bool(db.execute("SELECT 1 FROM passes WHERE interview_id = ? AND code = ? AND completed = 0 AND started > ?",
                                   (interview_id, code, self._clock() - PASS_SECONDS)).fetchone())

    def can_report(self, interview_id: str, code: str) -> bool:
        with self._db() as db:
            return bool(db.execute("SELECT 1 FROM passes WHERE interview_id = ? AND code = ? AND "
                                   "(started > ? OR (completed = 1 AND started > ?))",
                                   (interview_id, code, self._clock() - PASS_SECONDS, self._clock() - PASS_SECONDS - 3600)).fetchone())

    def finish(self, interview_id: str) -> None:
        with self._db() as db:
            db.execute("UPDATE passes SET completed = 1 WHERE interview_id = ? AND (kind = 'paid' OR answers >= ?)",
                       (interview_id, COMMIT_ANSWERS))

    def answered(self, interview_id: str) -> None:
        with self._db() as db:
            db.execute("UPDATE passes SET answers = answers + 1 WHERE interview_id = ?", (interview_id,))

    def take_face(self, interview_id: str) -> bool:
        with self._db() as db:
            return bool(db.execute("UPDATE passes SET faces = faces + 1 WHERE interview_id = ? AND completed = 0 "
                                   "AND faces < CASE WHEN kind = 'trial' THEN ? ELSE ? END",
                                   (interview_id, MAX_TRIAL_FACES, MAX_FACES)).rowcount)

    def grant(self, code: str, sessions: int) -> None:
        with self._db() as db:
            self._grant(db, self._canonical_code(db, code), sessions)

    def _grant(self, db, code: str, sessions: int) -> None:
        db.executemany("INSERT INTO passes (code, kind, created) VALUES (?, 'paid', ?)",
                       [(code, self._clock())] * sessions)

    def remember(self, name: str, make) -> str:
        """Valoarea ținută minte sub `name`; o face o singură dată."""
        with self._db() as db:
            row = db.execute("SELECT value FROM meta WHERE name = ?", (name,)).fetchone()
        if row:
            return row[0]
        value = make()
        with self._db() as db:
            db.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (name, value))
        return value

    def known(self, code: str) -> bool:
        with self._db() as db:
            return bool(code and db.execute("SELECT 1 FROM passes WHERE code = ? AND kind = 'paid'", (self._canonical_code(db, code),)).fetchone())

    def record_withdrawal(self, entry: dict, since: str, limit: int) -> dict | None:
        """Declarația de retragere, o singură dată pentru aceeași achiziție.
        None = prea multe declarații recente pentru cod."""
        with self._db() as db:
            latest = db.execute("SELECT session_id FROM orders WHERE code = ? ORDER BY created DESC, session_id DESC LIMIT 1",
                                (self._canonical_code(db, entry["code"]),)).fetchone()
            entry = {**entry, "purchase_version": latest[0] if latest else ""}
            existing = db.execute("SELECT * FROM withdrawals WHERE code = ? AND name = ? AND email = ? AND details = ? AND purchase_version = ?",
                                  tuple(entry[k] for k in ("code", "name", "email", "details", "purchase_version"))).fetchone()
            if existing:
                return {**dict(existing), "acknowledged": bool(existing["acknowledged"])}
            if db.execute("SELECT COUNT(*) FROM withdrawals WHERE code = ? AND received_at > ?", (entry["code"], since)).fetchone()[0] >= limit:
                return None
            db.execute("INSERT INTO withdrawals VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0)",
                       tuple(entry[k] for k in ("reference", "code", "name", "email", "details", "purchase_version", "received_at")))
            return {**entry, "acknowledged": False}

    def acknowledge_withdrawal(self, reference: str, notified: bool) -> None:
        with self._db() as db:
            db.execute("UPDATE withdrawals SET acknowledged = 1, operator_notified = ? WHERE reference = ?", (int(notified), reference))

    def fulfil(self, checkout: dict) -> str:
        """Trece plata în registru, o singură dată. Codul clientului, sau '' dacă nu e o plată de aici."""
        meta = checkout.get("metadata") or {}
        code, pack = clean_code(meta.get("comisia_cod")), PACKS.get(str(meta.get("comisia_pachet")))
        if checkout.get("payment_status") != "paid" or not checkout.get("id") or not code or not pack:
            return ""
        if checkout.get("amount_total") != pack[1] or checkout.get("currency") != CURRENCY:
            return ""
        with self._db() as db:
            uid = meta.get("comisia_account")
            if uid:
                account = db.execute("SELECT code FROM accounts WHERE uid = ?", (str(uid),)).fetchone()
                if not account or account["code"] != code:
                    return ""
            code = self._canonical_code(db, code)
            added = db.execute("INSERT OR IGNORE INTO orders VALUES (?, ?, ?, ?)",
                               (checkout["id"], code, meta["comisia_pachet"], self._clock())).rowcount
            if added:
                self._grant(db, code, pack[0])
        return code


# ---------- Stripe ----------

def _stripe(key: str, method: str, path: str, params: dict[str, str] | None = None, opener=urllib.request.urlopen) -> dict:
    data = urllib.parse.urlencode(params).encode() if params is not None else None
    return _send(key, method, STRIPE_API + path, data, "application/x-www-form-urlencoded", opener)


def _send(key: str, method: str, url: str, data: bytes | None, content_type: str, opener) -> dict:
    headers = {"Authorization": f"Bearer {key}", "Stripe-Version": STRIPE_VERSION}
    if data is not None:
        headers |= {"Content-Type": content_type, "Idempotency-Key": secrets.token_hex(16)}
    try:
        with opener(urllib.request.Request(url, data=data, method=method, headers=headers), timeout=20) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as error:
        try:
            detail = json.loads(error.read()).get("error", {})
        except (ValueError, AttributeError):
            detail = {}
        print(f"Stripe HTTP {error.code}: {detail.get('type')} {detail.get('code')} {detail.get('param')}")
        raise BillingError(502, "Plata nu poate fi deschisă acum. Încercați din nou.") from error
    except (OSError, ValueError) as error:
        print(f"Stripe: {type(error).__name__}")
        raise BillingError(502, "Plata nu poate fi deschisă acum. Încercați din nou.") from error


def _upload_icon(key: str, image: bytes, opener=urllib.request.urlopen) -> str:
    mark = secrets.token_hex(12)
    body = (f'--{mark}\r\nContent-Disposition: form-data; name="purpose"\r\n\r\nbusiness_icon\r\n--{mark}\r\n'
            'Content-Disposition: form-data; name="file"; filename="sigla.png"\r\nContent-Type: image/png\r\n\r\n'
            ).encode() + image + f"\r\n--{mark}--\r\n".encode()
    return str(_send(key, "POST", STRIPE_FILES, body, f"multipart/form-data; boundary={mark}", opener)["id"])


def checkout_icon(key: str, ledger: Ledger) -> dict[str, str]:
    """Sigla, urcată o dată în contul Stripe. Fără ea, plata merge la fel."""
    try:
        image = ICON.read_bytes()
        stamp = hashlib.sha256(key.encode() + image).hexdigest()[:24]
        file_id = ledger.remember(f"sigla-{stamp}", lambda: _upload_icon(key, image))
    except (BillingError, OSError, KeyError) as error:
        print(f"Sigla paginii de plată lipsește: {error}")
        return {}
    return {"branding_settings[icon][type]": "file", "branding_settings[icon][file]": file_id}


def create_checkout(key: str, pack: str, code: str, base_url: str, icon: dict[str, str] | None = None,
                    account_uid: str = "", account_email: str = "", **kwargs) -> str:
    """Adresa paginii de plată Stripe."""
    if pack not in PACKS:
        raise BillingError(400, "Pachet necunoscut")
    _, amount, name = PACKS[pack]
    session = _stripe(key, "POST", "/checkout/sessions", {
        "mode": "payment", "locale": "ro", "client_reference_id": code,
        "line_items[0][quantity]": "1",
        "line_items[0][price_data][currency]": CURRENCY,
        "line_items[0][price_data][unit_amount]": str(amount),
        "line_items[0][price_data][product_data][name]": name,
        "line_items[0][price_data][product_data][description]": DETAILS,
        **{f"branding_settings[{field}]": value for field, value in BRANDING.items()},
        **(icon or {}),
        "custom_text[submit][message]": "După plată reveniți pe site și puteți începe imediat. "
                                        "Simulare independentă de INM; nu garantează admiterea.",
        # pe extrasul de cont apare după numele contului Stripe
        "payment_intent_data[statement_descriptor_suffix]": "COMISIA",
        "metadata[comisia_cod]": code, "metadata[comisia_pachet]": pack,
        **({"metadata[comisia_account]": account_uid} if account_uid else {}),
        **({"customer_email": account_email} if account_email else {}),
        "metadata[comisia_termeni]": TERMS_VERSION,  # plata pornește numai cu termenii acceptați
        # apare pe chitanța trimisă de Stripe pe e-mail: de acolo se regăsește codul
        "payment_intent_data[description]": f"{name}. Codul achiziției: {code}",
        "success_url": f"{base_url}/?plata={{CHECKOUT_SESSION_ID}}",
        "cancel_url": f"{base_url}/?plata=anulata",
    }, **kwargs)
    url = str(session.get("url") or "")
    if not url.startswith("https://"):
        raise BillingError(502, "Plata nu poate fi deschisă acum. Încercați din nou.")
    return url


def fetch_checkout(key: str, session_id: str, **kwargs) -> dict:
    if not re.fullmatch(r"cs_(test|live)_[A-Za-z0-9]{10,200}", session_id):
        raise BillingError(400, "Plată necunoscută")
    return _stripe(key, "GET", f"/checkout/sessions/{session_id}", **kwargs)


def read_webhook(payload: bytes, header: str | None, secret: str, now: float | None = None) -> dict:
    """Evenimentul Stripe, numai dacă semnătura e bună și recentă."""
    parts = [p.split("=", 1) for p in (header or "").split(",") if "=" in p]
    stamp = next((v for k, v in parts if k.strip() == "t"), "")
    if not secret or not stamp.isdecimal() or abs((now or time.time()) - int(stamp)) > 300:
        raise BillingError(400, "Semnătură invalidă")
    expected = hmac.new(secret.encode(), stamp.encode() + b"." + payload, hashlib.sha256).hexdigest()
    if not any(hmac.compare_digest(expected.encode(), v.encode()) for k, v in parts if k.strip() == "v1"):
        raise BillingError(400, "Semnătură invalidă")
    event = json.loads(payload)
    if not isinstance(event, dict):
        raise BillingError(400, "Eveniment invalid")
    return event
