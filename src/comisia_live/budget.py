from __future__ import annotations

import json
import math
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

# Reguli de facturare presupuse pentru Simli: minim 1 minut per sesiune,
# apoi increment de 5 secunde. Contorul e conservator: orice sesiune pornită
# (chiar eșuată la start) se taxează cel puțin minimul.
MIN_BILLABLE_SECONDS = 60
BILLING_STEP_SECONDS = 5


def billable_seconds(elapsed_seconds: float) -> int:
    """Secunde facturabile pentru o sesiune de `elapsed_seconds`."""
    if elapsed_seconds <= 0:
        return MIN_BILLABLE_SECONDS
    stepped = math.ceil(elapsed_seconds / BILLING_STEP_SECONDS) * BILLING_STEP_SECONDS
    return max(MIN_BILLABLE_SECONDS, int(stepped))


@dataclass(frozen=True)
class StartDecision:
    allowed: bool
    reason: str  # "ok" | "already_active" | "budget_exhausted" | "state_unreadable"
    allowed_seconds: int  # cât poate rula sesiunea înainte de oprirea forțată


@dataclass(frozen=True)
class SessionCharge:
    billable_seconds: int
    cost_usd: float
    spent_usd: float
    remaining_usd: float


class SimliBudget:
    """Limită dură de cost pentru sesiunile Simli.

    - o singură sesiune activă odată;
    - refuză pornirea dacă nici minimul de 1 minut nu mai încape în buget;
    - sesiunea e plafonată la `max_session_seconds` și la secundele care
      încap în bugetul rămas, oricare e mai mic;
    - cheltuiala se persistă într-un fișier JSON (dacă e configurat), ca
      limita să supraviețuiască restartului procesului. Dacă procesul moare
      cu o sesiune activă, la repornire sesiunea e taxată conservator
      (durata scursă, plafonată la maximul per sesiune).
    """

    def __init__(
        self,
        budget_usd: float = 5.0,
        rate_usd_per_min: float = 0.01,
        max_session_seconds: int = 1800,
        state_file: str | Path | None = None,
        clock: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], float] = time.time,
    ) -> None:
        self.budget_usd = max(0.0, float(budget_usd))
        self.rate_usd_per_min = float(rate_usd_per_min) if rate_usd_per_min > 0 else 0.01
        self.max_session_seconds = max(MIN_BILLABLE_SECONDS, int(max_session_seconds))
        self.state_file = Path(state_file) if state_file else None
        self._clock = clock
        self._wall_clock = wall_clock
        self._lock = threading.Lock()
        self._spent_usd = 0.0
        self._sessions_started = 0
        self._total_billable_seconds = 0
        self._active_since: float | None = None
        self._state_unreadable = False
        self._load_state()

    # -- stare ------------------------------------------------------------
    @property
    def spent_usd(self) -> float:
        return self._spent_usd

    @property
    def remaining_usd(self) -> float:
        return max(0.0, self.budget_usd - self._spent_usd)

    @property
    def active(self) -> bool:
        return self._active_since is not None

    @property
    def sessions_started(self) -> int:
        return self._sessions_started

    @property
    def total_billable_seconds(self) -> int:
        return self._total_billable_seconds

    @property
    def minimum_session_cost_usd(self) -> float:
        return self.rate_usd_per_min  # 1 minut minim

    def _cost_for_billable(self, seconds: int) -> float:
        return seconds / 60.0 * self.rate_usd_per_min

    def allowed_seconds_for_new_session(self) -> int:
        """Secunde maxime pentru o sesiune nouă fără a depăși bugetul."""
        affordable_minutes = self.remaining_usd / self.rate_usd_per_min
        affordable_seconds = int(affordable_minutes * 60)
        # Rotunjim în jos la pasul de facturare: nu promitem secunde
        # care, taxate, ar trece peste buget.
        affordable_seconds = (affordable_seconds // BILLING_STEP_SECONDS) * BILLING_STEP_SECONDS
        return min(self.max_session_seconds, affordable_seconds)

    # -- ciclu de viață ---------------------------------------------------
    def start(self) -> StartDecision:
        with self._lock:
            if self._state_unreadable:
                return StartDecision(False, "state_unreadable", 0)
            if self.active:
                return StartDecision(False, "already_active", 0)
            allowed = self.allowed_seconds_for_new_session()
            if allowed < MIN_BILLABLE_SECONDS:
                return StartDecision(False, "budget_exhausted", 0)
            self._active_since = self._clock()
            self._sessions_started += 1
            self._save_state(active_started_at=self._wall_clock())
            return StartDecision(True, "ok", allowed)

    def elapsed_seconds(self) -> float:
        if self._active_since is None:
            return 0.0
        return max(0.0, self._clock() - self._active_since)

    def projected_spent_usd(self) -> float:
        """Cheltuiala totală dacă sesiunea activă s-ar opri acum."""
        if not self.active:
            return self._spent_usd
        return self._spent_usd + self._cost_for_billable(billable_seconds(self.elapsed_seconds()))

    def stop_reason(self) -> str | None:
        """Motivul pentru care sesiunea activă trebuie oprită acum, dacă există."""
        if not self.active:
            return None
        elapsed = self.elapsed_seconds()
        if elapsed >= self.max_session_seconds:
            return "max_session_seconds"
        # Oprim înainte ca următorul pas de facturare să depășească bugetul.
        if self._spent_usd + self._cost_for_billable(billable_seconds(elapsed + BILLING_STEP_SECONDS)) > self.budget_usd + 1e-9:
            # ...dar nu înainte de minimul deja taxat oricum.
            if elapsed >= MIN_BILLABLE_SECONDS:
                return "budget_exhausted"
        return None

    def stop(self) -> SessionCharge | None:
        with self._lock:
            if not self.active:
                return None
            billed = billable_seconds(self.elapsed_seconds())
            cost = self._cost_for_billable(billed)
            self._spent_usd += cost
            self._total_billable_seconds += billed
            self._active_since = None
            self._save_state(active_started_at=None)
            return SessionCharge(
                billable_seconds=billed,
                cost_usd=cost,
                spent_usd=self._spent_usd,
                remaining_usd=self.remaining_usd,
            )

    def snapshot(self) -> dict[str, object]:
        return {
            "budget_usd": self.budget_usd,
            "rate_usd_per_min": self.rate_usd_per_min,
            "max_session_seconds": self.max_session_seconds,
            "spent_usd": round(self._spent_usd, 6),
            "remaining_usd": round(self.remaining_usd, 6),
            "sessions_started": self._sessions_started,
            "total_billable_minutes": round(self._total_billable_seconds / 60.0, 4),
            "active_session": self.active,
        }

    # -- persistență ------------------------------------------------------
    def _load_state(self) -> None:
        if self.state_file is None or not self.state_file.is_file():
            return
        try:
            data = json.loads(self.state_file.read_text(encoding="utf-8"))
            self._spent_usd = max(0.0, float(data.get("spent_usd", 0.0)))
            self._sessions_started = int(data.get("sessions_started", 0))
            self._total_billable_seconds = int(data.get("total_billable_seconds", 0))
            active_started_at = data.get("active_started_at")
        except Exception:
            # Fail-closed: stare coruptă = nu mai pornim sesiuni plătite.
            self._state_unreadable = True
            return
        if active_started_at:
            # Procesul anterior a murit cu sesiune activă: taxăm conservator
            # durata scursă, plafonată la maximul per sesiune.
            elapsed = min(
                float(self.max_session_seconds),
                max(0.0, self._wall_clock() - float(active_started_at)),
            )
            billed = billable_seconds(elapsed)
            self._spent_usd += self._cost_for_billable(billed)
            self._total_billable_seconds += billed
            self._save_state(active_started_at=None)

    def _save_state(self, active_started_at: float | None) -> None:
        if self.state_file is None:
            return
        payload = {
            "spent_usd": self._spent_usd,
            "sessions_started": self._sessions_started,
            "total_billable_seconds": self._total_billable_seconds,
            "active_started_at": active_started_at,
        }
        try:
            self.state_file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.state_file.with_suffix(self.state_file.suffix + ".tmp")
            tmp.write_text(json.dumps(payload), encoding="utf-8")
            os.replace(tmp, self.state_file)
        except Exception:
            # Dacă nu putem persista, următoarea pornire nu vede cheltuiala;
            # marcăm starea ca nesigură și refuzăm sesiuni noi (fail-closed).
            self._state_unreadable = True


def budget_snapshot(
    budget_usd: float,
    rate_usd_per_min: float,
    max_session_seconds: int,
    state_file: str | Path | None,
) -> dict[str, object]:
    """Snapshot read-only din fișierul de stare (pentru /api/config).

    Nu creează contor și nu modifică starea; procesul agent e singurul
    care scrie. Fără fișier de stare, cheltuiala raportată e 0.
    """
    spent = 0.0
    sessions = 0
    billable = 0
    active = False
    if state_file and Path(state_file).is_file():
        try:
            data = json.loads(Path(state_file).read_text(encoding="utf-8"))
            spent = max(0.0, float(data.get("spent_usd", 0.0)))
            sessions = int(data.get("sessions_started", 0))
            billable = int(data.get("total_billable_seconds", 0))
            active = bool(data.get("active_started_at"))
        except Exception:
            spent = float(budget_usd)  # fail-closed în raportare
    return {
        "budget_usd": budget_usd,
        "rate_usd_per_min": rate_usd_per_min,
        "max_session_seconds": max_session_seconds,
        "spent_usd": round(spent, 6),
        "remaining_usd": round(max(0.0, budget_usd - spent), 6),
        "sessions_started": sessions,
        "total_billable_minutes": round(billable / 60.0, 4),
        "active_session": active,
    }
