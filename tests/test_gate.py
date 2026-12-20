import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from comisia_live.config import Settings
from comisia_live.gate import SessionGate
from comisia_live.token_server import Handler


class FakeClock:
    def __init__(self, start=1000.0):
        self.now = start

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


def test_first_admitted_second_queued_never_over_limit():
    gate = SessionGate(max_concurrent=1, clock=FakeClock())
    first = gate.acquire("a")
    second = gate.acquire("b")
    third = gate.acquire("c")
    assert first.state == "active"
    assert second.state == "queued" and second.position == 1
    assert third.state == "queued" and third.position == 2
    assert gate.snapshot()["active_sessions"] == 1
    assert not gate.is_admitted(second.ticket_id)


def test_fifo_promotion_on_release():
    gate = SessionGate(max_concurrent=1, clock=FakeClock())
    first = gate.acquire("a")
    second = gate.acquire("b")
    third = gate.acquire("c")
    assert gate.release(first.ticket_id)
    assert gate.status(second.ticket_id).state == "active"
    queued = gate.status(third.ticket_id)
    assert queued.state == "queued" and queued.position == 1
    # Sesiunea activă nu e întreruptă de noi cereri.
    fourth = gate.acquire("d")
    assert fourth.state == "queued"
    assert gate.status(second.ticket_id).state == "active"


def test_heartbeat_expiry_frees_abandoned_session():
    clock = FakeClock()
    gate = SessionGate(max_concurrent=1, heartbeat_timeout_seconds=45, clock=clock)
    first = gate.acquire("a")
    second = gate.acquire("b")
    clock.advance(30)
    gate.heartbeat(second.ticket_id)  # cel din coadă e viu
    clock.advance(20)  # primul: 50s fără heartbeat -> abandonat
    assert gate.status(second.ticket_id).state == "active"
    assert gate.status(first.ticket_id).state == "unknown"
    assert not gate.is_admitted(first.ticket_id)


def test_queued_entry_expires_without_heartbeat():
    clock = FakeClock()
    gate = SessionGate(max_concurrent=1, heartbeat_timeout_seconds=45, clock=clock)
    first = gate.acquire("a")
    second = gate.acquire("b")
    clock.advance(30)
    gate.heartbeat(first.ticket_id)
    clock.advance(20)  # un tab din fundal trimite rar: nu își pierde locul
    assert gate.status(second.ticket_id).state == "queued"
    gate.heartbeat(first.ticket_id)
    for _ in range(5):
        clock.advance(30)
        gate.heartbeat(first.ticket_id)
    # al doilea a abandonat coada
    assert gate.status(second.ticket_id).state == "unknown"
    assert gate.status(first.ticket_id).state == "active"
    assert gate.snapshot()["queued_sessions"] == 0


def test_acquire_idempotent_per_client():
    gate = SessionGate(max_concurrent=1, clock=FakeClock())
    gate.acquire("a")
    one = gate.acquire("b")
    again = gate.acquire("b")
    assert one.ticket_id == again.ticket_id
    assert gate.snapshot()["queued_sessions"] == 1


def test_idle_admitted_room_expires_despite_heartbeats():
    clock = FakeClock()
    gate = SessionGate(clock=clock, idle_timeout_seconds=120, max_active_seconds=3600)
    first = gate.acquire("a")
    second = gate.acquire("b")
    for _ in range(4):
        clock.advance(30)
        gate.heartbeat(first.ticket_id)
        gate.heartbeat(second.ticket_id)
    assert gate.status(first.ticket_id).state == "unknown"
    assert gate.status(second.ticket_id).state == "active"
    assert gate.owns(second.ticket_id, "b") and not gate.owns(second.ticket_id, "a")


def test_reconnecting_interview_has_priority_and_keeps_started_state():
    clock = FakeClock()
    gate = SessionGate(clock=clock, heartbeat_timeout_seconds=1000, idle_timeout_seconds=120, max_active_seconds=3600)
    first = gate.acquire("a")
    assert gate.mark_started(first.ticket_id)
    ordinary = gate.acquire("b")
    reconnect = gate.acquire("c", priority=True)
    assert reconnect.position == 1 and gate.status(ordinary.ticket_id).position == 2
    gate.release(first.ticket_id)
    clock.advance(121)
    assert gate.heartbeat(reconnect.ticket_id).state == "active"


def test_trial_queue_is_bounded_per_network():
    gate = SessionGate(clock=FakeClock())
    first = gate.acquire("a", group_id="ip", group_limit=2)
    second = gate.acquire("b", group_id="ip", group_limit=2)
    assert gate.acquire("c", group_id="ip", group_limit=2) is None
    assert gate.acquire("b", group_id="ip", group_limit=2).ticket_id == second.ticket_id
    assert gate.acquire("paid").state == "queued"
    gate.release(first.ticket_id)
    assert gate.acquire("c", group_id="ip", group_limit=2) is not None


