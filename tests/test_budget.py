import asyncio
import json
import tempfile
from pathlib import Path

from comisia_live.agent import AvatarManager
from comisia_live.budget import SimliBudget, billable_seconds, budget_snapshot
from comisia_live.config import Settings


class FakeClock:
    def __init__(self, start=1000.0):
        self.now = start

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


def test_billable_seconds_minimum_and_steps():
    assert billable_seconds(0) == 60
    assert billable_seconds(30) == 60
    assert billable_seconds(60) == 60
    assert billable_seconds(61) == 65
    assert billable_seconds(64) == 65
    assert billable_seconds(65) == 65
    assert billable_seconds(66) == 70


def test_refuses_when_minimum_minute_does_not_fit():
    budget = SimliBudget(budget_usd=0.005, rate_usd_per_min=0.01)
    decision = budget.start()
    assert not decision.allowed
    assert decision.reason == "budget_exhausted"
    assert not budget.active


def test_single_active_session_and_charge_on_stop():
    clock = FakeClock()
    budget = SimliBudget(budget_usd=5, rate_usd_per_min=0.01, clock=clock)
    assert budget.start().allowed
    second = budget.start()
    assert not second.allowed
    assert second.reason == "already_active"
    clock.advance(61)
    charge = budget.stop()
    assert charge.billable_seconds == 65
    assert abs(charge.cost_usd - 65 / 60 * 0.01) < 1e-9
    assert abs(budget.spent_usd - charge.cost_usd) < 1e-9
    assert budget.stop() is None


def test_allowed_seconds_capped_by_budget_and_max_session():
    # 0,02 USD la 0,01/min = 2 minute, chiar dacă maximul per sesiune e mai mare.
    budget = SimliBudget(budget_usd=0.02, rate_usd_per_min=0.01, max_session_seconds=1800)
    decision = budget.start()
    assert decision.allowed
    assert decision.allowed_seconds == 120
    budget.stop()
    # Maximul per sesiune plafonează chiar cu buget mare.
    budget2 = SimliBudget(budget_usd=5, rate_usd_per_min=0.01, max_session_seconds=300)
    assert budget2.start().allowed_seconds == 300


def test_stop_reason_at_max_session_and_budget():
    clock = FakeClock()
    budget = SimliBudget(
        budget_usd=5, rate_usd_per_min=0.01, max_session_seconds=120, clock=clock
    )
    budget.start()
    clock.advance(119)
    assert budget.stop_reason() is None
    clock.advance(1)
    assert budget.stop_reason() == "max_session_seconds"

    clock2 = FakeClock()
    budget2 = SimliBudget(budget_usd=0.02, rate_usd_per_min=0.01, clock=clock2)
    budget2.start()
    clock2.advance(115)
    assert budget2.stop_reason() is None
    clock2.advance(5)  # următorul pas de 5 s ar depăși bugetul
    assert budget2.stop_reason() == "budget_exhausted"


def test_spent_persists_across_restart_and_crash_recovery():
    with tempfile.TemporaryDirectory() as tmp:
        state = Path(tmp) / "budget.json"
        clock = FakeClock()
        wall = FakeClock(start=1_700_000_000.0)
        budget = SimliBudget(
            budget_usd=5, rate_usd_per_min=0.01, state_file=state,
            clock=clock, wall_clock=wall,
        )
        budget.start()
        clock.advance(30)
        budget.stop()  # minim 1 minut
        reloaded = SimliBudget(budget_usd=5, rate_usd_per_min=0.01, state_file=state)
        assert abs(reloaded.spent_usd - 0.01) < 1e-9
        assert reloaded.sessions_started == 1

        # Proces mort cu sesiune activă: la repornire se taxează durata scursă.
        crashed = SimliBudget(
            budget_usd=5, rate_usd_per_min=0.01, max_session_seconds=600,
            state_file=state, clock=clock, wall_clock=wall,
        )
        crashed.start()
        wall.advance(180)  # 3 minute până la repornire
        recovered = SimliBudget(
            budget_usd=5, rate_usd_per_min=0.01, max_session_seconds=600,
            state_file=state, wall_clock=wall,
        )
        assert abs(recovered.spent_usd - (0.01 + 0.03)) < 1e-9
        assert not recovered.active


