from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Callable

from .characters import BY_ID
from .config import Settings

# fetch_json(method, url, headers, body|None) -> (status, parsed_json)
FetchJson = Callable[[str, str, dict[str, str], dict | None], tuple[int, dict]]

ELEVENLABS_SIGNED_URL = (
    "https://api.elevenlabs.io/v1/convai/conversation/get-signed-url?agent_id={agent_id}"
)
ANAM_SESSION_TOKEN_URL = "https://api.anam.ai/v1/auth/session-token"
# Free plan Anam: sesiune de maximum 3 minute. O sesiune per tur de vorbire.
ANAM_MAX_SESSION_SECONDS = 180


class AnamError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def default_fetch_json(method: str, url: str, headers: dict[str, str], body: dict | None) -> tuple[int, dict]:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.status, json.loads(response.read().decode() or "{}")
    except urllib.error.HTTPError as error:
        try:
            payload = json.loads(error.read().decode() or "{}")
        except (ValueError, UnicodeDecodeError):
            payload = {}
        return error.code, payload if isinstance(payload, dict) else {}


def dynamic_variables(
    member_id: str,
    context_summary: str = "",
    first_line: str = "",
    director_instruction: str = "",
) -> dict[str, str]:
    """Variabilele unui tur de vorbire, comune căilor Anam și Simli.

    Agenții au {{context_summary}} în prompt; în interviul condus de director
    primesc și {{first_line}} (prima lor replică în sesiunea nouă) și
    {{director_instruction}}. Fără nimic de transmis -> {} (agentul folosește
    valorile implicite din dashboard).
    """
    if not (context_summary or first_line or director_instruction):
        return {}
    variables = {
        "context_summary": context_summary[:4000],
        "member_name": BY_ID[member_id].name,
    }
    if first_line:
        variables["first_line"] = first_line[:1500]
    if director_instruction:
        variables["director_instruction"] = director_instruction[:3500]
    return variables


def build_session_token_body(
    settings: Settings,
    member_id: str,
    signed_url: str,
    context_summary: str = "",
    first_line: str = "",
    director_instruction: str = "",
) -> dict:
    """Corpul cererii Anam, după rețeta oficială ElevenLabs server-side.

    context_summary călătorește ca dynamic variable: fiecare sesiune Anam nouă
    pornește o conversație ElevenLabs nouă, deci contextul interviului trebuie
    purtat explicit între tururi (agenții trebuie să aibă {{context_summary}}
    în prompt ca să-l folosească).
    """
    eleven_settings: dict[str, object] = {
        "signedUrl": signed_url,
        "agentId": settings.eleven_agents[member_id],
    }
    variables = dynamic_variables(member_id, context_summary, first_line, director_instruction)
    if variables:
        eleven_settings["dynamicVariables"] = variables
    return {
        # Fiecare token poate porni o singură sesiune.
        "maxSessions": 1,
        "expiresInSeconds": 300,
        "personaConfig": {
            "avatarId": settings.anam_avatars[member_id],
            "avatarModel": "cara-4",
            "maxSessionLengthSeconds": ANAM_MAX_SESSION_SECONDS,
            # Video-ul stă peste fotografia sălii, deci omul trebuie să rămână pe loc:
            # expresivitate 0 și indicația de a nu se ridica și a nu se apleca.
            "directorNotes": {
                "customStylePrompt": (
                    "Stays seated in exactly the same position and at the same "
                    "distance from the camera as in the first frame. Shoulders, "
                    "torso, arms and hands do not move. Does not lean in, rise "
                    "or sit up. Head almost still, calm and serious. Only lips "
                    "and eyes move."
                ),
                "expressivity": 0,
            },
        },
        # Portret: cadrul cuprinde omul până sub marginea mesei.
        "sessionOptions": {"videoWidth": 768, "videoHeight": 1152},
        "environment": {"elevenLabsAgentSettings": eleven_settings},
    }


def create_anam_session(
    settings: Settings,
    member_id: str,
    context_summary: str = "",
    fetch_json: FetchJson = default_fetch_json,
    first_line: str = "",
    director_instruction: str = "",
) -> dict:
    """Creează un session token Anam pentru membrul dat.

    Returnează {"fallback": True, ...} dacă membrul nu are încă avatar Anam
    (frontendul rămâne pe loopul de reacție). Ridică AnamError la eșec live.
    Cheile vin doar din env (Settings), niciodată din request.
    """
    if member_id not in BY_ID:
        raise AnamError(404, f"membru necunoscut: {member_id}")
    if not settings.anam_avatars.get(member_id):
        return {"fallback": True, "reason": "no_avatar", "member_id": member_id}
    if settings.mock:
        # În mock, fața falsă „rostește” replica (text), ca fluxul să poată fi
        # parcurs fără minute consumate.
        return {"mock": True, "sessionToken": f"mock-anam-{member_id}", "member_id": member_id,
                "first_line": first_line}
    missing = settings.missing_anam()
    if missing:
        raise AnamError(503, "Configurație Anam incompletă: " + ", ".join(missing))

    agent_id = settings.eleven_agents[member_id]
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
        ANAM_SESSION_TOKEN_URL,
        {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {settings.anam_api_key}",
        },
        build_session_token_body(settings, member_id, signed_url, context_summary,
                                 first_line, director_instruction),
    )
    token = payload.get("sessionToken") if isinstance(payload, dict) else None
    if status not in (200, 201) or not token:
        raise AnamError(502, f"Anam session token a eșuat (HTTP {status})")
    return {"mock": False, "sessionToken": token, "member_id": member_id}