def test_max_concurrent_two_and_eta():
    clock = FakeClock()
    gate = SessionGate(
        max_concurrent=2,
        heartbeat_timeout_seconds=10000,
        expected_session_seconds=900,
        clock=clock,
    )
    first = gate.acquire("a")
    second = gate.acquire("b")
    third = gate.acquire("c")
    fourth = gate.acquire("d")
    fifth = gate.acquire("e")
    assert third.position == 1 and fourth.position == 2 and fifth.position == 3
    # Primele două din coadă intră când se eliberează sloturile curente
    # (~900s), al treilea abia după încă o sesiune (~1800s).
    assert third.estimated_wait_seconds == 900
    assert fourth.estimated_wait_seconds == 900
    assert fifth.estimated_wait_seconds == 1800
    clock.advance(300)
    for entry in (first, second, third, fourth, fifth):
        gate.heartbeat(entry.ticket_id)
    assert gate.status(third.ticket_id).estimated_wait_seconds == 600


def test_release_queued_and_unknown():
    gate = SessionGate(max_concurrent=1, clock=FakeClock())
    gate.acquire("a")
    second = gate.acquire("b")
    assert gate.release(second.ticket_id)
    assert not gate.release(second.ticket_id)
    assert not gate.release("nu-exista")
    assert gate.snapshot()["queued_sessions"] == 0


def test_config_defaults_and_clamp(monkeypatch):
    for key in (
        "COMISIA_MAX_CONCURRENT_SESSIONS",
        "COMISIA_SESSION_HEARTBEAT_TIMEOUT_SECONDS",
        "COMISIA_EXPECTED_SESSION_SECONDS",
    ):
        monkeypatch.delenv(key, raising=False)
    settings = Settings.from_env()
    assert settings.max_concurrent_sessions == 1
    assert settings.session_heartbeat_timeout_seconds == 120
    assert settings.expected_session_seconds == 900
    monkeypatch.setenv("COMISIA_MAX_CONCURRENT_SESSIONS", "0")
    assert Settings.from_env().max_concurrent_sessions == 1
    monkeypatch.setenv("COMISIA_MAX_CONCURRENT_SESSIONS", "10")
    assert Settings.from_env().max_concurrent_sessions == 10


def _http(method, url, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(
        url, data=data, method=method, headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read())


def test_http_endpoints_and_token_blocked_while_queued(monkeypatch):
    monkeypatch.setenv("COMISIA_MOCK", "0")
    for key, value in {
        "LIVEKIT_URL": "wss://example.livekit.cloud",
        "LIVEKIT_API_KEY": "key",
        "LIVEKIT_API_SECRET": "secret",
        "DEEPGRAM_API_KEY": "x",
        "ELEVEN_API_KEY": "x",
        "LLM_API_KEY": "x",
        "LLM_MODEL": "flash",
    }.items():
        monkeypatch.setenv(key, value)
    for voice in (
        "ELEVEN_VOICE_PSIHOLOG",
        "ELEVEN_VOICE_PRESEDINTE",
        "ELEVEN_VOICE_PROCUROR",
        "ELEVEN_VOICE_JUDECATOR_CIVIL",
        "ELEVEN_VOICE_PROFESOR",
    ):
        monkeypatch.setenv(voice, "v")
    monkeypatch.setenv("SIMLI_ENABLED", "0")

    Handler.settings = Settings.from_env()
    Handler.gate = SessionGate(max_concurrent=1)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        _, first = _http("POST", base + "/api/session/acquire", {"client_id": "a"})
        _, second = _http("POST", base + "/api/session/acquire", {"client_id": "b"})
        assert first["admitted"] and not second["admitted"]
        assert second["position"] == 1 and second["estimated_wait_seconds"] > 0

        # Fără bilet admis, tokenul e refuzat; cu bilet admis, merge.
        code, _ = _http("GET", base + "/api/token")
        assert code == 409
        code, _ = _http("GET", base + f"/api/token?ticket_id={second['ticket_id']}")
        assert code == 409
        code, token = _http("GET", base + f"/api/token?ticket_id={first['ticket_id']}")
        assert code == 200 and token["token"]

        code, status = _http(
            "GET", base + f"/api/session/status?ticket_id={second['ticket_id']}"
        )
        assert code == 200 and status["state"] == "queued"
        code, _ = _http("POST", base + "/api/session/heartbeat", {"ticket_id": "x"})
        assert code == 404

        _http("POST", base + "/api/session/release", {"ticket_id": first["ticket_id"]})
        code, status = _http(
            "POST", base + "/api/session/heartbeat", {"ticket_id": second["ticket_id"]}
        )
        assert code == 200 and status["admitted"]
        _, config = _http("GET", base + "/api/config")
        assert config["session_gate"]["active_sessions"] == 1
    finally:
        server.shutdown()
