"""Interviul condus de director, pe calea fețe-în-browser (Anam/Simli + agenți
ElevenLabs), fără LiveKit.

Browserul trimite răspunsurile candidatului (transcriptul vocal sau textul
scris); directorul determinist decide etapa, membrul care vorbește și ce
întreabă. Membrul ales primește replica în `first_line` (prima lui frază în
sesiunea nouă) și intenția în `director_instruction`, ca dynamic variables.
"""
from __future__ import annotations

from copy import deepcopy
import threading
import time
import uuid

from .characters import BY_ID
from .content import TEXTS
from .director import DirectorDecision, Stage
from .free_director import FreeDirector as Director

MAX_INTERVIEWS = 200
MAX_IMPROVISED = 30  # formulări per interviu (consumă credite ElevenLabs)
INTERVIEW_TTL_SECONDS = 4 * 3600


def _find_text(text_id: str) -> dict[str, object] | None:
    return next((t for t in TEXTS if t.get("id") == text_id), None)


def decision_payload(director: Director, decision: DirectorDecision) -> dict[str, object]:
    """Ce primește browserul: cine vorbește, ce spune, cu ce intenție."""
    instruction = decision.instruction
    # Membrul trebuie să aibă în față materialul etapei: textul (cu analiza
    # scrisă predată la intrare) sau speța citită candidatului.
    if decision.stage == Stage.TEXT and decision.intent != "tranzitie_text":
        instruction += " " + director.text_context_summary()
    if decision.stage == Stage.ETHICS and director.ethics_case and decision.intent != "tranzitie_etica":
        # Președinta a citit-o deja; ceilalți o au doar ca reper.
        instruction += (
            " Speța a fost deja citită candidatului: nu o reciti și nu o rezuma. Pentru reper: "
            + director.case_so_far()
        )
    brief = director.brief(decision)
    character = BY_ID[decision.character_id]
    payload: dict[str, object] = {
        "member_id": decision.character_id,
        "member_name": character.name,
        "member_role": character.role,
        "stage": decision.stage.value,
        "intent": decision.intent,
        "first_line": decision.fallback_question,
        "director_instruction": instruction[:3500],
        "signals": list(decision.signals),
        # Cu îndrumare: membrul își formulează singur întrebarea, iar
        # first_line rămâne rezerva.
        "brief": brief,
        "done": decision.stage in (Stage.DELIBERATION, Stage.DONE),
    }
    if decision.stage == Stage.ETHICS and director.ethics_case:
        payload["ethics_case"] = {"title": director.ethics_case["title"], "text": director.case_so_far()}
    return payload


class InterviewStore:
    """Un director per interviu, în memorie, cu expirare. Thread-safe."""

    def __init__(self, clock=time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._items: dict[str, tuple[float, Director]] = {}

    def _prune(self, now: float) -> None:
        expired = [k for k, (t, _) in self._items.items() if now - t > INTERVIEW_TTL_SECONDS]
        for key in expired:
            del self._items[key]
        while len(self._items) >= MAX_INTERVIEWS:
            oldest = min(self._items, key=lambda k: self._items[k][0])
            del self._items[oldest]

    def start(
        self,
        sheet: dict[str, object] | None = None,
        text_id: str = "",
        written_analysis: str = "",
        prep_overtime_seconds: int = 0,
        seed: int | None = None,
    ) -> tuple[str, dict[str, object]]:
        director = Director(seed=seed)
        director.set_presentation_sheet(sheet or {})
        text_case = _find_text(text_id) if text_id else None
        if text_case is not None:
            director.text_case = text_case
        director.text_notes = str(written_analysis or "")[:4000]
        director.text_prep_done = True
        director.prep_overtime_seconds = max(0, int(prep_overtime_seconds or 0))
        decision = director.opening()  # intrarea în sală: copiile analizei ajung la comisie
        interview_id = uuid.uuid4().hex
        with self._lock:
            now = self._clock()
            self._prune(now)
            self._items[interview_id] = (now, director)
        return interview_id, decision_payload(director, decision)

    def may_improvise(self, interview_id: str, member_id: str) -> bool:
        """Doar membrul care are cuvântul, într-un interviu pornit, cu plafon."""
        with self._lock:
            item = self._items.get(interview_id)
            if item is None or item[1].floor[-1] != member_id:
                return False
            used = getattr(item[1], "improvised", 0)
            if used >= MAX_IMPROVISED:
                return False
            item[1].improvised = used + 1
            return True

    def preview(self, interview_id: str, answer: str) -> dict[str, object] | None:
        """Draft the next question without advancing the floor or its random generator."""
        with self._lock:
            item = self._items.get(interview_id)
            if item is None:
                return None
            director = deepcopy(item[1])
        return decision_payload(director, director.observe_candidate(answer.strip()[:6000]))

    def answer(self, interview_id: str, text: str) -> dict[str, object] | None:
        with self._lock:
            item = self._items.get(interview_id)
            if item is None:
                return None
            director = item[1]
            self._items[interview_id] = (self._clock(), director)
            clean = str(text or "").strip()[:6000]
            decision = director.observe_candidate(clean or "(candidatul nu a răspuns)")
            return decision_payload(director, decision)
