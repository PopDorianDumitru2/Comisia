from __future__ import annotations

from .anam import AnamError, FetchJson, default_fetch_json
from .config import Settings
from .director import Director
from .scoring import score_director

ELEVENLABS_CONVERSATION_URL = "https://api.elevenlabs.io/v1/convai/conversations/{conversation_id}"


def normalize_transcript(raw: object) -> list[dict[str, str]]:
    """Acceptă formatul ElevenLabs [{role, message}] și formatul frontend
    [{role, content}]. Returnează [{role: user|agent, message}]."""
    entries: list[dict[str, str]] = []
    if not isinstance(raw, list):
        return entries
    for item in raw:
        if not isinstance(item, dict):
            continue
        role = str(item.get("role") or "")
        message = str(item.get("message") or item.get("content") or "").strip()
        if not message:
            continue
        entries.append({"role": "user" if role in ("user", "candidate") else "agent", "message": message})
    return entries


def grade_transcript(raw_transcript: object, text_notes: str = "") -> dict:
    """Rulează răspunsurile candidatului prin Director + scoring 20/40/40.

    Etapele se atribuie prin replay (4 prezentare / 3 text / 3 etică), ca în
    fluxul LiveKit. Când agenții ElevenLabs conduc conversația, atribuirea e o
    aproximare onestă, nu structura exactă a interviului real.
    """
    transcript = normalize_transcript(raw_transcript)
    director = Director(seed=7)
    # Replay ca în proba reală: pregătire înainte de intrare, copiile
    # analizei scrise predate comisiei la intrare.
    director.enter_room(notes=(text_notes or "")[:4000])
    candidate_turns = 0
    for entry in transcript:
        if entry["role"] == "user":
            director.observe_candidate(entry["message"])
            candidate_turns += 1
    report = score_director(director).as_dict()
    report["candidate_turns"] = candidate_turns
    report["transcript_entries"] = len(transcript)
    return report


def fetch_conversation_transcript(
    settings: Settings,
    conversation_ids: list[str],
    fetch_json: FetchJson = default_fetch_json,
) -> list[dict[str, str]]:
    """Ia transcripturile ElevenLabs server-side (cheia din env).

    O sesiune Anam per tur = mai multe conversații ElevenLabs; le concatenăm
    în ordinea primită.
    """
    if not settings.elevenlabs_api_key:
        raise AnamError(503, "Configurație incompletă: ELEVENLABS_API_KEY")
    merged: list[dict[str, str]] = []
    for conversation_id in conversation_ids[:40]:
        status, payload = fetch_json(
            "GET",
            ELEVENLABS_CONVERSATION_URL.format(conversation_id=conversation_id),
            {"xi-api-key": settings.elevenlabs_api_key},
            None,
        )
        if status != 200:
            raise AnamError(502, f"ElevenLabs conversation a eșuat (HTTP {status})")
        merged.extend(normalize_transcript(payload.get("transcript")))
    return merged


def grade_conversations(
    settings: Settings,
    conversation_ids: list[str],
    fetch_json: FetchJson = default_fetch_json,
) -> dict:
    return grade_transcript(fetch_conversation_transcript(settings, conversation_ids, fetch_json))
