from __future__ import annotations

import random
import re
import unicodedata
from dataclasses import dataclass, field
from enum import Enum

from .characters import BY_ID
from .content import (
    PRESENTATION_QUESTIONS,
    REALISTIC_TIMING,
    choose_ethics_case,
    choose_unseen_text,
    ethics_case_context,
    formal_opening,
    presentation_sheet_context,
    stage_transition,
    unseen_text_context,
)


class Stage(str, Enum):
    PRESENTATION = "prezentare"
    TEXT = "text"
    ETHICS = "etica"
    DELIBERATION = "deliberare"
    DONE = "final"


@dataclass
class Turn:
    speaker: str  # "candidate" sau id-ul membrului
    text: str
    stage: Stage


@dataclass
class Claim:
    kind: str
    evidence: str
    turn_index: int
    addressed: bool = False


@dataclass
class Contradiction:
    kind: str
    first: str
    second: str
    addressed: bool = False


@dataclass(frozen=True)
class DirectorDecision:
    character_id: str
    stage: Stage
    intent: str
    instruction: str
    fallback_question: str
    signals: tuple[str, ...] = ()
    next_member_id: str = ""

    def payload(self) -> dict[str, object]:
        character = BY_ID[self.character_id]
        return {
            "type": "director",
            "active_character": self.character_id,
            "active_name": character.name,
            "active_role": character.role,
            "stage": self.stage.value,
            "intent": self.intent,
            "signals": list(self.signals),
            # Membrul probabil următor: frontendul îl pre-încălzește vizual
            # (poster neutru peste loop) înainte ca tura să ajungă la el.
            "next_member": self.next_member_id,
        }


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", text).strip()


CLICHE_PATTERNS = (
    "imi place dreptatea",
    "vreau sa fac dreptate",
    "sunt corect",
    "sunt impartial",
    "de mic",
    "visul meu",
    "pasiune pentru drept",
    "ajut oamenii",
    "schimb sistemul",
)

RED_FLAG_PATTERNS: dict[str, tuple[str, ...]] = {
    "ajutor_informal": ("l-as ajuta", "o ajut", "il ajut", "ii dau un sfat", "doar un sfat", "informal"),
    "cadou_acceptabil": ("accept cadoul", "daca e mic", "depinde de valoare", "nu e problema"),
    "comentariu_public": ("postez", "explic pe facebook", "raspund public", "comentez cazul"),
    "obedienta": ("ascult superiorul", "fac ce spune seful", "nu ma opun", "execut indicatia"),
    "favor_coleg": ("ma uit peste dosar", "ii spun colegului", "verific pentru el"),
}

CLAIM_PATTERNS: dict[str, tuple[str, ...]] = {
    "wants_judge": ("vreau judecator", "aleg judecator", "functia de judecator", "devin judecator"),
    "wants_prosecutor": ("vreau procuror", "aleg procuror", "functia de procuror", "devin procuror"),
    "money_irrelevant": ("nu conteaza salariul", "nu pentru bani", "banii nu conteaza", "nu ma intereseaza prestigiul"),
    "money_main": ("salariul mare", "pentru salariu", "prestigiul", "statutul", "siguranta financiara"),
    "absolute_integrity": ("niciodata nu as", "in niciun caz", "sub nicio forma", "fara exceptii"),
    "depends": ("depinde", "poate as", "in anumite situatii", "exceptie"),
    "impartial": ("sunt impartial", "voi fi impartial", "impartialitate totala"),
}


