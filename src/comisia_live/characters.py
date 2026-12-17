from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Character:
    id: str
    name: str
    role: str
    seat: int  # 0..4, stânga -> dreapta din perspectiva candidatului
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


# Componența reală (Legea 303/2022 art. 18 alin. (1)): un psiholog, doi judecători,
# un procuror și un cadru didactic universitar. Președinta e unul dintre judecători.
CHARACTERS: tuple[Character, ...] = (
    Character(
        id="psiholog",
        name="Ana Enache",
        role="Psiholog",
        seat=0,
        pan=-0.8,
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
        id="judecator-civil",
        name="Mara Ionescu",
        role="Judecător",
        seat=1,
        pan=-0.4,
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
        id="presedinte",
        name="Elena Vasilescu",
        role="Judecător, președinta comisiei",
        seat=2,
        pan=0.0,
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
        pan=0.4,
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
        id="profesor",
        name="Victor Stan",
        role="Profesor universitar",
        seat=4,
        pan=0.8,
        personality="Cadru didactic universitar; vorbește rar, dar intervine academic, conceptual, de obicei cu întrebarea decisivă.",
        speaking_style="Scurt și academic; cere precizie conceptuală și lasă tăcerea să lucreze.",
        obsessions=("adevăr", "autoritate", "libertate", "sensul justiției"),
        voice_env="ELEVEN_VOICE_PROFESOR",
        face_env="SIMLI_FACE_PROFESOR",
        anam_env="COMISIA_ANAM_AVATAR_PROFESOR",
        agent_env="COMISIA_ELEVEN_AGENT_PROFESOR",
        anam_avatar_default="",
        agent_default="",
        portrait="assets/membru-tacut.jpg",
        loop="assets/loops/membru-tacut.mp4",
    ),

)

BY_ID = {character.id: character for character in CHARACTERS}


def get_character(character_id: str) -> Character:
    return BY_ID[character_id]
