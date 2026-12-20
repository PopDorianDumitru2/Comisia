from __future__ import annotations

from .anam import AnamError, FetchJson, default_fetch_json
from .characters import BY_ID
from .config import Settings
from .director import Director, Stage, Turn
from .scoring import STAGE_LABELS, score_director

ELEVENLABS_CONVERSATION_URL = "https://api.elevenlabs.io/v1/convai/conversations/{conversation_id}"


def normalize_transcript(raw: object) -> list[dict[str, str]]:
    """Acceptă formatul ElevenLabs [{role, message}] și formatul frontend
    [{role, content, member_id?, speaker?}]. Păstrează identitatea membrului
    când frontendul o trimite (sesiunea Anam știe ce față vorbea)."""
    entries: list[dict[str, str]] = []
    if not isinstance(raw, list):
        return entries
    for item in raw:
        if not isinstance(item, dict):
            continue
        role = str(item.get("role") or "")
        message = str(item.get("message") or item.get("content") or item.get("text") or "").strip()
        if not message:
            continue
        member_id = str(item.get("member_id") or item.get("member") or item.get("speaker_id") or "")
        if member_id not in BY_ID:
            member_id = ""
        speaker = str(item.get("speaker") or item.get("speaker_name") or "")
        entries.append({
            "role": "user" if role in ("user", "candidate") else "agent",
            "message": message,
            "member_id": member_id,
            "speaker": speaker,
            "stage": str(item.get("stage") or ""),
        })
    return entries


def candidate_rows(rows: list[dict]) -> list[dict]:
    """Răspunsurile candidatului din transcriptul adnotat al raportului."""
    return [row for row in rows if row.get("candidate_turn")]


SPOKEN_STAGES = {Stage.PRESENTATION.value, Stage.TEXT.value, Stage.ETHICS.value}


def _merge_fragments(transcript: list[dict[str, str]]) -> list[dict[str, str]]:
    """Vocea vine pe bucăți, la fiecare pauză: un răspuns = toate bucățile lui.

    „Mulțumesc.” și îndemnurile dintre bucăți nu sunt replici de interviu."""
    merged: list[dict[str, str]] = []
    for entry in transcript:
        filler = entry["role"] == "agent" and "?" not in entry["message"] and len(entry["message"].split()) <= 6
        if filler:
            continue
        last = merged[-1] if merged else None
        if last and entry["role"] == "user" == last["role"] and last.get("stage") == entry.get("stage"):
            end = "" if last["message"][-1] in ".?!…," else "."
            last["message"] += f"{end} {entry['message']}"
        else:
            merged.append(dict(entry))
    return merged


def _grade_staged(transcript: list[dict[str, str]], text_notes: str) -> dict:
    """Interviul condus de director: fiecare replică își știe etapa reală."""
    director = Director(seed=7)
    director.text_notes = (text_notes or "")[:8000]
    annotated: list[dict[str, object]] = []
    candidate_index: dict[int, int] = {}
    stage = Stage.PRESENTATION
    for entry in _merge_fragments(transcript):
        if entry.get("stage") in SPOKEN_STAGES:
            stage = Stage(entry["stage"])
        elif entry["role"] == "agent":
            stage = Stage.DELIBERATION if entry.get("stage") else stage
        row = {"index": len(annotated), "stage": stage.value, "stage_label": STAGE_LABELS[stage], "text": entry["message"]}
        if entry["role"] == "user":
            turn = len(candidate_index) + 1
            candidate_index[turn] = len(annotated)
            director.turns.append(Turn("candidate", entry["message"], stage))
            director._extract_signals(entry["message"])
            director._detect_contradictions(entry["message"])
            row |= {"speaker": "candidate", "speaker_name": "Candidat", "speaker_role": "Candidat", "candidate_turn": turn}
        else:
            character = BY_ID.get(entry["member_id"])
            row |= {"speaker": entry["member_id"] or "comisie",
                    "speaker_name": character.name if character else (entry["speaker"] or "Comisia"),
                    "speaker_role": character.role if character else "Comisie", "candidate_turn": None}
        annotated.append(row)
    report = score_director(director).as_dict()
    report["transcript"] = annotated
    for criterion in report["rationale"]:
        for evidence in criterion["evidence"]:
            if evidence.get("candidate_turn") in candidate_index:
                evidence["turn_index"] = candidate_index[evidence["candidate_turn"]]
    report["candidate_turns"] = len(candidate_index)
    report["transcript_entries"] = len(transcript)
    return report