def test_corrupt_state_fails_closed():
    with tempfile.TemporaryDirectory() as tmp:
        state = Path(tmp) / "budget.json"
        state.write_text("{nu-i json", encoding="utf-8")
        budget = SimliBudget(budget_usd=5, state_file=state)
        decision = budget.start()
        assert not decision.allowed
        assert decision.reason == "state_unreadable"
        snap = budget_snapshot(5, 0.01, 1800, state)
        assert snap["remaining_usd"] == 0


def test_budget_snapshot_read_only():
    with tempfile.TemporaryDirectory() as tmp:
        state = Path(tmp) / "budget.json"
        state.write_text(
            json.dumps({"spent_usd": 0.5, "sessions_started": 3,
                        "total_billable_seconds": 3000, "active_started_at": None}),
            encoding="utf-8",
        )
        snap = budget_snapshot(5, 0.01, 1800, state)
        assert snap["spent_usd"] == 0.5
        assert snap["remaining_usd"] == 4.5
        assert snap["total_billable_minutes"] == 50
        assert snap["active_session"] is False


class _FakeConfig:
    def __init__(self, **kwargs):
        self.kwargs = kwargs


class _FakeAvatarSession:
    started = []

    def __init__(self, simli_config, avatar_participant_identity, avatar_participant_name):
        self.config = simli_config

    async def start(self, session, room=None):
        _FakeAvatarSession.started.append(self.config.kwargs["face_id"])

    async def aclose(self):
        pass


class _FakeSimliPlugin:
    SimliConfig = _FakeConfig
    AvatarSession = _FakeAvatarSession


def _settings(monkeypatch, budget_usd):
    monkeypatch.setenv("SIMLI_ENABLED", "1")
    monkeypatch.setenv("SIMLI_API_KEY", "test-key")
    monkeypatch.setenv("SIMLI_FACE_PRESEDINTE", "face-presedinte")
    monkeypatch.setenv("SIMLI_FACE_PROCUROR", "face-procuror")
    monkeypatch.setenv("COMISIA_SIMLI_BUDGET_USD", str(budget_usd))
    monkeypatch.setenv("COMISIA_SIMLI_BUDGET_STATE_FILE", "")
    return Settings.from_env()


def test_avatar_manager_refuses_start_over_budget(monkeypatch):
    _FakeAvatarSession.started = []
    settings = _settings(monkeypatch, budget_usd=0.005)
    manager = AvatarManager(settings, _FakeSimliPlugin())

    async def run():
        await manager.ensure("presedinte", session=None, room=None)
        await manager.close()

    asyncio.run(run())
    assert _FakeAvatarSession.started == []
    assert manager.active_character is None


def test_avatar_manager_charges_minimum_per_face_switch(monkeypatch):
    _FakeAvatarSession.started = []
    settings = _settings(monkeypatch, budget_usd=5)
    manager = AvatarManager(settings, _FakeSimliPlugin())

    async def run():
        await manager.ensure("presedinte", session=None, room=None)
        assert manager.active_character == "presedinte"
        await manager.ensure("procuror", session=None, room=None)
        assert manager.active_character == "procuror"
        await manager.close()

    asyncio.run(run())
    assert _FakeAvatarSession.started == ["face-presedinte", "face-procuror"]
    # Două sesiuni, fiecare taxată minim 1 minut la 0,01 USD/min.
    assert abs(manager.budget.spent_usd - 0.02) < 1e-9
    assert manager.budget.sessions_started == 2
    assert not manager.budget.active
