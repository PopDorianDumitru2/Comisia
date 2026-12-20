"""Registrul simulărilor în Firestore: aceleași reguli ca `billing.Ledger`.

Fiecare cod are un document cu simulările lui (`codes/{cod}`), deci folosirea
unei simulări e o tranzacție pe un singur document. Plățile (`orders/{sesiune}`)
se trec o singură dată, oricâte confirmări ar sosi deodată. Browserele nu au
acces la bază; scrie doar serverul, cu contul de serviciu.

Biblioteca Google se încarcă doar aici, când registrul e în Firestore.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time

from .billing import (COMMIT_ANSWERS, MAX_FACES, MAX_STARTS, MAX_TRIAL_FACES, MONTH, PACKS, PASS_SECONDS,
                      TRIALS_PER_ADDRESS, CURRENCY, BillingError, clean_code, new_code)

DAY = 86400


class FirestoreLedger:
    """Interfața lui `billing.Ledger`, peste un depozit de documente (`GoogleStore` sau `MemoryStore`)."""

    def __init__(self, store, trials_per_day: int = 40, clock=time.time) -> None:
        self.store, self.trials_per_day, self._clock = store, trials_per_day, clock
        self._salt = self.remember("salt", lambda: secrets.token_hex(16))

    # ---------- ajutoare ----------

    def _address(self, ip: str) -> str:
        return hmac.new(self._salt.encode(), ip.encode(), hashlib.sha256).hexdigest()[:24]

    @staticmethod
    def _digest(token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()

    def _open(self, p: dict, now: float) -> bool:
        if p["completed"] or p["starts"] >= MAX_STARTS:
            return False
        if p["kind"] == "trial":
            return p["answers"] < COMMIT_ANSWERS
        return p["started"] is None or p["started"] > now - PASS_SECONDS

    def _pass(self, kind: str) -> dict:
        return {"kind": kind, "interview_id": "", "answers": 0, "starts": 0, "faces": 0,
                "created": self._clock(), "started": None, "completed": False}

    @staticmethod
    def _passes(doc: dict | None) -> dict:
        return dict((doc or {}).get("passes") or {})

    def _canonical(self, tx, code: str) -> str:
        doc = tx.get("codes", code) if code else None
        uid = (doc or {}).get("claimed_by")
        if uid:
            account = tx.get("accounts", uid)
            if account:
                return account["code"]
        return code

    def _is_guest(self, doc: dict | None) -> bool:
        doc = doc or {}
        return not doc.get("owner") and not doc.get("claimed_by") and \
            not any(p["kind"] == "paid" for p in self._passes(doc).values())

    def _located(self, tx, interview_id: str):
        """(cod, documentul codului, id-ul simulării) pentru interviul dat, sau None."""
        link = tx.get("interviews", interview_id) if interview_id else None
        if not link:
            return None
        code = self._canonical(tx, link["code"])
        doc = tx.get("codes", code) or {}
        p = self._passes(doc).get(link["pass"])
        if not p or p["interview_id"] != interview_id:
            return None
        return code, doc, link["pass"]

    def _trial_free(self, tx, code_doc: dict | None, ip: str) -> bool:
        now = self._clock()
        if any(p["kind"] == "trial" for p in self._passes(code_doc).values()):
            return False
        here = [t for t in (tx.get("trial_addresses", self._address(ip)) or {}).get("stamps", []) if t > now - MONTH]
        today = [t for t in (tx.get("meta", "trials") or {}).get("stamps", []) if t > now - DAY]
        return len(here) < TRIALS_PER_ADDRESS and len(today) < self.trials_per_day

    def _sweep(self) -> None:
        """Adresele (derivate) mai vechi de o lună și sesiunile expirate dispar."""
        now = self._clock()
        for key, _ in self.store.query("trial_addresses", "last", "<", now - MONTH, 50):
            self.store.delete("trial_addresses", key)
        for key, _ in self.store.query("auth_sessions", "expires", "<=", now, 50):
            self.store.delete("auth_sessions", key)

    # ---------- conturi ----------

    def account(self, uid: str, email: str, verified: bool, guest_code: str = "") -> dict:
        def run(tx):
            now = self._clock()
            account = tx.get("accounts", uid)
            guest = tx.get("codes", guest_code) if guest_code else None
            if account:
                own = tx.get("codes", account["code"])
                account = {**account, "email": email, "verified": bool(verified), "updated": now}
            else:
                account = {"code": new_code(), "email": email, "verified": bool(verified), "created": now, "updated": now}
                own = None
            tx.set("accounts", uid, account)
            own = {**(own or {}), "owner": uid, "passes": self._passes(own)}
            if guest_code and guest_code != account["code"] and self._is_guest(guest):
                trials = {k: p for k, p in self._passes(guest).items() if p["kind"] == "trial"}
                if trials:
                    # O probă începută înainte de autentificare aparține aceluiași vizitator.
                    had_trial = any(p["kind"] == "trial" for p in own["passes"].values())
                    for key, p in trials.items():
                        own["passes"][key] = {**p, "completed": True} if had_trial else p
                    rest = {k: p for k, p in self._passes(guest).items() if k not in trials}
                    tx.set("codes", guest_code, {**guest, "claimed_by": uid, "passes": rest})
            tx.set("codes", account["code"], own)
            return {"uid": uid, **account}
        return self.store.run(run)

    def canonical_code(self, code: str) -> str:
        return self.store.run(lambda tx: self._canonical(tx, code))

    def guest_code(self, code: str) -> str:
        return code if code and self.store.run(lambda tx: self._is_guest(tx.get("codes", code))) else ""

    def unclaimed_purchase(self, code: str) -> bool:
        if not code:
            return False
        doc = self.store.run(lambda tx: tx.get("codes", code)) or {}
        return not doc.get("owner") and not doc.get("claimed_by") and \
            any(p["kind"] == "paid" for p in self._passes(doc).values())

    def claim(self, uid: str, code: str) -> str:
        def run(tx):
            account = tx.get("accounts", uid)
            if not account:
                raise BillingError(401, "Autentificați-vă în cont.")
            target = account["code"]
            doc = tx.get("codes", code) if code else None
            owner = (doc or {}).get("owner") or (doc or {}).get("claimed_by")
            if owner:
                if owner == uid:
                    return target
                raise BillingError(409, "Acest cod este deja asociat altui cont.")
            moved = self._passes(doc)
            if not any(p["kind"] == "paid" for p in moved.values()):
                raise BillingError(404, "Codul nu a fost găsit. Verificați chitanța.")
            own = tx.get("codes", target) or {"owner": uid}
            passes = self._passes(own)
            had_trial = any(p["kind"] == "trial" for p in passes.values())
            for key, p in moved.items():
                passes[key] = {**p, "completed": True} if had_trial and p["kind"] == "trial" else p
            tx.set("codes", code, {**doc, "claimed_by": uid, "passes": {}})
            tx.set("codes", target, {**own, "passes": passes})
            return target
        target = self.store.run(run)
        for key, order in self.store.query("orders", "code", "==", code, 100):
            self.store.set("orders", key, {**order, "code": target})
        return target

    def delete_account(self, uid: str) -> None:
        """Contul dispare: e-mailul, sesiunile și legătura cu codurile. Achizițiile
        rămân sub cod, fără date personale, pentru evidența contabilă."""
        for key, _ in self.store.query("auth_sessions", "uid", "==", uid, 500):
            self.store.delete("auth_sessions", key)
        for key, doc in self.store.query("codes", "claimed_by", "==", uid, 500):
            self.store.set("codes", key, {**doc, "claimed_by": ""})
        def run(tx):
            account = tx.get("accounts", uid)
            if account:
                own = tx.get("codes", account["code"])
                if own:
                    tx.set("codes", account["code"], {**own, "owner": ""})
                tx.delete("accounts", uid)
        self.store.run(run)

    # ---------- sesiunile de autentificare ----------

    def create_session(self, uid: str, expires: float, previous: str = "") -> str:
        self._sweep()
        def run(tx):
            existing = tx.get("auth_sessions", self._digest(previous)) if previous else None
            if existing and existing["uid"] == uid:
                tx.set("auth_sessions", self._digest(previous), {"uid": uid, "expires": expires})
                return previous
            if existing:
                tx.delete("auth_sessions", self._digest(previous))
            token = secrets.token_urlsafe(32)
            tx.set("auth_sessions", self._digest(token), {"uid": uid, "expires": expires})
            return token
        return self.store.run(run)

    def session_account(self, token: str) -> dict | None:
        if not token:
            return None
        def run(tx):
            session = tx.get("auth_sessions", self._digest(token))
            if not session or session["expires"] <= self._clock():
                return None
            account = tx.get("accounts", session["uid"])
            return {"uid": session["uid"], **account} if account else None
        return self.store.run(run)

    def end_session(self, token: str) -> None:
        if token:
            self.store.delete("auth_sessions", self._digest(token))

    # ---------- simulările ----------

    def state(self, code: str, ip: str) -> dict[str, object]:
        def run(tx):
            doc = tx.get("codes", code) if code else None
            now = self._clock()
            open_ = [p for p in self._passes(doc).values() if self._open(p, now)]
            paid = sum(p["kind"] == "paid" for p in open_)
            trial = any(p["kind"] == "trial" for p in open_) or self._trial_free(tx, doc, ip)
            return {"sessions": paid, "trial": trial}
        return self.store.run(run)

    def can_start(self, code: str, ip: str) -> bool:
        state = self.state(code, ip)
        return bool(state["sessions"] or state["trial"])

    def begin(self, code: str, ip: str, interview_id: str) -> str:
        """Leagă interviul de o simulare: 'paid' sau 'trial'. Întâi cea începută, apoi una nouă."""
        self._sweep()
        def run(tx):
            now = self._clock()
            doc = tx.get("codes", code) or {}
            passes = self._passes(doc)
            open_ = [(k, p) for k, p in passes.items() if self._open(p, now)]
            open_.sort(key=lambda item: (item[1]["kind"] == "trial", -item[1]["starts"], item[1]["created"], item[0]))
            if open_:
                key, p = open_[0]
            else:
                address = self._address(ip)
                stamps = tx.get("trial_addresses", address)
                trials = tx.get("meta", "trials")
                if not self._trial_free(tx, doc, ip):
                    raise BillingError(402, "Nu mai aveți simulări.")
                key, p = secrets.token_hex(8), self._pass("trial")
                here = [t for t in (stamps or {}).get("stamps", []) if t > now - MONTH] + [now]
                today = [t for t in (trials or {}).get("stamps", []) if t > now - DAY] + [now]
                tx.set("trial_addresses", address, {"stamps": here, "last": now})
                tx.set("meta", "trials", {"stamps": today})
            started = (p["started"] or now) if p["kind"] == "paid" else now
            passes[key] = {**p, "interview_id": interview_id, "answers": 0, "starts": p["starts"] + 1, "started": started}
            tx.set("codes", code, {**doc, "passes": passes})
            tx.set("interviews", interview_id, {"code": code, "pass": key, "created": now})
            return p["kind"]
        return self.store.run(run)

    def is_open(self, interview_id: str, code: str) -> bool:
        def run(tx):
            found = self._located(tx, interview_id)
            if not found or found[0] != code:
                return False
            p = found[1]["passes"][found[2]]
            return not p["completed"] and (p["started"] or 0) > self._clock() - PASS_SECONDS
        return self.store.run(run)

    def can_report(self, interview_id: str, code: str) -> bool:
        def run(tx):
            found = self._located(tx, interview_id)
            if not found or found[0] != code:
                return False
            p, limit = found[1]["passes"][found[2]], self._clock() - PASS_SECONDS
            started = p["started"] or 0
            return started > limit or (p["completed"] and started > limit - 3600)
        return self.store.run(run)

    def _change(self, interview_id: str, change) -> bool:
        def run(tx):
            found = self._located(tx, interview_id)
            if not found:
                return False
            code, doc, key = found
            p = change(dict(doc["passes"][key]))
            if p is None:
                return False
            tx.set("codes", code, {**doc, "passes": {**doc["passes"], key: p}})
            return True
        return self.store.run(run)

    def finish(self, interview_id: str) -> None:
        self._change(interview_id, lambda p: {**p, "completed": True}
                     if p["kind"] == "paid" or p["answers"] >= COMMIT_ANSWERS else None)

    def answered(self, interview_id: str) -> None:
        self._change(interview_id, lambda p: {**p, "answers": p["answers"] + 1})

    def take_face(self, interview_id: str) -> bool:
        def change(p):
            limit = MAX_TRIAL_FACES if p["kind"] == "trial" else MAX_FACES
            return {**p, "faces": p["faces"] + 1} if not p["completed"] and p["faces"] < limit else None
        return self._change(interview_id, change)

    def _grant(self, tx, code: str, sessions: int, doc: dict | None = None) -> None:
        doc = doc if doc is not None else (tx.get("codes", code) or {})
        passes = self._passes(doc)
        for _ in range(sessions):
            passes[secrets.token_hex(8)] = self._pass("paid")
        tx.set("codes", code, {**doc, "passes": passes})

    def grant(self, code: str, sessions: int) -> None:
        def run(tx):
            target = self._canonical(tx, code)
            self._grant(tx, target, sessions, tx.get("codes", target) or {})
        self.store.run(run)

    def remember(self, name: str, make) -> str:
        """Valoarea ținută minte sub `name`; o face o singură dată."""
        found = self.store.run(lambda tx: tx.get("meta", name))
        if found:
            return found["value"]
        value = make()
        def run(tx):
            existing = tx.get("meta", name)
            if existing:
                return existing["value"]
            tx.set("meta", name, {"value": value})
            return value
        return self.store.run(run)

    def known(self, code: str) -> bool:
        if not code:
            return False
        def run(tx):
            doc = tx.get("codes", self._canonical(tx, code))
            return any(p["kind"] == "paid" for p in self._passes(doc).values())
        return self.store.run(run)

    def fulfil(self, checkout: dict) -> str:
        """Trece plata în registru, o singură dată. Codul clientului, sau '' dacă nu e o plată de aici."""
        meta = checkout.get("metadata") or {}
        code, pack = clean_code(meta.get("comisia_cod")), PACKS.get(str(meta.get("comisia_pachet")))
        if checkout.get("payment_status") != "paid" or not checkout.get("id") or not code or not pack:
            return ""
        if checkout.get("amount_total") != pack[1] or checkout.get("currency") != CURRENCY:
            return ""
        def run(tx):
            uid = meta.get("comisia_account")
            if uid:
                account = tx.get("accounts", str(uid))
                if not account or account["code"] != code:
                    return ""
            target = self._canonical(tx, code)
            order = tx.get("orders", checkout["id"])
            doc = tx.get("codes", target) or {}
            if not order:
                tx.set("orders", checkout["id"], {"code": target, "pack": meta["comisia_pachet"], "created": self._clock()})
                self._grant(tx, target, pack[0], doc)
            return target
        return self.store.run(run)

    # ---------- retragerea ----------

    def record_withdrawal(self, entry: dict, since: str, limit: int) -> dict | None:
        canonical = self.canonical_code(entry["code"])
        orders = sorted(self.store.query("orders", "code", "==", canonical, 500),
                        key=lambda item: (item[1]["created"], item[0]), reverse=True)
        entry = {**entry, "purchase_version": orders[0][0] if orders else ""}
        key = hashlib.sha256("\x1f".join(entry[k] for k in ("code", "name", "email", "details", "purchase_version")).encode()).hexdigest()
        recent = sum(1 for _, w in self.store.query("withdrawals", "code", "==", entry["code"], 500) if w["received_at"] > since)
        def run(tx):
            existing = tx.get("withdrawals", key)
            if existing:
                return existing
            if recent >= limit:
                return None
            record = {**entry, "acknowledged": False, "operator_notified": False}
            tx.set("withdrawals", key, record)
            return record
        return self.store.run(run)

    def acknowledge_withdrawal(self, reference: str, notified: bool) -> None:
        for key, record in self.store.query("withdrawals", "reference", "==", reference, 1):
            self.store.set("withdrawals", key, {**record, "acknowledged": True, "operator_notified": notified})


def open_ledger(settings):
    """Registrul ales prin configurare: Firestore dacă e dat proiectul, altfel SQLite."""
    if settings.firestore_project:
        return FirestoreLedger(GoogleStore(settings.firestore_project), settings.trials_per_day)
    from .billing import Ledger
    return Ledger(settings.data_dir / "comisia.db", settings.trials_per_day)


# ---------- depozitele ----------

class MemoryStore:
    """Firestore în memorie, pentru teste și dezvoltare: aceleași operații, o tranzacție odată."""

    def __init__(self) -> None:
        self.data: dict[str, dict[str, dict]] = {}
        self._lock = threading.RLock()

    def run(self, fn):
        with self._lock:
            tx = _MemoryTx(self.data)
            result = fn(tx)
            for (collection, key), value in tx.writes.items():
                if value is None:
                    self.data.get(collection, {}).pop(key, None)
                else:
                    self.data.setdefault(collection, {})[key] = value
            return result

    def query(self, collection: str, field: str, op: str, value, limit: int) -> list[tuple[str, dict]]:
        test = {"==": lambda a: a == value, "<": lambda a: a < value, "<=": lambda a: a <= value}[op]
        with self._lock:
            rows = [(k, _copy(v)) for k, v in self.data.get(collection, {}).items() if field in v and test(v[field])]
        return rows[:limit]

    def set(self, collection: str, key: str, value: dict) -> None:
        self.run(lambda tx: tx.set(collection, key, value))

    def delete(self, collection: str, key: str) -> None:
        self.run(lambda tx: tx.delete(collection, key))


def _copy(value):
    if isinstance(value, dict):
        return {k: _copy(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_copy(v) for v in value]
    return value


class _MemoryTx:
    def __init__(self, data) -> None:
        self.data, self.writes = data, {}

    def get(self, collection: str, key: str) -> dict | None:
        if self.writes:
            raise RuntimeError("Firestore cere toate citirile înaintea scrierilor")
        value = self.data.get(collection, {}).get(key)
        return _copy(value) if value is not None else None

    def set(self, collection: str, key: str, value: dict) -> None:
        self.writes[(collection, key)] = _copy(value)

    def delete(self, collection: str, key: str) -> None:
        self.writes[(collection, key)] = None


class GoogleStore:
    """Firestore adevărat. Cheia vine din GOOGLE_APPLICATION_CREDENTIALS."""

    def __init__(self, project: str, database: str = "(default)", prefix: str = "") -> None:
        from google.cloud import firestore  # dependență doar pentru registrul în Firestore
        from google.cloud.firestore_v1.base_query import FieldFilter
        self._firestore, self._filter = firestore, FieldFilter
        self.client = firestore.Client(project=project, database=database)
        self.prefix = prefix

    def _ref(self, collection: str, key: str):
        return self.client.collection(self.prefix + collection).document(key)

    def run(self, fn):
        store = self

        class Tx:
            def __init__(self, transaction) -> None:
                self.transaction = transaction

            def get(self, collection, key):
                snapshot = store._ref(collection, key).get(transaction=self.transaction)
                return snapshot.to_dict() if snapshot.exists else None

            def set(self, collection, key, value):
                self.transaction.set(store._ref(collection, key), value)

            def delete(self, collection, key):
                self.transaction.delete(store._ref(collection, key))

        @self._firestore.transactional
        def attempt(transaction):
            return fn(Tx(transaction))
        return attempt(self.client.transaction())

    def query(self, collection, field, op, value, limit):
        query = self.client.collection(self.prefix + collection).where(filter=self._filter(field, op, value)).limit(limit)
        return [(snapshot.id, snapshot.to_dict()) for snapshot in query.stream()]

    def set(self, collection, key, value):
        self._ref(collection, key).set(value)

    def delete(self, collection, key):
        self._ref(collection, key).delete()