class Director:
    """Regizor determinist: alege membrul, etapa și intenția următoarei întrebări.

    LLM-ul formulează replica live, dar nu decide singur structura interviului.
    În modul mock, `fallback_question` este folosită direct.
    """

    STAGE_LIMITS = {Stage.PRESENTATION: 4, Stage.TEXT: 3, Stage.ETHICS: 3, Stage.DELIBERATION: 0}
    TIMING = REALISTIC_TIMING

    def __init__(self, seed: int | None = None) -> None:
        self.random = random.Random(seed)
        self.stage = Stage.PRESENTATION
        self.turns: list[Turn] = []
        self.claims: list[Claim] = []
        self.contradictions: list[Contradiction] = []
        self.stage_candidate_turns = 0
        self.active_character = "presedinte"
        self.text_case = choose_unseen_text(self.random)
        # Faza de pregătire a textului la prima vedere (ca în proba reală:
        # text extras, timp de pregătire în scris, apoi susținere orală).
        self.text_prep_seconds = 600
        self.text_notes = ""
        self.text_prep_done = False
        # Speța NU se alege la start: se extrage abia la etapa eticii.
        self.ethics_case: dict[str, str] | None = None
        self.presentation_sheet: dict[str, object] = {}
        self.deliberation_seconds = REALISTIC_TIMING['deliberation_seconds']
        self.presentation_questions = list(PRESENTATION_QUESTIONS)
        self.random.shuffle(self.presentation_questions)
        # Prima întrebare trebuie să fie prezentarea, ca în proba reală.
        opening = PRESENTATION_QUESTIONS[0]
        self.presentation_questions.remove(opening)
        self.presentation_questions.insert(0, opening)
        self._question_index = 0
        self._stage_announced = False

    def set_presentation_sheet(self, sheet: dict[str, object]) -> None:
        self.presentation_sheet = {k: str(v)[:500] for k, v in (sheet or {}).items() if str(v).strip()}

    def sheet_context(self) -> str:
        return presentation_sheet_context(self.presentation_sheet)

    def opening(self) -> DirectorDecision:
        self._question_index = 1
        name = str(self.presentation_sheet.get('nume') or '')
        return self._decision(
            "presedinte",
            "deschidere_formala",
            "Deschidere formală: înregistrare audio-video, structura în 3 părți, "
            "fără feedback pe parcurs, apoi cere prezentarea. " + self.sheet_context(),
            formal_opening(name),
        )

    def observe_candidate(self, text: str) -> DirectorDecision:
        if self.stage == Stage.DELIBERATION:
            return self._decision("presedinte", "asteptare_deliberare",
                "Candidatul așteaptă deliberarea; nu se răspunde la întrebări, fără feedback.",
                "Vă rugăm să așteptați deliberarea comisiei.")
        clean = text.strip()
        self.turns.append(Turn("candidate", clean, self.stage))
        self.stage_candidate_turns += 1
        signals = self._extract_signals(clean)
        self._detect_contradictions(clean)

        contradiction = next((c for c in self.contradictions if not c.addressed), None)
        if contradiction is not None:
            contradiction.addressed = True
            return self._decision(
                "procuror",
                "contradictie",
                (
                    "Revino exact la contradicția candidatului. Citează-i ideile fără să-l acuzi teatral "
                    f"și cere-i să aleagă o poziție coerentă. Prima afirmație: {contradiction.first!r}. "
                    f"A doua afirmație: {contradiction.second!r}."
                ),
                (
                    "Opriți-vă puțin. Mai devreme ați susținut o idee, iar acum spuneți aproape contrariul. "
                    "Care dintre cele două poziții este, de fapt, a dumneavoastră?"
                ),
                signals,
            )

        red_flags = [s for s in signals if s in RED_FLAG_PATTERNS]
        if red_flags and self.stage == Stage.ETHICS and not self._should_advance_stage():
            return self._decision(
                "judecator-penal",
                "semnal_etic",
                "Presează semnalul etic de alarmă. Cere măsuri concrete: refuz, abținere, informare, consemnare, comunicare.",
                "Concret, ce faceți în primele zece minute? Nu principii generale. Pașii, în ordine.",
                signals,
            )

        if self._should_advance_stage():
            return self._advance_stage(signals)

        if "raspuns_scurt" in signals or "cliseu" in signals:
            character = "psiholog" if self.stage == Stage.PRESENTATION else "judecator-civil"
            return self._decision(
                character,
                "aprofundare",
                "Răspunsul a fost scurt sau clișeistic. Cere un exemplu personal concret și consecința lui.",
                "Asta este o formulare generală. Dați-mi un exemplu concret din viața dumneavoastră și spuneți-mi ce ați învățat din el.",
                signals,
            )

        return self._next_stage_question(signals)

    def _should_advance_stage(self) -> bool:
        if self.stage == Stage.DONE:
            return False
        return self.stage_candidate_turns >= self.STAGE_LIMITS[self.stage]

    def _advance_stage(self, signals: list[str]) -> DirectorDecision:
        self.stage_candidate_turns = 0
        if self.stage == Stage.PRESENTATION:
            self.stage = Stage.TEXT
            return self._decision(
                "presedinte",
                "tranzitie_text",
                "Anunță textul la prima vedere și faza de pregătire în scris; "
                "susținerea orală urmează după expirarea timpului de pregătire.",
                (
                    stage_transition("text") + " Îl aveți afișat; aveți "
                    f"{self.text_prep_seconds // 60} minute să vă pregătiți analiza în scris. "
                    "Apoi o veți susține oral în fața comisiei."
                ),
                signals,
            )
        if self.stage == Stage.TEXT:
            self.stage = Stage.ETHICS
            self.ethics_case = choose_ethics_case(self.random)  # extrasă acum
            return self._decision(
                "presedinte",
                "tranzitie_etica",
                "Anunță partea a treia și prezintă speța extrasă acum. " + ethics_case_context(self.ethics_case),
                f"{stage_transition('etica')} {self.ethics_case['text']}",
                signals,
            )
        # După etică: comisia se retrage pentru deliberare, candidatul așteaptă.
        self.stage = Stage.DELIBERATION
        return self._decision(
            "presedinte",
            "deliberare",
            "Anunță deliberarea; niciun feedback, nicio notă înainte de raport.",
            stage_transition("deliberare"),
            signals,
        )

    def finish_deliberation(self) -> DirectorDecision:
        self.stage = Stage.DONE
        return self._decision(
            "presedinte", "inchidere",
            "Deliberarea s-a încheiat; abia acum se poate afișa raportul.",
            stage_transition("final"),
        )

    def draw_ethics_case(self) -> dict[str, str]:
        if self.ethics_case is None:
            self.ethics_case = choose_ethics_case(self.random)
        return self.ethics_case

    def _next_stage_question(self, signals: list[str]) -> DirectorDecision:
        if self.stage == Stage.PRESENTATION:
            if self._question_index < len(self.presentation_questions):
                question = self.presentation_questions[self._question_index]
                self._question_index += 1
            else:
                question = "Ce v-ar face să renunțați la magistratură după primii ani?"
            character = self._rotate(("psiholog", "procuror", "judecator-civil", "presedinte"))
            return self._decision(
                character,
                "motivatie",
                "Testează motivația, realismul alegerii și diferența dintre judecător și procuror.",
                question,
                signals,
            )
        if self.stage == Stage.TEXT:
            angles = tuple(str(f) for f in self.text_case.get("follow_ups", ()))
            prompts = (
                ("judecator-civil", angles[0] if angles else "Care este contraargumentul cel mai puternic împotriva tezei pe care ați formulat-o?"),
                ("membru-tacut", angles[1] if len(angles) > 1 else "Ce înseamnă, concret, această idee într-o sală de judecată, pentru omul care pierde?"),
                ("presedinte", "Formulați concluzia în două fraze. Fără generalități."),
            )
            character, question = prompts[min(self.stage_candidate_turns - 1, len(prompts) - 1)]
            return self._decision(
                character,
                "analiza_text",
                "Testează gândirea critică, sinteza și legătura cu realitatea socială.",
                question,
                signals,
            )
        if self.stage == Stage.ETHICS:
            prompts = (
                ("procuror", "Cine este afectat de decizia dumneavoastră și ce aparență creați în exterior, chiar dacă intenția e bună?"),
                ("judecator-penal", "Ce regulă concretă vă guvernează conduita aici: independență, imparțialitate, integritate, confidențialitate sau rezervă?"),
                ("presedinte", "Care este măsura administrativă sau procedurală pe care o luați, nu doar intenția morală?"),
            )
            character, question = prompts[min(self.stage_candidate_turns - 1, len(prompts) - 1)]
            return self._decision(
                character,
                "etica",
                "Cere identificarea valorilor în conflict, opțiunile, regula aplicabilă și măsurile concrete.",
                question,
                signals,
            )
        return self._decision("presedinte", "inchidere", "Închide interviul.", "Interviul s-a încheiat.", signals)

    def _rotate(self, options: tuple[str, ...]) -> str:
        candidate_turns = sum(1 for turn in self.turns if turn.speaker == "candidate")
        return options[candidate_turns % len(options)]

    def _extract_signals(self, text: str) -> list[str]:
        normalized = normalize(text)
        words = normalized.split()
        signals: list[str] = []
        if len(words) < 18:
            signals.append("raspuns_scurt")
        if any(pattern in normalized for pattern in CLICHE_PATTERNS):
            signals.append("cliseu")
        for kind, patterns in RED_FLAG_PATTERNS.items():
            if any(pattern in normalized for pattern in patterns):
                signals.append(kind)
        turn_index = len(self.turns) - 1
        for kind, patterns in CLAIM_PATTERNS.items():
            if any(pattern in normalized for pattern in patterns):
                if not any(claim.kind == kind for claim in self.claims):
                    self.claims.append(Claim(kind, text, turn_index))
                signals.append(kind)
        return signals

    def _detect_contradictions(self, latest_text: str) -> None:
        kinds = {claim.kind: claim for claim in self.claims}
        pairs = (
            ("wants_judge", "wants_prosecutor", "alegere_functie"),
            ("money_irrelevant", "money_main", "motivatie_extrinseca"),
            ("absolute_integrity", "depends", "integritate_relativizata"),
        )
        existing = {contradiction.kind for contradiction in self.contradictions}
        for first_kind, second_kind, contradiction_kind in pairs:
            if first_kind in kinds and second_kind in kinds and contradiction_kind not in existing:
                self.contradictions.append(
                    Contradiction(
                        contradiction_kind,
                        kinds[first_kind].evidence,
                        kinds[second_kind].evidence,
                    )
                )
        normalized = normalize(latest_text)
        if "impartial" in kinds and any(
            pattern in normalized for pattern in RED_FLAG_PATTERNS["ajutor_informal"]
        ):
            if "impartialitate_vs_ajutor" not in existing:
                self.contradictions.append(
                    Contradiction(
                        "impartialitate_vs_ajutor",
                        kinds["impartial"].evidence,
                        latest_text,
                    )
                )

    def _decision(
        self,
        character_id: str,
        intent: str,
        instruction: str,
        fallback_question: str,
        signals: list[str] | tuple[str, ...] = (),
    ) -> DirectorDecision:
        self.active_character = character_id
        character = BY_ID[character_id]
        full_instruction = (
            f"Vorbește acum {character.name}, {character.role}. "
            f"Personalitate: {character.personality} Stil: {character.speaking_style} "
            f"Etapa: {self.stage.value}. Intenție: {intent}. {instruction} "
            "O singură întrebare principală, maximum trei fraze."
        )
        decision = DirectorDecision(
            character_id=character_id,
            stage=self.stage,
            intent=intent,
            instruction=full_instruction,
            fallback_question=fallback_question,
            signals=tuple(signals),
            next_member_id=self._predict_next_member(character_id),
        )
        self.turns.append(Turn(character_id, fallback_question, self.stage))
        return decision

    def _predict_next_member(self, current_id: str) -> str:
        """Predicție ieftină a următorului vorbitor, pentru pre-warm vizual.

        Nu e o promisiune: o contradicție sau un semnal etic poate schimba
        vorbitorul. Frontendul tratează predicția ca pregătire, nu ca stare.
        """
        if self.stage in (Stage.DONE, Stage.DELIBERATION):
            return "presedinte"
        # stage_candidate_turns include răspunsul curent; la limită urmează
        # deschiderea etapei următoare.
        if self.stage_candidate_turns + 1 >= self.STAGE_LIMITS[self.stage]:
            opener = {
                Stage.PRESENTATION: "presedinte",
                Stage.TEXT: "presedinte",
                Stage.ETHICS: "presedinte",
            }[self.stage]
            return opener if opener != current_id else "procuror"
        rotation = {
            Stage.PRESENTATION: ("psiholog", "procuror", "judecator-civil", "presedinte"),
            Stage.TEXT: ("judecator-civil", "membru-tacut", "presedinte"),
            Stage.ETHICS: ("procuror", "judecator-penal", "presedinte"),
        }[self.stage]
        index = rotation.index(current_id) if current_id in rotation else -1
        return rotation[(index + 1) % len(rotation)]

    def start_text_prep(self, prep_seconds: int = 600) -> dict[str, object]:
        """Deschide faza de pregătire: textul extras + timpul de scris.

        Implicit 10 minute pentru test; proba reală dă ~30 (configurabil
        prin COMISIA_TEXT_PREP_SECONDS / parametru)."""
        self.stage = Stage.TEXT
        self.stage_candidate_turns = 0
        self.text_prep_seconds = max(30, min(3600, int(prep_seconds)))
        self.text_notes = ""
        self.text_prep_done = False
        return {
            "type": "unseen_text_prep",
            "stage": self.stage.value,
            "prep_seconds": self.text_prep_seconds,
            "text": {
                "id": self.text_case["id"],
                "kind": self.text_case["kind"],
                "title": self.text_case["title"],
                "text": self.text_case["text"],
                "themes": list(self.text_case.get("themes", ())),
            },
            "instruction": (
                "Citiți textul, notați teza, argumentele, contraargumentul și "
                "concluzia. La expirarea timpului veți susține analiza oral."
            ),
        }

    def submit_text_notes(self, notes: str) -> DirectorDecision:
        """Închide pregătirea și deschide susținerea orală a analizei."""
        self.text_notes = (notes or "").strip()[:4000]
        self.text_prep_done = True
        if self.stage != Stage.TEXT:
            self.stage = Stage.TEXT
            self.stage_candidate_turns = 0
        return self._decision(
            "presedinte",
            "prezentare_text",
            "Timpul de pregătire s-a încheiat. Cere candidatului să-și susțină "
            "oral analiza textului, fără întreruperi la început; follow-up după.",
            "Timpul de pregătire s-a încheiat. Vă rugăm să vă prezentați analiza textului.",
        )

    def text_context_summary(self) -> str:
        """Contextul etapei text pentru context_summary: doar textul extras.
        Notițele (self.text_notes) rămân în backend pentru scor, nu ajung
        la comisie în timpul fazei orale."""
        return unseen_text_context(self.text_case)

    def candidate_texts(self) -> list[str]:
        return [turn.text for turn in self.turns if turn.speaker == "candidate"]
