from __future__ import annotations

import re
from dataclasses import dataclass, field

from .characters import BY_ID
from .director import Director, Stage, affirmed, normalize


@dataclass(frozen=True)
class ScoreReport:
    motivation: int
    aptitude: int
    ethics: int
    total: int
    grade: float
    passed: bool
    strengths: tuple[str, ...]
    risks: tuple[str, ...]
    exercises: tuple[str, ...]
    concepts_used: tuple[str, ...]
    concepts_missing: tuple[str, ...]
    text_analysis: dict[str, object] = field(default_factory=dict)
    # Notele individuale ale celor 5 membri + metoda de calcul. Oficial
    # (Legea 303/2022 art. 18; Regulament art. 28): fiecare membru notează
    # individual 20/40/40, nota finală e media aritmetică a notelor celor
    # cinci membri, 1–10 cu două zecimale fără rotunjire, admis de la 7.
    # Aici notele membrilor sunt o estimare euristică de antrenament
    # (ponderi diferite pe criterii), nu grila oficială a comisiei.
    member_grades: dict[str, float] = field(default_factory=dict)
    grade_method: str = ""
    # Raport post-interviu (după deliberare): de ce scorul ăsta, cu citate
    # exacte din răspunsurile candidatului + transcriptul complet pe etape.
    # Estimare euristică de antrenament, NU rezultat oficial.
    rationale: tuple[dict[str, object], ...] = ()
    transcript: tuple[dict[str, object], ...] = ()
    members: tuple[dict[str, object], ...] = ()
    complete: bool = True
    covered: dict[str, bool] = field(default_factory=dict)
    pass_threshold: float = 7.0
    disclaimer: str = (
        "Estimare automată după cuvinte-cheie, fără evaluatorul AI: poate fi "
        "departe de valoarea reală a răspunsurilor. Nu este rezultatul oficial al "
        "interviului și nu garantează admiterea."
    )

    def as_dict(self) -> dict[str, object]:
        return {
            "motivation": self.motivation,
            "aptitude": self.aptitude,
            "ethics": self.ethics,
            "total": self.total,
            "grade": self.grade,
            "passed": self.passed,
            "strengths": list(self.strengths),
            "risks": list(self.risks),
            "exercises": list(self.exercises),
            "concepts_used": list(self.concepts_used),
            "concepts_missing": list(self.concepts_missing),
            "text_analysis": self.text_analysis,
            "member_grades": self.member_grades,
            "grade_method": self.grade_method,
            "members": [dict(m) for m in self.members],
            "complete": self.complete,
            "covered": dict(self.covered),
            "pass_threshold": self.pass_threshold,
            "passed_label": ("Interviu încheiat înainte de final" if not self.complete
                             else "Peste pragul de admitere (7)" if self.passed else "Sub pragul de admitere (7)"),
            "rationale": [dict(r) for r in self.rationale],
            "transcript": [dict(t) for t in self.transcript],
            "disclaimer": self.disclaimer,
        }


ETHICS_CONCEPTS = {
    "independență": ("independenta", "presiune", "interventie", "csm"),
    "imparțialitate": ("impartial", "aparenta de partinire", "conflict de interese", "aparenta", "partinitor", "ambele parti"),
    "integritate": ("integritate", "refuz cadoul", "avantaj", "nu accept", "returnez", "cinstit", "corect fata de"),
    "confidențialitate": ("confidential", "nu divulg", "secret profesional", "nu discut", "nu pot vorbi despre"),
    "rezervă": ("rezerva", "nu comentez", "demnitatea functiei", "nu postez", "discret"),
    "abținere/recuzare": ("ma abtin", "abtin", "abtinere", "recuzare", "incompatibil", "alt judecator", "altcuiva"),
    "responsabilitate": ("responsabilitate", "imi asum", "cale legala", "procedura", "in scris", "raspund pentru"),
    "egalitate": ("egalitate", "nediscrimin", "tratament egal", "la fel pentru", "pentru oricine", "oricui", "acelasi tratament"),
}

