"""Fețe Simli pentru calea browser + agenți ElevenLabs (fără LiveKit).

Spre deosebire de Anam, Simli nu pornește singur agentul ElevenLabs. Serverul
emite două lucruri pentru un tur de vorbire:

- un session token Simli (POST /compose/token, cheia doar din env), pentru
  fața membrului (SIMLI_FACE_<MEMBRU>);
- un signed URL ElevenLabs pentru agentul membrului (COMISIA_ELEVEN_AGENT_<MEMBRU>).

Browserul deschide conversația cu agentul pe WebSocket, trimite microfonul,
iar vocea agentului (PCM16) o trimite la Simli, care mișcă buzele feței.
Cheile nu ajung niciodată în browser; signed URL-ul și tokenul sunt de scurtă
durată și valabile pentru o singură sesiune.
"""

from __future__ import annotations

from .anam import ELEVENLABS_SIGNED_URL, AnamError, FetchJson, default_fetch_json, dynamic_variables
from .characters import BY_ID
from .config import Settings

SIMLI_TOKEN_URL = "https://api.simli.ai/compose/token"
# Aceeași regulă ca la Anam: o sesiune per tur de vorbire, scurtă și plafonată.
SIMLI_MAX_SESSION_SECONDS = 600
SIMLI_MAX_IDLE_SECONDS = 120


def build_simli_token_body(settings: Settings, member_id: str) -> dict:
    max_length = min(SIMLI_MAX_SESSION_SECONDS, settings.simli_max_session_seconds)
    return {
        "faceId": settings.faces[member_id],
        "apiVersion": "v2",
        # Vocea vine în rafale (chunk-uri de la agent): Simli umple tăcerea.
        "handleSilence": True,
        "maxSessionLength": max_length,
        "maxIdleTime": min(SIMLI_MAX_IDLE_SECONDS, max_length),
        "audioInputFormat": "pcm16",
    }




def create_simli_session(
    settings: Settings,
    member_id: str,
    context_summary: str = "",
    fetch_json: FetchJson = default_fetch_json,
    first_line: str = "",
    director_instruction: str = "",
) -> dict:
    """Pregătește un tur de vorbire cu fața Simli a membrului.

    Membru fără față Simli -> {"fallback": True} (loopul de reacție), ca la Anam.
    Ridică AnamError (eroarea comună a rutelor de fețe) la eșec live.
    """
    if member_id not in BY_ID:
        raise AnamError(404, f"membru necunoscut: {member_id}")
    if not settings.faces.get(member_id):
        return {"fallback": True, "reason": "no_avatar", "member_id": member_id, "provider": "simli"}
    if settings.mock:
        return {
            "mock": True,
            "provider": "simli",
            "sessionToken": f"mock-simli-{member_id}",
            "member_id": member_id,
        }
    missing = settings.missing_simli_faces()
    if missing:
        raise AnamError(503, "Configurație Simli incompletă: " + ", ".join(missing))
    agent_id = settings.eleven_agents.get(member_id, "")
    if not agent_id:
        raise AnamError(503, f"Lipsește agentul ElevenLabs: {BY_ID[member_id].agent_env}")

    status, payload = fetch_json(
        "GET",
        ELEVENLABS_SIGNED_URL.format(agent_id=agent_id),
        {"xi-api-key": settings.elevenlabs_api_key},
        None,
    )
    signed_url = payload.get("signed_url") if isinstance(payload, dict) else None
    if status != 200 or not signed_url:
        raise AnamError(502, f"ElevenLabs signed URL a eșuat (HTTP {status})")

    status, payload = fetch_json(
        "POST",
        SIMLI_TOKEN_URL,
        {"Content-Type": "application/json", "x-simli-api-key": settings.simli_api_key},
        build_simli_token_body(settings, member_id),
    )
    token = payload.get("session_token") if isinstance(payload, dict) else None
    if status not in (200, 201) or not token or token == "FAIL TOKEN":
        detail = payload.get("detail") if isinstance(payload, dict) else None
        suffix = f": {detail}" if isinstance(detail, str) and detail else ""
        raise AnamError(502, f"Simli session token a eșuat (HTTP {status}){suffix}")

    return {
        "mock": False,
        "provider": "simli",
        "sessionToken": token,
        "signedUrl": signed_url,
        "dynamicVariables": dynamic_variables(member_id, context_summary, first_line, director_instruction),
        "member_id": member_id,
    }
