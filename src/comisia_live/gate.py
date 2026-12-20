from __future__ import annotations

import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass
from typing import Callable


@dataclass
class _Entry:
    ticket_id: str
    client_id: str
    state: str  # "active" | "queued"
    created_at: float
    last_seen_at: float
    admitted_at: float | None = None
    started: bool = False
    group_id: str = ""


@dataclass(frozen=True)
class GateStatus:
    ticket_id: str
    state: str  # "active" | "queued" | "unknown"
    position: int | None  # 1-indexat în coadă; None dacă activ/necunoscut
    estimated_wait_seconds: int
    active_sessions: int
    queued_sessions: int
    max_concurrent_sessions: int

    def as_dict(self) -> dict[str, object]:
        return {
            "ticket_id": self.ticket_id,
            "state": self.state,
            "admitted": self.state == "active",
            "position": self.position,
            "estimated_wait_seconds": self.estimated_wait_seconds,
            "active_sessions": self.active_sessions,
            "queued_sessions": self.queued_sessions,
            "max_concurrent_sessions": self.max_concurrent_sessions,
        }


class SessionGate:
    """Poartă de concurență pentru sesiunile live (Simli).

    Invarianți:
    - niciodată mai multe sesiuni active decât ``max_concurrent``;
    - locul se eliberează la release, la expirarea heartbeat-ului sau a
      intervalului maxim admis;
    - reconectarea la un interviu în curs are prioritate în coadă.

    Starea e în memorie, per proces token-server. Pentru mai multe procese
    ar trebui un store partajat (Redis etc.); vezi README.
    """

    def __init__(
        self,
        max_concurrent: int = 1,
        heartbeat_timeout_seconds: float = 45.0,
        expected_session_seconds: float = 900.0,
        clock: Callable[[], float] = time.monotonic,
        idle_timeout_seconds: float | None = None,
        max_active_seconds: float | None = None,
    ) -> None:
        self.max_concurrent = max(1, int(max_concurrent))
        self.heartbeat_timeout_seconds = max(1.0, float(heartbeat_timeout_seconds))
        self.expected_session_seconds = max(1.0, float(expected_session_seconds))
        self.idle_timeout_seconds = idle_timeout_seconds
        self.max_active_seconds = max_active_seconds
        self._clock = clock
        self._lock = threading.Lock()
        self._active: dict[str, _Entry] = {}
        self._queue: deque[_Entry] = deque()
        self._by_client: dict[str, str] = {}

    # -- operații publice -------------------------------------------------

    def acquire(self, client_id: str | None = None, priority: bool = False,
                group_id: str = "", group_limit: int = 0) -> GateStatus | None:
        """Cere un loc. Idempotent per client_id: un retry nu dublează coada."""
        with self._lock:
            now = self._clock()
            self._prune(now)
            if client_id:
                existing = self._find(self._by_client.get(client_id, ""))
                if existing is not None:
                    existing.last_seen_at = now
                    if priority:
                        existing.started = True
                    if priority and existing.state == "queued":
                        self._queue.remove(existing)
                        self._queue.appendleft(existing)
                    self._promote(now)
                    return self._status(existing, now)
            if group_id and group_limit:
                count = sum(entry.group_id == group_id for entry in list(self._active.values()) + list(self._queue))
                if count >= group_limit:
                    return None
            entry = _Entry(
                ticket_id=uuid.uuid4().hex,
                client_id=client_id or uuid.uuid4().hex,
                state="queued",
                created_at=now,
                last_seen_at=now,
                started=priority,
                group_id=group_id,
            )
            if priority:
                self._queue.appendleft(entry)
            else:
                self._queue.append(entry)
            self._by_client[entry.client_id] = entry.ticket_id
            self._promote(now)
            return self._status(entry, now)

    def owns(self, ticket_id: str, client_id: str) -> bool:
        with self._lock:
            now = self._clock()
            self._prune(now)
            self._promote(now)
            entry = self._find(ticket_id)
            return entry is not None and entry.client_id == client_id

    def mark_started(self, ticket_id: str) -> bool:
        with self._lock:
            now = self._clock()
            self._prune(now)
            self._promote(now)
            entry = self._active.get(ticket_id)
            if entry is None:
                return False
            entry.started = True
            return True

    def heartbeat(self, ticket_id: str) -> GateStatus:
        with self._lock:
            now = self._clock()
            self._prune(now)
            entry = self._find(ticket_id)
            if entry is None:
                return self._unknown(ticket_id)
            entry.last_seen_at = now
            self._promote(now)
            return self._status(entry, now)

    def status(self, ticket_id: str) -> GateStatus:
        with self._lock:
            now = self._clock()
            self._prune(now)
            self._promote(now)
            entry = self._find(ticket_id)
            if entry is None:
                return self._unknown(ticket_id)
            return self._status(entry, now)

    def release(self, ticket_id: str) -> bool:
        """Eliberează locul (final/anulare). True dacă biletul exista."""
        with self._lock:
            now = self._clock()
            self._prune(now)
            entry = self._find(ticket_id)
            if entry is None:
                return False
            self._remove(entry)
            self._promote(now)
            return True

    def is_admitted(self, ticket_id: str) -> bool:
        with self._lock:
            now = self._clock()
            self._prune(now)
            self._promote(now)
            return ticket_id in self._active

    def snapshot(self) -> dict[str, object]:
        with self._lock:
            now = self._clock()
            self._prune(now)
            self._promote(now)
            return {
                "max_concurrent_sessions": self.max_concurrent,
                "active_sessions": len(self._active),
                "queued_sessions": len(self._queue),
                "heartbeat_timeout_seconds": self.heartbeat_timeout_seconds,
                "expected_session_seconds": self.expected_session_seconds,
            }

    # -- intern ------------------------------------------------------------

    def _find(self, ticket_id: str) -> _Entry | None:
        if ticket_id in self._active:
            return self._active[ticket_id]
        for entry in self._queue:
            if entry.ticket_id == ticket_id:
                return entry
        return None

    def _remove(self, entry: _Entry) -> None:
        self._active.pop(entry.ticket_id, None)
        try:
            self._queue.remove(entry)
        except ValueError:
            pass
        if self._by_client.get(entry.client_id) == entry.ticket_id:
            del self._by_client[entry.client_id]

    def _prune(self, now: float) -> None:
        """Scoate intrările abandonate sau care au depășit timpul admis."""
        stale = [
            entry
            for entry in list(self._active.values()) + list(self._queue)
            # în coadă tabul poate fi în fundal, unde browserul rărește cererile
            if now - entry.last_seen_at > self.heartbeat_timeout_seconds * (1 if entry.ticket_id in self._active else 4)
            or self._active_expired(entry, now)
        ]
        for entry in stale:
            self._remove(entry)

    def _active_expired(self, entry: _Entry, now: float) -> bool:
        if entry.admitted_at is None:
            return False
        elapsed = now - entry.admitted_at
        return ((self.max_active_seconds is not None and elapsed >= self.max_active_seconds)
                or (not entry.started and self.idle_timeout_seconds is not None and elapsed >= self.idle_timeout_seconds))

    def _promote(self, now: float) -> None:
        while self._queue and len(self._active) < self.max_concurrent:
            entry = self._queue.popleft()
            entry.state = "active"
            entry.admitted_at = now
            # Fereastra de heartbeat repornește la admitere, ca frontendul
            # să aibă timp să vadă promovarea la următorul poll.
            entry.last_seen_at = max(entry.last_seen_at, now)
            self._active[entry.ticket_id] = entry

    def _status(self, entry: _Entry, now: float) -> GateStatus:
        if entry.state == "active":
            return GateStatus(
                ticket_id=entry.ticket_id,
                state="active",
                position=None,
                estimated_wait_seconds=0,
                active_sessions=len(self._active),
                queued_sessions=len(self._queue),
                max_concurrent_sessions=self.max_concurrent,
            )
        position = list(self._queue).index(entry) + 1
        return GateStatus(
            ticket_id=entry.ticket_id,
            state="queued",
            position=position,
            estimated_wait_seconds=self._estimate_wait(position, now),
            active_sessions=len(self._active),
            queued_sessions=len(self._queue),
            max_concurrent_sessions=self.max_concurrent,
        )

    def _unknown(self, ticket_id: str) -> GateStatus:
        return GateStatus(
            ticket_id=ticket_id,
            state="unknown",
            position=None,
            estimated_wait_seconds=0,
            active_sessions=len(self._active),
            queued_sessions=len(self._queue),
            max_concurrent_sessions=self.max_concurrent,
        )

    def _estimate_wait(self, position: int, now: float) -> int:
        """Estimare grosieră: simulăm sloturile ca fiecare sesiune ar dura
        ``expected_session_seconds``. Nu e o promisiune, e un ordin de mărime
        pentru afișare."""
        free_at = sorted(
            max(30.0, self.expected_session_seconds - (now - (e.admitted_at or now)))
            for e in self._active.values()
        )
        while len(free_at) < self.max_concurrent:
            free_at.append(0.0)
        wait = 0.0
        for _ in range(position):
            earliest = min(range(len(free_at)), key=lambda i: free_at[i])
            wait = free_at[earliest]
            free_at[earliest] = wait + self.expected_session_seconds
        return int(round(wait))