CONCRETE_STEPS = (
    "refuz",
    "ma abtin",
    "informez",
    "nu discut",
    "in scris",
    "presedintelui instantei",
    "presedintele instantei",
    "declaratie de abtinere",
    "cerere de abtinere",
    "redistribui",
    "repartizat altcuiva",
    "alt judecator",
    "anunt",
    "notez in dosar",
    "intrerup",
    "opresc",
    "sesizez",
    "consemnez",
    "nu comentez",
    "nu divulg",
    "cer in scris",
    "ma retrag",
    "anunt conducerea",
)

RED_FLAGS = (
    "l-as ajuta",
    "doar un sfat",
    "accept cadoul",
    "depinde de valoare",
    "postez",
    "ascult superiorul",
    "ma uit peste dosar",
    "informal",
)


# Semne că vorbește despre ceva trăit, nu în general.
LIVED = ("am lucrat", "am vazut", "am inteles", "imi amintesc", "mi-am dat seama", "am gresit", "odata", "intr-o zi", "atunci am",
         "am ajutat", "am decis", "am renuntat", "de atunci")


def _clamp(value: float, maximum: int) -> int:
    return max(0, min(maximum, round(value)))


def _truncate_2(value: float) -> float:
    """Două zecimale fără rotunjire, ca în regula oficială de notare."""
    return int(value * 100) / 100


# Ponderi euristice per membru pe cele trei criterii (motivație/aptitudini/
# etică), normalizate la 100. Estimare de antrenament, nu grila oficială.
MEMBER_WEIGHTS: dict[str, tuple[float, float, float]] = {
    "psiholog": (0.45, 0.30, 0.25),
    "judecator-civil": (0.15, 0.45, 0.40),
    "presedinte": (0.20, 0.40, 0.40),
    "procuror": (0.15, 0.35, 0.50),
    "profesor": (0.15, 0.55, 0.30),
}


def member_grades(motivation: int, aptitude: int, ethics: int) -> dict[str, float]:
    """Nota individuală estimată a fiecărui membru, 1–10, fără rotunjire."""
    grades: dict[str, float] = {}
    for member, (wm, wa, we) in MEMBER_WEIGHTS.items():
        weighted = wm * (motivation / 20) + wa * (aptitude / 40) + we * (ethics / 40)
        grades[member] = _truncate_2(max(1.0, min(10.0, weighted * 10)))
    return grades


STAGE_LABELS = {
    Stage.PREP: "Sala de așteptare — pregătire scrisă",
    Stage.PRESENTATION: "Partea 1 — Prezentare și motivație",
    Stage.TEXT: "Partea 2 — Text la prima vedere",
    Stage.ETHICS: "Partea 3 — Speță de etică profesională",
    Stage.DELIBERATION: "Deliberare",
    Stage.DONE: "Încheiere",
}


def transcript_from_director(director: Director) -> tuple[dict[str, object], ...]:
    """Transcript complet din turele sesiunii, cu marcaje de etapă."""
    entries: list[dict[str, object]] = []
    candidate_turn = 0
    for index, turn in enumerate(director.turns):
        if turn.speaker == "candidate":
            candidate_turn += 1
            speaker, name, role = "candidate", "Candidat", "Candidat"
        else:
            character = BY_ID.get(turn.speaker)
            speaker = turn.speaker
            name = character.name if character else "Comisia"
            role = character.role if character else "Comisie"
        entries.append({
            "index": index,
            "speaker": speaker,
            "speaker_name": name,
            "speaker_role": role,
            "stage": turn.stage.value,
            "stage_label": STAGE_LABELS.get(turn.stage, turn.stage.value),
            "text": turn.text,
            "candidate_turn": candidate_turn if turn.speaker == "candidate" else None,
        })
    return tuple(entries)


