"""Legitimații scurte pentru transcrierea vocii candidatului, direct din browser.

Sunetul merge de la browser la serviciul de transcriere; cheia rămâne pe server.
Întâi Deepgram; dacă lipsește sau refuză (cheia are nevoie de rolul Member ca să
dea legitimații), ElevenLabs Scribe.
"""
from __future__ import annotations

from .anam import AnamError, FetchJson, default_fetch_json
from .config import Settings


def _deepgram(settings: Settings, fetch_json: FetchJson) -> tuple[int, str]:
    status, data = fetch_json("POST", "https://api.deepgram.com/v1/auth/grant",
                              {"Authorization": f"Token {settings.deepgram_api_key}", "Content-Type": "application/json"}, {})
    return status, str(data.get("access_token") or "")


def _elevenlabs(settings: Settings, fetch_json: FetchJson) -> tuple[int, str]:
    status, data = fetch_json("POST", "https://api.elevenlabs.io/v1/single-use-token/realtime_scribe",
                              {"xi-api-key": settings.elevenlabs_api_key, "Content-Type": "application/json"}, {})
    return status, str(data.get("token") or "")


def listening_token(settings: Settings, fetch_json: FetchJson = default_fetch_json) -> dict[str, str]:
    if settings.mock:
        return {"provider": "mock"}
    services = [("deepgram", settings.deepgram_api_key, _deepgram), ("elevenlabs", settings.elevenlabs_api_key, _elevenlabs)]
    for name, key, ask in services:
        if not key:
            continue
        try:
            status, token = ask(settings, fetch_json)
        except OSError as error:
            status, token = type(error).__name__, ""
        if token:
            return {"provider": name, "token": token, "model": settings.deepgram_model, "language": settings.deepgram_language}
        print(f"Transcrierea prin {name} nu a pornit: {status}")
    raise AnamError(503, "Transcrierea vocii nu e disponibilă acum.")
