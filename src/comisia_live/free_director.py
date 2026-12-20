"""Directorul interviului liber: dă cuvântul și ține etapele, nu dictează întrebări.

Alege cine vorbește și când o etapă a avut destul; membrul își formulează singur
întrebarea (frontend/improvise.js), din ce a spus candidatul sau un coleg.
`fallback_question` rămâne întrebarea de rezervă, dacă formularea nu reușește.
Nici numărul de întrebări, nici ordinea nu sunt oficiale (vezi SOURCES.md).
"""
from __future__ import annotations

from dataclasses import replace

from .characters import BY_ID
from .content import PRESENTATION_QUESTIONS
from .director import RED_FLAG_PATTERNS, Director, DirectorDecision, Stage

MEMBERS = ("psiholog", "judecator-civil", "presedinte", "procuror", "profesor")
# Replicile președintei, mai scurte decât formulele din content.py: se rostesc.
def spoken_opening(name: str) -> str:
    greeting = f"Bună ziua, {name.strip()}." if name.strip() else "Bună ziua."
    return (
        f"{greeting} Luați loc, vă rog. Sunt Elena Vasilescu, președinta comisiei. La proba reală, interviul este înregistrat "
        "audio-video, conform legii. Vorbim întâi despre dumneavoastră, apoi despre textul pe care l-ați pregătit, "
        "iar la final vă citesc o speță de etică. Nu facem aprecieri pe parcurs. "
        "Vă ascultăm: cine sunteți și de ce doriți să deveniți magistrat?"
    )


def split_case(text: str) -> tuple[str, str]:
    """Speța de bază și răsturnarea ei, care se spune abia după primul răspuns."""
    base, _, twist = text.partition("Răsturnare:")
    twist = twist.strip()
    return base.strip(), twist[:1].upper() + twist[1:]


SPOKEN = {
    "tranzitie_text": "Bine. Trecem la textul pe care l-ați pregătit; avem analiza dumneavoastră în față. Vă rog, susțineți-o.",
    "deliberare": "Vă mulțumim, acestea au fost întrebările noastre. Vă rugăm să așteptați afară, pe hol; comisia deliberează.",
}
NO_NOTES = "Bine. Trecem la textul pe care l-ați extras. Nu avem o analiză scrisă de la dumneavoastră; vă rog, susțineți-o oral."
SCRIPTED = {"rasturnare", "deschidere_formala", "tranzitie_text", "tranzitie_etica", "deliberare", "inchidere",
            "asteptare_pregatire", "asteptare_deliberare"}
STAGE_NAMES = {
    Stage.PRESENTATION: "partea întâi, prezentarea și motivația candidatului",
    Stage.TEXT: "partea a doua, analiza textului la prima vedere",
    Stage.ETHICS: "partea a treia, speța de etică",
}
TEXT_THEMES = (
    "Care este contraargumentul cel mai puternic împotriva tezei pe care ați formulat-o?",
    "Ce înseamnă, concret, această idee pentru omul care pierde procesul?",
    "Formulați concluzia în două fraze. Fără generalități.",
)
ETHICS_THEMES = (
    "Cine este afectat de decizia dumneavoastră și ce aparență creați în exterior, chiar dacă intenția e bună?",
    "Ce regulă concretă vă guvernează conduita aici: independență, imparțialitate, integritate, confidențialitate sau rezervă?",
    "Care este măsura administrativă sau procedurală pe care o luați, nu doar intenția morală?",
    "Ce ați face dacă un coleg pe care îl respectați v-ar spune că exagerați?",
    "Ce ar trebui să se schimbe în situație ca să decideți altfel?",
)
ANGLES = {
    "candidat": "Pornește dintr-un detaliu concret din ultimele răspunsuri ale candidatului: ceva neclar, surprinzător sau care nu se leagă.",
    "coleg": "Leagă-te de întrebarea unui coleg din comisie și spune-i numele (de exemplu „Aș reveni la ce a întrebat domnul Petrescu”). Du ideea mai departe, din perspectiva funcției tale.",
    "tema": "Deschide un unghi nou, neatins până acum. O idee posibilă, pe care o poți schimba: ",
}