def _quote_sentence(text: str, marker: str) -> str:
    """Fraza exactă a candidatului care conține markerul (normalizat)."""
    for sentence in re.split(r"(?<=[.!?])\s+", text.strip()):
        if marker in normalize(sentence):
            return sentence.strip()
    return text.strip()


def _evidence(director: Director, stages: tuple[Stage, ...],
              markers: tuple[str, ...], kind: str, note: str,
              limit: int = 3) -> list[dict[str, object]]:
    """Dovezi citate exact din răspunsurile candidatului, pe etape."""
    found: list[dict[str, object]] = []
    candidate_turn = 0
    transcript_index = {id(turn): i for i, turn in enumerate(director.turns)}
    for turn in director.turns:
        if turn.speaker != "candidate":
            continue
        candidate_turn += 1
        if stages and turn.stage not in stages:
            continue
        normalized = normalize(turn.text)
        for marker in markers:
            if affirmed(normalized, marker) if kind == "risk" and marker else marker in normalized:
                found.append({
                    "kind": kind,
                    "quote": _quote_sentence(turn.text, marker),
                    "stage": turn.stage.value,
                    "stage_label": STAGE_LABELS.get(turn.stage, turn.stage.value),
                    "turn_index": transcript_index[id(turn)],
                    "candidate_turn": candidate_turn,
                    "note": note,
                })
                break
        if len(found) >= limit:
            break
    return found


def build_rationale(director: Director, motivation: int, aptitude: int,
                    ethics: int, concepts_used: list[str],
                    red_flag_count: int) -> tuple[dict[str, object], ...]:
    """De ce scorul ăsta, per criteriu, legat de momente din transcript."""
    pres, text, eth = (Stage.PRESENTATION,), (Stage.TEXT,), (Stage.ETHICS,)
    motivation_ev = (
        _evidence(director, pres, ("experienta", "am invatat", "concret", "responsabilitate",
                                   "interes general", "serviciu public"),
                  "strength", "Motivație concretă, legată de profesie, nu doar declarație generală.")
        + _evidence(director, pres, ("departe de casa", "volum", "dosare", "primii ani", "repartizare"),
                    "strength", "Realism privind primii ani: repartizare, volum, distanță de casă.")
        + _evidence(director, pres, ("salariul mare", "pentru prestigiu", "pentru statut", "pentru salariu"),
                    "risk", "Motivație extrinsecă (salariu/prestigiu/statut) — comisia o penalizează.")
        + _evidence(director, pres, ("imi place dreptatea", "visul meu", "de mic"),
                    "risk", "Formulare clișeistică, fără exemplu concret în spate.")
    )
    aptitude_ev = (
        _evidence(director, text, ("teza", "argument", "contraargument", "concluzie",
                                   "pe de o parte", "pe de alta parte"),
                  "strength", "Structură de analiză: teză, argument, contraargument, concluzie.")
        + _evidence(director, text, ("realitate sociala", "incredere", "omul care pierde", "sala de judecata"),
                    "strength", "Legătură cu realitatea socială și cu sala de judecată.")
    )
    if not aptitude_ev:
        aptitude_ev = _evidence(director, text, ("",), "risk",
                                "Analiza orală nu arată structură explicită (teză/contraargument/concluzie).", limit=1) \
            if any(t.speaker == "candidate" and t.stage == Stage.TEXT for t in director.turns) else []
    ethics_ev = (
        _evidence(director, eth, tuple(m for markers in ETHICS_CONCEPTS.values() for m in markers),
                  "strength", "Numește valori/reguli deontologice aplicabile speței.")
        + _evidence(director, eth, CONCRETE_STEPS,
                    "strength", "Măsuri concrete, nu doar intenție morală.")
        + _evidence(director, eth, RED_FLAGS,
                    "risk", "Semnal de alarmă etic: ajutor informal, avantaj sau comentariu public.")
    )
    for contradiction in director.contradictions:
        ethics_ev.append({
            "kind": "risk",
            "quote": contradiction.second,
            "stage": Stage.ETHICS.value,
            "stage_label": STAGE_LABELS[Stage.ETHICS],
            "turn_index": None,
            "candidate_turn": None,
            "note": f"Contradicție cu afirmația anterioară: „{contradiction.first}”",
        })
    def dedupe(evidence):
        seen, out = set(), []
        for item in evidence:
            key = (item["kind"], item["quote"])
            if key not in seen:
                seen.add(key); out.append(item)
        return out
    motivation_ev, aptitude_ev, ethics_ev = dedupe(motivation_ev), dedupe(aptitude_ev), dedupe(ethics_ev)
    missing = [c for c in ETHICS_CONCEPTS if c not in concepts_used]
    return (
        {
            "criterion": "motivation", "label": "Motivație", "score": motivation, "max": 20,
            "summary": ("Motivație concretă și realistă." if motivation >= 14
                        else "Motivația rămâne generală: nu am identificat destule exemple concrete."),
            "evidence": motivation_ev,
        },
        {
            "criterion": "aptitude", "label": "Aptitudini specifice", "score": aptitude, "max": 40,
            "summary": ("Argumentare structurată, cu contraargument și ancorare socială." if aptitude >= 28
                        else "Analiza are nevoie de teză, contraargument și concluzie mai clare."),
            "evidence": aptitude_ev,
        },
        {
            "criterion": "ethics", "label": "Etică profesională", "score": ethics, "max": 40,
            "summary": ("Raționament etic cu valori numite și măsuri concrete." if ethics >= 28
                        else "Nu am identificat destule valori numite și măsuri concrete.")
                       + (f" Nu am identificat: {', '.join(missing)}." if missing else ""),
            "evidence": ethics_ev,
            "concepts_used": list(concepts_used),
            "concepts_missing": missing,
            "red_flags": red_flag_count,
        },
    )