def grade_transcript(raw_transcript: object, text_notes: str = "") -> dict:
    """Rulează răspunsurile candidatului prin Director + scoring 20/40/40.

    Etapele se atribuie prin replay (4 prezentare / 3 text / 3 etică), ca în
    fluxul LiveKit. Când agenții ElevenLabs conduc conversația, atribuirea e o
    aproximare onestă, nu structura exactă a interviului real. Transcriptul
    din raport e cel REAL (mesajele primite, concatenate din conversațiile
    ElevenLabs la nevoie), cu marcaje de etapă; citatele din justificare se
    leagă de indicii lui.
    """
    transcript = normalize_transcript(raw_transcript)
    if any(entry.get("stage") in SPOKEN_STAGES for entry in transcript):
        return _grade_staged(transcript, text_notes)
    director = Director(seed=7)
    # Replay ca în proba reală: pregătire înainte de intrare, copiile
    # analizei scrise predate comisiei la intrare.
    director.enter_room(notes=(text_notes or "")[:8000])
    annotated: list[dict[str, object]] = []
    candidate_turns = 0
    candidate_index: dict[int, int] = {}  # candidate_turn -> index în transcript
    for entry in transcript:
        stage = director.stage
        if entry["role"] == "user":
            candidate_turns += 1
            candidate_index[candidate_turns] = len(annotated)
            annotated.append({
                "index": len(annotated), "speaker": "candidate",
                "speaker_name": "Candidat", "speaker_role": "Candidat",
                "stage": stage.value, "stage_label": STAGE_LABELS.get(stage, stage.value),
                "text": entry["message"], "candidate_turn": candidate_turns,
            })
            director.observe_candidate(entry["message"])
        else:
            character = BY_ID.get(entry["member_id"])
            annotated.append({
                "index": len(annotated),
                "speaker": entry["member_id"] or "comisie",
                "speaker_name": character.name if character else (entry["speaker"] or "Comisia"),
                "speaker_role": character.role if character else "Comisie",
                "stage": stage.value, "stage_label": STAGE_LABELS.get(stage, stage.value),
                "text": entry["message"], "candidate_turn": None,
            })
    report = score_director(director).as_dict()
    report["transcript"] = annotated
    # Citările din justificare arătau spre turele directorului (cu întrebări
    # de rezervă); le remapăm pe transcriptul real afișat candidatului.
    for criterion in report["rationale"]:
        for evidence in criterion["evidence"]:
            turn = evidence.get("candidate_turn")
            if turn in candidate_index:
                evidence["turn_index"] = candidate_index[turn]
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


def only_members(report: dict, members: tuple[str, ...]) -> dict:
    """Raportul probei în doi: numai notele celor care au pus întrebări."""
    kept = [m for m in report["members"] if m["id"] in members]
    if not members or not kept or len(kept) == len(report["members"]):
        return report
    grade = int(sum(m["grade"] for m in kept) / len(kept) * 100 + 1e-6) / 100
    passed = report["complete"] and grade >= report["pass_threshold"]
    label = report["passed_label"]
    if report["complete"]:
        label = "Peste pragul de admitere (7)" if passed else "Sub pragul de admitere (7)"
    return report | {
        "members": kept, "member_grades": {m["id"]: m["grade"] for m in kept}, "grade": grade, "passed": passed,
        "passed_label": label, "trial": True,
        "grade_method": report["grade_method"].replace("celor 5 membri", f"celor {len(kept)} membri"),
    }