class FreeDirector(Director):
    # (minimum, maximum) de răspunsuri pe etapă: cam 8-14 întrebări în total
    RANGES = {Stage.PRESENTATION: (3, 5), Stage.TEXT: (3, 4), Stage.ETHICS: (2, 5)}

    def __init__(self, seed: int | None = None) -> None:
        super().__init__(seed)
        self.members = MEMBERS
        self.floor: list[str] = []  # cine a avut cuvântul, în ordine
        self.asked: set[str] = set()
        self.twist_told = False
        self._last_signals: list[str] = []
        self._last_words = 0
        self._verdict: tuple[int, bool] | None = None

    def observe_candidate(self, text: str) -> DirectorDecision:
        decision = super().observe_candidate(text)
        if decision.stage == Stage.ETHICS and not self.twist_told and decision.intent not in SCRIPTED:
            decision = self._twist() or decision
        if decision.intent not in SCRIPTED and decision.fallback_question in self.asked:
            decision = self._next_stage_question(list(decision.signals))
        return self._note(decision)

    def opening(self) -> DirectorDecision:
        self.asked.add(PRESENTATION_QUESTIONS[0])  # cuprinsă deja în deschiderea formală
        return self._note(super().opening())

    def _note(self, decision: DirectorDecision) -> DirectorDecision:
        line = SPOKEN.get(decision.intent)
        if decision.intent == "deschidere_formala":
            line = spoken_opening(str(self.presentation_sheet.get("nume") or ""))
        elif decision.intent == "tranzitie_etica" and self.ethics_case:
            line = f"Ajungem la ultima parte. Vă citesc o speță. {split_case(self.ethics_case['text'])[0]}"
        elif decision.intent == "tranzitie_text" and not self.text_notes.strip():
            line = NO_NOTES
        if line:
            decision = replace(decision, fallback_question=line)
        self.floor.append(decision.character_id)
        self.asked.add(decision.fallback_question)
        return decision

    def _extract_signals(self, text: str) -> list[str]:
        self._last_words = len(text.split())
        self._last_signals = super()._extract_signals(text)
        return self._last_signals

    def _should_advance_stage(self) -> bool:
        if self.stage not in self.RANGES:
            return super()._should_advance_stage()
        # O singură hotărâre pe răspuns, oricâte verificări face directorul.
        if self._verdict is None or self._verdict[0] != len(self.turns):
            self._verdict = (len(self.turns), self._enough())
        return self._verdict[1]

    def _enough(self) -> bool:
        least, most = self.RANGES[self.stage]
        if self.stage_candidate_turns < least:
            return False
        if self.stage_candidate_turns >= most:
            return True
        weak = {"raspuns_scurt", "cliseu", *RED_FLAG_PATTERNS} & set(self._last_signals)
        solid = not weak and self._last_words >= 20
        return self.random.random() < (.65 if solid else .1)

    def _twist(self) -> DirectorDecision | None:
        """După primul răspuns, un coleg schimbă datele speței."""
        self.twist_told = True
        twist = split_case(self.ethics_case["text"])[1] if self.ethics_case else ""
        if not twist:
            return None
        return self._decision(self._next_member(), "rasturnare", "Schimbi o dată a speței și asculți cum se adaptează.",
                              f"Schimb puțin datele: {twist} Ce faceți acum?")

    def case_so_far(self) -> str:
        if not self.ethics_case:
            return ""
        base, twist = split_case(self.ethics_case["text"])
        return f"{base} {twist}".strip() if self.twist_told else base

    def _next_member(self) -> str:
        """Cine a vorbit cel mai puțin, niciodată același de două ori la rând."""
        others = [m for m in self.members if not self.floor or m != self.floor[-1]]
        fewest = min(self.floor.count(m) for m in others)
        return self.random.choice([m for m in others if self.floor.count(m) == fewest])

    def _next_stage_question(self, signals: list[str]) -> DirectorDecision:
        themes = {
            Stage.PRESENTATION: tuple(self.presentation_questions) + ("Ce v-ar face să renunțați la magistratură după primii ani?",),
            Stage.TEXT: tuple(str(f) for f in self.text_case.get("follow_ups", ())) + TEXT_THEMES,
            Stage.ETHICS: ETHICS_THEMES,
        }.get(self.stage)
        if themes is None:
            return super()._next_stage_question(signals)
        theme = next((t for t in themes if t not in self.asked), themes[-1])
        intent = {Stage.PRESENTATION: "motivatie", Stage.TEXT: "analiza_text", Stage.ETHICS: "etica"}[self.stage]
        return self._decision(self._next_member(), intent, "", theme, signals)

    def brief(self, decision: DirectorDecision) -> str:
        """Îndrumarea pentru membrul care își formulează singur întrebarea."""
        if decision.intent in SCRIPTED:
            return ""
        if decision.intent in ("contradictie", "semnal_etic", "aprofundare"):
            angle = decision.instruction
        else:
            # Un coleg are ce relua abia după ce au vorbit măcar doi membri.
            names = ("candidat", "coleg", "tema") if len(set(self.floor[:-1])) > 1 else ("candidat", "tema")
            chosen = self.random.choices(names, weights=[{"candidat": 50, "coleg": 35, "tema": 15}[n] for n in names])[0]
            angle = ANGLES[chosen] + (decision.fallback_question if chosen == "tema" else "")
        return (
            f"Ești {BY_ID[decision.character_id].name}. Suntem în {STAGE_NAMES[decision.stage]}; rămâi în ea. {angle} "
            "Primele cuvinte sunt deja întrebarea sau situația, nu un rezumat al răspunsului candidatului."
        )


class TrialDirector(FreeDirector):
    """Proba gratuită: aceleași trei părți, mai scurte, cu doi membri. Ana Enache conduce."""

    RANGES = {Stage.PRESENTATION: (2, 2), Stage.TEXT: (1, 2), Stage.ETHICS: (2, 2)}
    LEAD = "psiholog"

    def __init__(self, seed: int | None = None) -> None:
        super().__init__(seed)
        self.members = (self.LEAD, "procuror")

    def _decision(self, character_id, intent, instruction, fallback_question, signals=()):
        if intent in SCRIPTED and intent != "rasturnare":
            character_id = self.LEAD
        elif character_id not in self.members or self.floor[-1:] == [character_id]:
            character_id = self._next_member()
        return super()._decision(character_id, intent, instruction, fallback_question, signals)

    def _note(self, decision: DirectorDecision) -> DirectorDecision:
        decision = super()._note(decision)
        if decision.intent != "deschidere_formala":
            return decision
        name = str(self.presentation_sheet.get("nume") or "").strip()
        return replace(decision, fallback_question=(
            f"Bună ziua{f', {name}' if name else ''}. Luați loc, vă rog. Sunt Ana Enache, psiholog. La această probă scurtă "
            "vă pun întrebări eu și domnul procuror Andrei Petrescu. Vorbim întâi despre dumneavoastră, apoi despre textul "
            "pe care l-ați pregătit, iar la final vă citesc o speță de etică. "
            "Vă ascultăm: cine sunteți și de ce doriți să deveniți magistrat?"
        ))