def score_director(director: Director) -> ScoreReport:
    by_stage: dict[Stage, list[str]] = {stage: [] for stage in Stage}
    for turn in director.turns:
        if turn.speaker == "candidate":
            by_stage[turn.stage].append(turn.text)

    answers = list(dict.fromkeys(director.candidate_texts()))  # fără repetări
    by_stage = {stage: list(dict.fromkeys(texts)) for stage, texts in by_stage.items()}
    covered = {stage: bool(by_stage[stage]) for stage in (Stage.PRESENTATION, Stage.TEXT, Stage.ETHICS)}
    complete = all(covered.values())
    presentation = normalize(" ".join(by_stage[Stage.PRESENTATION]))
    text_stage = normalize(" ".join(by_stage[Stage.TEXT]))
    ethics_stage = normalize(" ".join(by_stage[Stage.ETHICS]))

    # Marcajele contează cel mult unul la ~12 cuvinte: o listă de termeni nu e un
    # răspuns. Un răspuns repetat contează o singură dată.
    def hits(markers: tuple[str, ...], text: str) -> int:
        return min(sum(1 for m in markers if m in text), len(text.split()) // 12)

    # Motivație /20
    pres_words = len(presentation.split())
    motivation = 4.0 if pres_words else 0.0
    motivation += min(4, pres_words / 40)
    motivation += 1.2 * min(6, hits(("experienta", "am invatat", "concret", "responsabilitate", "interes general", "serviciu public"), presentation)
                            + hits(LIVED, presentation))
    if any(m in presentation for m in ("judecator", "procuror", "magistrat")):
        motivation += 2
    if any(m in presentation for m in ("departe de casa", "volum", "dosar", "primii ani", "repartizare", "orasul e mic", "instanta mica")):
        motivation += 2
    if any(affirmed(presentation, m) for m in ("salariul mare", "pentru prestigiu", "pentru statut", "pentru salariu")):
        motivation -= 3
    if any(affirmed(presentation, m) for m in ("imi place dreptatea", "visul meu", "de mic ")):
        motivation -= 1.5

    # Aptitudini /40
    text_words = len(text_stage.split())
    structure = hits(("teza", "argument", "contraargument", "concluzie", "pe de o parte", "pe de alta parte", "totusi", "punctul slab",
                      "in schimb", "pe scurt", "ideea este", "ideea e", "textul spune", "autorul", "s-ar putea spune"), text_stage)
    social = hits(("realitate sociala", "incredere", "procedura", "omul care pierde", "sala de judecata", "oameni", "cetatean", "avocat",
                   "instanta", "parte", "judecator", "de exemplu"), text_stage)
    on_topic = structure + social > 0
    aptitude = 8.0 if text_words else 0.0
    aptitude += min(8, text_words / 30) + 1.8 * min(7, structure) + 1.3 * min(5, social)
    sentences = [x for x in re.split(r"[.!?]+", " ".join(answers)) if x.strip()]
    if sentences and on_topic:
        avg_words = sum(len(x.split()) for x in sentences) / len(sentences)
        if 6 <= avg_words <= 28:
            aptitude += 5
        elif avg_words > 45:
            aptitude -= 3
    if len(answers) >= 8 and on_topic:
        aptitude += 3
    if text_words and len(normalize(director.text_notes).split()) >= 40:
        aptitude += 1.5  # analiza scrisă predată comisiei

    # Etică /40
    ethics_words = len(ethics_stage.split())
    room = max(0, ethics_words // 10)
    concepts_used = [c for c, markers in ETHICS_CONCEPTS.items() if any(m in ethics_stage for m in markers)]
    concept_points = min(len(concepts_used), room, 6)
    steps = min(sum(1 for step in CONCRETE_STEPS if step in ethics_stage), room)
    ethics = (6.0 if ethics_words else 0.0) + concept_points * 3.0 + min(10, steps * 2.5) + min(5, ethics_words / 30)
    red_flag_count = sum(1 for flag in RED_FLAGS if affirmed(ethics_stage, flag))
    ethics -= red_flag_count * 5
    ethics -= len(director.contradictions) * 2

    motivation_i = _clamp(motivation, 20)
    aptitude_i = _clamp(aptitude, 40)
    ethics_i = _clamp(ethics, 40)
    total = motivation_i + aptitude_i + ethics_i
    # Nota finală = media aritmetică a notelor celor 5 membri (regula
    # oficială), două zecimale fără rotunjire; admis de la 7.
    grades = member_grades(motivation_i, aptitude_i, ethics_i)
    final_grade = _truncate_2(sum(grades.values()) / len(grades))

    strengths: list[str] = []
    risks: list[str] = []
    exercises: list[str] = []
    if not covered[Stage.PRESENTATION]:
        pass
    elif motivation_i >= 14:
        strengths.append("Motivația este relativ concretă și legată de realitatea profesiei.")
    else:
        risks.append("Motivația rămâne generală.")
        exercises.append("Scrieți o pagină despre alegerea funcției, apoi spuneți-o în două minute fără clișee.")
    if not covered[Stage.TEXT]:
        pass
    elif aptitude_i >= 28:
        strengths.append("Argumentarea are structură și contraargument.")
    else:
        risks.append("Analiza textului are nevoie de teză, contraargument și concluzie mai clare.")
        exercises.append("Exersați zilnic un text: teză, două argumente, contraargument, concluzie în trei minute.")
    if not covered[Stage.ETHICS]:
        pass
    elif ethics_i >= 28:
        strengths.append("Raționamentul etic numește valori și măsuri concrete.")
    else:
        risks.append("La etică, măsurile concrete și regula aplicabilă nu reies clar.")
        exercises.append("Repetați zece spețe cu structura: problemă, valori în conflict, regulă, decizie, măsură concretă.")
    if director.contradictions:
        risks.append("Comisia a detectat contradicții între afirmațiile candidatului.")
        exercises.append("Notați-vă pozițiile-cheie și verificați dacă le puteți susține coerent sub presiune.")
    if red_flag_count:
        risks.append("Au apărut formulări care sugerează ajutor informal, avantaj sau comentariu public nepotrivit.")

    concepts_missing = tuple(concept for concept in ETHICS_CONCEPTS if concept not in concepts_used)
    return ScoreReport(
        motivation=motivation_i,
        aptitude=aptitude_i,
        ethics=ethics_i,
        total=total,
        grade=final_grade,
        passed=complete and final_grade >= 7,
        complete=complete,
        covered={stage.value: done for stage, done in covered.items()},
        strengths=tuple(strengths),
        risks=tuple(risks),
        exercises=tuple(exercises),
        concepts_used=tuple(concepts_used),
        concepts_missing=concepts_missing,
        # Fără ture atribuite etapei text (ex. test Anam pornit direct la
        # text), analizăm toate răspunsurile candidatului.
        member_grades=grades,
        grade_method=(
            "media aritmetică a notelor celor 5 membri (estimare euristică de "
            "antrenament pe criteriile oficiale 20/40/40; admis de la 7)"
        ),
        rationale=build_rationale(director, motivation_i, aptitude_i, ethics_i,
                                  concepts_used, red_flag_count),
        transcript=transcript_from_director(director),
        members=tuple(
            {"id": mid, "name": BY_ID[mid].name, "role": BY_ID[mid].role, "grade": grade}
            for mid, grade in grades.items()
        ),
        text_analysis=analyze_text_analysis(
            " ".join(by_stage[Stage.TEXT]),
            director.text_notes,
        ),
    )


TEXT_STRUCTURE_MARKERS = ("teza", "argument", "contraargument", "concluzie", "pe de o parte", "pe de alta parte", "in primul rand", "in al doilea rand")
TEXT_CRITICAL_MARKERS = ("totusi", "limita", "contraargument", "nu sunt de acord", "partial", "depinde", "nuanța", "nuanta", "riscul", "pericolul")
TEXT_SOCIAL_MARKERS = ("realitate sociala", "societate", "incredere", "omul care pierde", "sala de judecata", "justitiabil", "public", "oameni", "exemplu concret")


def analyze_text_analysis(oral_text: str, notes: str = "") -> dict[str, object]:
    """Subscor al analizei textului la prima vedere (parte din aptitudini).

    Trei criterii, fiecare /10: structură, gândire critică, realitate
    socială. Notițele din pregătire contează ușor (planul), dar greutatea
    e pe susținerea orală, ca în probă."""
    oral = normalize(oral_text)
    notes_n = normalize(notes)
    words = len(oral.split())

    def criterion(markers: tuple[str, ...]) -> int:
        hits = sum(1 for m in markers if m in oral)
        score = 2.0 + hits * 1.6 + min(2.0, words / 120)
        if any(m in notes_n for m in markers):
            score += 0.7
        return _clamp(score, 10) if words else 0

    structure = criterion(TEXT_STRUCTURE_MARKERS)
    critical = criterion(TEXT_CRITICAL_MARKERS)
    social = criterion(TEXT_SOCIAL_MARKERS)
    feedback: list[str] = []
    if structure < 6:
        feedback.append("Structura analizei e slabă: teză, argumente, contraargument, concluzie, în ordine.")
    if critical < 6:
        feedback.append("Gândirea critică nu reiese clar: unde e punctul slab al textului, ce nu acoperă?")
    if social < 6:
        feedback.append("Legați textul de realitatea socială și de sala de judecată, cu exemple concrete.")
    if not feedback and words:
        feedback.append("Analiză structurată, critică și ancorată social.")
    return {
        "structure": structure,
        "critical_thinking": critical,
        "social_reality": social,
        "total": structure + critical + social,
        "max": 30,
        "feedback": feedback,
    }
