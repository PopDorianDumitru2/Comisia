import os

from comisia_live.config import Settings


def test_missing_live_lists_required_names_without_values(monkeypatch):
    for key in list(os.environ):
        if key.startswith(("LIVEKIT_", "DEEPGRAM_", "ELEVEN_", "LLM_", "SIMLI_")):
            monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("COMISIA_MOCK", "1")
    settings = Settings.from_env()
    missing = settings.missing_live()
    assert "LIVEKIT_URL" in missing
    assert "DEEPGRAM_API_KEY" in missing
    assert "ELEVEN_VOICE_PRESEDINTE" in missing


def test_simli_budget_defaults_and_clamp(monkeypatch):
    for key in (
        "COMISIA_SIMLI_BUDGET_USD",
        "COMISIA_SIMLI_RATE_USD_PER_MIN",
        "COMISIA_SIMLI_MAX_SESSION_SECONDS",
        "COMISIA_SIMLI_BUDGET_STATE_FILE",
    ):
        monkeypatch.delenv(key, raising=False)
    settings = Settings.from_env()
    assert settings.simli_budget_usd == 5.0
    assert settings.simli_rate_usd_per_min == 0.01
    assert settings.simli_max_session_seconds == 1800
    assert settings.simli_budget_state_file == ".comisia-simli-budget.json"

    monkeypatch.setenv("COMISIA_SIMLI_BUDGET_USD", "-3")
    monkeypatch.setenv("COMISIA_SIMLI_RATE_USD_PER_MIN", "nu-i-numar")
    monkeypatch.setenv("COMISIA_SIMLI_MAX_SESSION_SECONDS", "10")
    settings = Settings.from_env()
    assert settings.simli_budget_usd == 0.0
    assert settings.simli_rate_usd_per_min == 0.01
    assert settings.simli_max_session_seconds == 60


def test_av_sync_default_and_clamp(monkeypatch):
    monkeypatch.delenv("COMISIA_AV_SYNC_MS", raising=False)
    assert Settings.from_env().av_sync_ms == 150
    monkeypatch.setenv("COMISIA_AV_SYNC_MS", "9999")
    assert Settings.from_env().av_sync_ms == 1000
    monkeypatch.setenv("COMISIA_AV_SYNC_MS", "nu-i-numar")
    assert Settings.from_env().av_sync_ms == 150


def test_deploy_host_port_and_access_code(monkeypatch):
    monkeypatch.delenv("PORT", raising=False)
    monkeypatch.delenv("COMISIA_HOST", raising=False)
    monkeypatch.delenv("COMISIA_ACCESS_CODE", raising=False)
    monkeypatch.setenv("COMISIA_TOKEN_PORT", "9000")
    settings = Settings.from_env()
    assert (settings.host, settings.token_port, settings.access_code) == ("127.0.0.1", 9000, "")

    # PORT (platforma de deploy) câștigă în fața COMISIA_TOKEN_PORT.
    monkeypatch.setenv("PORT", "10000")
    monkeypatch.setenv("COMISIA_HOST", "0.0.0.0")
    monkeypatch.setenv("COMISIA_ACCESS_CODE", " cod-secret ")
    settings = Settings.from_env()
    assert (settings.host, settings.token_port, settings.access_code) == ("0.0.0.0", 10000, "cod-secret")
