from __future__ import annotations

import os
from dataclasses import dataclass

from .characters import CHARACTERS


def _clamped_int(value: str | None, default: int, low: int, high: int) -> int:
    try:
        parsed = int(value) if value is not None and value.strip() else default
    except ValueError:
        parsed = default
    return max(low, min(high, parsed))


def _clamped_float(value: str | None, default: float, low: float, high: float) -> float:
    try:
        parsed = float(value) if value is not None and value.strip() else default
    except ValueError:
        parsed = default
    return max(low, min(high, parsed))


FACE_PROVIDERS = ("anam", "simli")


def _face_provider(value: str | None) -> str:
    normalized = (value or "").strip().lower()
    return normalized if normalized in FACE_PROVIDERS else "anam"


def _bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "da", "on"}


@dataclass(frozen=True)
class Settings:
    mock: bool
    seed: int | None
    agent_name: str
    room_prefix: str
    token_port: int
    host: str
    access_code: str
    livekit_url: str
    livekit_api_key: str
    livekit_api_secret: str
    deepgram_api_key: str
    deepgram_model: str
    deepgram_language: str
    eleven_api_key: str
    eleven_model: str
    eleven_language: str
    llm_api_key: str
    llm_base_url: str
    llm_model: str
    llm_temperature: float
    simli_enabled: bool
    simli_api_key: str
    simli_max_idle_time: int
    simli_max_session_length: int
    simli_budget_usd: float
    simli_rate_usd_per_min: float
    simli_max_session_seconds: int
    simli_budget_state_file: str
    av_sync_ms: int
    max_concurrent_sessions: int
    session_heartbeat_timeout_seconds: int
    expected_session_seconds: int
    text_prep_seconds: int
    deliberation_seconds: int
    voices: dict[str, str]
    faces: dict[str, str]
    # Anam (fețe live) + agenții ElevenLabs per membru. Cheile doar din env.
    anam_enabled: bool
    anam_api_key: str
    elevenlabs_api_key: str
    anam_avatars: dict[str, str]
    eleven_agents: dict[str, str]
    # Furnizorul fețelor live pe calea browser + agenți ElevenLabs:
    # "anam" (implicit) sau "simli" (fețe din SIMLI_FACE_<MEMBRU>).
    face_provider: str = "anam"

    @classmethod
    def from_env(cls) -> "Settings":
        seed_raw = os.getenv("COMISIA_SEED", "").strip()
        return cls(
            mock=_bool(os.getenv("COMISIA_MOCK"), True),
            seed=int(seed_raw) if seed_raw else None,
            agent_name=os.getenv("COMISIA_AGENT_NAME", "comisia-agent"),
            room_prefix=os.getenv("COMISIA_ROOM_PREFIX", "comisia"),
            # Platformele de deploy (Render/Railway/Fly) dau portul prin PORT.
            token_port=_clamped_int(
                os.getenv("PORT") or os.getenv("COMISIA_TOKEN_PORT"), 8765, 1, 65535
            ),
            # Local rămâne 127.0.0.1; în container/deploys se setează 0.0.0.0.
            host=os.getenv("COMISIA_HOST", "127.0.0.1").strip() or "127.0.0.1",
            # Cod de acces opțional (parolă Basic Auth). Obligatoriu practic
            # la deploy public: fără el oricine poate consuma minute Anam/
            # ElevenLabs pe contul proprietarului.
            access_code=os.getenv("COMISIA_ACCESS_CODE", "").strip(),
            livekit_url=os.getenv("LIVEKIT_URL", ""),
            livekit_api_key=os.getenv("LIVEKIT_API_KEY", ""),
            livekit_api_secret=os.getenv("LIVEKIT_API_SECRET", ""),
            deepgram_api_key=os.getenv("DEEPGRAM_API_KEY", ""),
            deepgram_model=os.getenv("DEEPGRAM_MODEL", "nova-3"),
            deepgram_language=os.getenv("DEEPGRAM_LANGUAGE", "ro"),
            eleven_api_key=os.getenv("ELEVEN_API_KEY", ""),
            eleven_model=os.getenv("ELEVEN_MODEL", "eleven_flash_v2_5"),
            eleven_language=os.getenv("ELEVEN_LANGUAGE", "ro"),
            llm_api_key=os.getenv("LLM_API_KEY", ""),
            llm_base_url=os.getenv("LLM_BASE_URL", ""),
            llm_model=os.getenv("LLM_MODEL", ""),
            llm_temperature=float(os.getenv("LLM_TEMPERATURE", "0.55")),
            simli_enabled=_bool(os.getenv("SIMLI_ENABLED"), False),
            simli_api_key=os.getenv("SIMLI_API_KEY", ""),
            simli_max_idle_time=int(os.getenv("SIMLI_MAX_IDLE_TIME", "900")),
            simli_max_session_length=int(os.getenv("SIMLI_MAX_SESSION_LENGTH", "3600")),
            # Limită dură de cost Simli: buget total, tarif presupus și
            # durată maximă per sesiune. Contorul persistă în fișierul de
            # stare (gol = doar în memorie, se resetează la restart).
            simli_budget_usd=_clamped_float(os.getenv("COMISIA_SIMLI_BUDGET_USD"), 5.0, 0.0, 100000.0),
            simli_rate_usd_per_min=_clamped_float(
                os.getenv("COMISIA_SIMLI_RATE_USD_PER_MIN"), 0.01, 0.0001, 100.0
            ),
            simli_max_session_seconds=_clamped_int(
                os.getenv("COMISIA_SIMLI_MAX_SESSION_SECONDS"), 1800, 60, 3600
            ),
            simli_budget_state_file=os.getenv(
                "COMISIA_SIMLI_BUDGET_STATE_FILE", ".comisia-simli-budget.json"
            ).strip(),
            # Întârzierea audio la redare, ca vocea să nu pornească înaintea
            # gurii animate (leg-ul Simli e ~150 ms). 0 = dezactivat.
            av_sync_ms=_clamped_int(os.getenv("COMISIA_AV_SYNC_MS"), 150, 0, 1000),
            # Session gate: câte sesiuni live pot rula simultan (limita de
            # concurență Simli: Free 1, Hobby 2, Pro 10, Scale 50). Restul
            # așteaptă în coadă FIFO; heartbeat-ul expiră sesiunile abandonate.
            max_concurrent_sessions=_clamped_int(
                os.getenv("COMISIA_MAX_CONCURRENT_SESSIONS"), 1, 1, 100
            ),
            session_heartbeat_timeout_seconds=_clamped_int(
                os.getenv("COMISIA_SESSION_HEARTBEAT_TIMEOUT_SECONDS"), 45, 10, 600
            ),
            expected_session_seconds=_clamped_int(
                os.getenv("COMISIA_EXPECTED_SESSION_SECONDS"), 900, 60, 3600
            ),
            # Pregătirea textului la prima vedere, în sala de așteptare,
            # înainte de intrarea în sală: oficial 1800s = 30 min
            # (Regulament, Anexa 2). Valori mai mici doar explicit, pentru test.
            text_prep_seconds=_clamped_int(
                os.getenv("COMISIA_TEXT_PREP_SECONDS"), 1800, 30, 3600
            ),
            # Deliberare: comisia se retrage, candidatul așteaptă (realist ~2 min;
            # testul poate scurta, ex. 10s).
            deliberation_seconds=_clamped_int(
                os.getenv("COMISIA_DELIBERATION_SECONDS"), 120, 0, 1800
            ),
            voices={c.id: os.getenv(c.voice_env, "") for c in CHARACTERS},
            faces={c.id: os.getenv(c.face_env, "") for c in CHARACTERS},
            anam_enabled=_bool(os.getenv("COMISIA_ANAM_ENABLED"), True),
            anam_api_key=os.getenv("ANAM_API_KEY", ""),
            # Rețeta Anam folosește ELEVENLABS_API_KEY; ELEVEN_API_KEY e numele
            # vechi din stack-ul LiveKit, acceptat ca fallback.
            elevenlabs_api_key=os.getenv("ELEVENLABS_API_KEY", "") or os.getenv("ELEVEN_API_KEY", ""),
            anam_avatars={c.id: (os.getenv(c.anam_env) or c.anam_avatar_default) for c in CHARACTERS},
            eleven_agents={c.id: (os.getenv(c.agent_env) or c.agent_default) for c in CHARACTERS},
            face_provider=_face_provider(os.getenv("COMISIA_FACE_PROVIDER")),
        )

    def missing_live(self) -> list[str]:
        missing: list[str] = []
        required = {
            "LIVEKIT_URL": self.livekit_url,
            "LIVEKIT_API_KEY": self.livekit_api_key,
            "LIVEKIT_API_SECRET": self.livekit_api_secret,
            "DEEPGRAM_API_KEY": self.deepgram_api_key,
            "ELEVEN_API_KEY": self.eleven_api_key,
            "LLM_API_KEY": self.llm_api_key,
            "LLM_MODEL": self.llm_model,
        }
        missing.extend(name for name, value in required.items() if not value)
        for character in CHARACTERS:
            if not self.voices[character.id]:
                missing.append(character.voice_env)
        if self.simli_enabled:
            if not self.simli_api_key:
                missing.append("SIMLI_API_KEY")
            for character in CHARACTERS:
                if not self.faces[character.id]:
                    missing.append(character.face_env)
        return missing

    def missing_anam(self) -> list[str]:
        """Ce lipsește pentru o sesiune Anam live (nu pentru mock/fallback)."""
        missing = []
        if not self.anam_api_key:
            missing.append("ANAM_API_KEY")
        if not self.elevenlabs_api_key:
            missing.append("ELEVENLABS_API_KEY")
        return missing

    def missing_simli_faces(self) -> list[str]:
        """Ce lipsește pentru o sesiune Simli + agent ElevenLabs din browser."""
        missing = []
        if not self.simli_api_key:
            missing.append("SIMLI_API_KEY")
        if not self.elevenlabs_api_key:
            missing.append("ELEVENLABS_API_KEY")
        return missing

    def face_ids(self) -> dict[str, str]:
        """ID-ul feței per membru, la furnizorul activ."""
        return self.faces if self.face_provider == "simli" else self.anam_avatars

    def missing_faces(self) -> list[str]:
        return self.missing_simli_faces() if self.face_provider == "simli" else self.missing_anam()

    def require_live(self) -> None:
        missing = self.missing_live()
        if missing:
            raise RuntimeError(
                "Configurație live incompletă. Lipsesc variabilele: " + ", ".join(missing)
            )
