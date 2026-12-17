from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Character:
    id: str
    name: str
    role: str
    seat: int  # 0..5, stânga -> dreapta din perspectiva candidatului
    pan: float  # -1 stânga, +1 dreapta; folosit de frontend pentru spatializare
    personality: str
    speaking_style: str
    obsessions: tuple[str, ...]
    voice_env: str
    face_env: str
    anam_env: str
    agent_env: str
    # Avatar Anam din panoul nou, dacă există deja; restul vin după resetarea
    # cotei gratuite (2026-12-18T00:00Z) și se pun prin env, fără cod nou.
    anam_avatar_default: str
    # Agent ElevenLabs existent, cu vocea distinctă a membrului.
    agent_default: str
    portrait: str
    loop: str


CHARACTERS: tuple[Character, ...] = (
    Character(
        id="psiholog",
        name="Ana Enache",
        role="Psiholog",
        seat=0,
        pan=-0.82,
        personality="Caldă la suprafață, dar foarte atentă la motivația reală, reziliență și autocunoaștere.",
        speaking_style="Întrebări scurte, pauze deliberate, cere exemple personale concrete.",
        obsessions=("motivație intrinsecă", "reziliență", "limite personale", "realismul alegerii"),
        voice_env="ELEVEN_VOICE_PSIHOLOG",
        face_env="SIMLI_FACE_PSIHOLOG",
        anam_env="COMISIA_ANAM_AVATAR_PSIHOLOG",
        agent_env="COMISIA_ELEVEN_AGENT_PSIHOLOG",
        anam_avatar_default="",
        agent_default="",
        portrait="assets/psiholog.jpg",
        loop="assets/loops/psiholog.mp4",
    ),
    Character(
        id="judecator-penal",
        name="Mihai Dumitrescu",
        role="Judecător penal",
        seat=1,
        pan=-0.5,
        personality="Sceptic, grav, intolerant cu clișeele și cu răspunsurile absolute.",
        speaking_style="Lent, precis, cu dileme morale și întrebări de tipul „și dacă totuși…?”.",
        obsessions=("integritate", "responsabilitate", "eroare judiciară", "presiune publică"),
        voice_env="ELEVEN_VOICE_JUDECATOR_PENAL",
        face_env="SIMLI_FACE_JUDECATOR_PENAL",
        anam_env="COMISIA_ANAM_AVATAR_JUDECATOR_PENAL",
        agent_env="COMISIA_ELEVEN_AGENT_JUDECATOR_PENAL",
        anam_avatar_default="",
        agent_default="",
        portrait="assets/judecator-penal.jpg",
        loop="assets/loops/judecator-penal.mp4",
    ),
    Character(
        id="presedinte",
        name="Elena Vasilescu",
        role="Președinta comisiei",
        seat=2,
        pan=-0.16,
        personality="Autoritară, echilibrată, conduce procedura și taie divagațiile fără să ridice vocea.",
        speaking_style="Formal, clar, o singură întrebare odată; revine sec la subiect.",
        obsessions=("structură", "coerență", "demnitatea funcției", "gestionarea timpului"),
        voice_env="ELEVEN_VOICE_PRESEDINTE",
        face_env="SIMLI_FACE_PRESEDINTE",
        anam_env="COMISIA_ANAM_AVATAR_PRESEDINTE",
        agent_env="COMISIA_ELEVEN_AGENT_PRESEDINTE",
        anam_avatar_default="",
        agent_default="",
        portrait="assets/presedinte.jpg",
        loop="assets/loops/presedinte.mp4",
    ),
    Character(
        id="procuror",
        name="Andrei Petrescu",
        role="Procuror",
        seat=3,
        pan=0.18,
        personality="Direct, rapid, competitiv; urmărește contradicțiile și răspunsurile evazive.",
        speaking_style="Întrebări tăioase, follow-up imediat, cere fapte și consecințe.",
        obsessions=("contradicții", "ierarhie și legalitate", "interes general", "curaj profesional"),
        voice_env="ELEVEN_VOICE_PROCUROR",
        face_env="SIMLI_FACE_PROCUROR",
        anam_env="COMISIA_ANAM_AVATAR_PROCUROR",
        agent_env="COMISIA_ELEVEN_AGENT_PROCUROR",
        anam_avatar_default="",
        agent_default="",
        portrait="assets/procuror.jpg",
        loop="assets/loops/procuror.mp4",
    ),
    Character(
        id="judecator-civil",
        name="Mara Ionescu",
        role="Judecător civil",
        seat=4,
        pan=0.52,
        personality="Analitică, ordonată, atentă la argumentare, limbaj și înțelegerea realității sociale.",
        speaking_style="Cere teză, argument, contraargument și concluzie; corectează imprecizia conceptuală.",
        obsessions=("argumentare", "imparțialitate", "egalitate", "claritate în română"),
        voice_env="ELEVEN_VOICE_JUDECATOR_CIVIL",
        face_env="SIMLI_FACE_JUDECATOR_CIVIL",
        anam_env="COMISIA_ANAM_AVATAR_JUDECATOR_CIVIL",
        agent_env="COMISIA_ELEVEN_AGENT_JUDECATOR_CIVIL",
        anam_avatar_default="",
        agent_default="",
        portrait="assets/judecator-civil.jpg",
        loop="assets/loops/judecator-civil.mp4",
    ),
    Character(
        id="membru-tacut",
        name="Victor Stan",
        role="Profesor universitar",
        seat=5,
        pan=0.84,
        personality="Tăcut aproape tot interviul; intervine rar, de obicei cu întrebarea conceptuală decisivă.",
        speaking_style="Foarte scurt, aproape aforistic; lasă tăcerea să lucreze.",
        obsessions=("adevăr", "autoritate", "libertate", "sensul justiției"),
        voice_env="ELEVEN_VOICE_MEMBRU_TACUT",
        face_env="SIMLI_FACE_MEMBRU_TACUT",
        anam_env="COMISIA_ANAM_AVATAR_MEMBRU_TACUT",
        agent_env="COMISIA_ELEVEN_AGENT_MEMBRU_TACUT",
        anam_avatar_default="",
        agent_default="",
        portrait="assets/membru-tacut.jpg",
        loop="assets/loops/membru-tacut.mp4",
    ),
)

BY_ID = {character.id: character for character in CHARACTERS}


def get_character(character_id: str) -> Character:
    return BY_ID[character_id]
