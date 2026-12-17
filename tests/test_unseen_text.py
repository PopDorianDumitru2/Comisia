import random

from comisia_live.content import (
    TEXT_ANALYSIS_CRITERIA,
    TEXTS,
    choose_unseen_text,
    unseen_text_context,
)
from comisia_live.director import Director, Stage
from comisia_live.grading import grade_transcript
from comisia_live.scoring import analyze_text_analysis


def test_bank_has_kinds_themes_and_follow_ups():
    assert len(TEXTS) >= 10
    kinds = {t["kind"] for t in TEXTS}
    assert {"citat", "proverb", "filosofic", "social"} <= kinds
    for case in TEXTS:
        assert case["id"] and case["title"] and case["text"]
        assert case["themes"] and len(case["follow_ups"]) >= 2
    assert [c["id"] for c in TEXT_ANALYSIS_CRITERIA] == [
        "structura", "gandire_critica", "realitate_sociala",
    ]


def test_random_selection_avoids_excluded():
    rng = random.Random(3)
    first = choose_unseen_text(rng)
    second = choose_unseen_text(rng, exclude_ids=(first["id"],))
    assert second["id"] != first["id"]


def test_prep_then_oral_flow_and_context():
    # Flux oficial: pregătire în sala de așteptare (fără gate), coadă la
    # decizia candidatului, intrare cu copiile analizei scrise la comisie.
    director = Director(seed=7)
    prep = director.start_text_prep()
    assert prep["prep_seconds"] == 1800  # limita oficială: 30 de minute
    assert prep["phase"] == "waiting_room" and prep["gate_required"] is False
    assert prep["text"]["text"] == director.text_case["text"]
    assert director.stage == Stage.PREP and not director.entered_room
    # Înainte de intrare, analiza scrisă NU e în contextul comisiei.
    director.text_notes = "Teza: procedura. Contraargument: formalism."
    assert "formalism" not in director.text_context_summary()
    joined = director.join_entry_queue(
        "Teza: procedura. Contraargument: formalism.", overtime_seconds=125)
    assert joined["admitted"] is False  # coadă != admitere, niciodată automat
    assert joined["prep_overtime_seconds"] == 125
    assert not director.entered_room
    assert "formalism" not in director.text_context_summary()
    decision = director.enter_room()
    assert decision.intent == "deschidere_formala"
    assert director.stage == Stage.PRESENTATION and director.entered_room
    context = director.text_context_summary()
    assert director.text_case["text"] in context
    assert "formalism" in context  # copiile analizei, predate la intrare
    assert "ANALIZA SCRISĂ" in context
    assert "prezinte oral analiza" in context


def test_prep_seconds_clamped():
    director = Director(seed=1)
    assert director.start_text_prep(10)["prep_seconds"] == 30
    assert director.start_text_prep(99999)["prep_seconds"] == 3600


def test_text_analysis_grading_criteria():
    strong = analyze_text_analysis(
        "Teza textului este clară. Argumentul principal ține de încredere. "
        "Totuși, limita lui e formalismul; contraargumentul cel mai puternic "
        "privește celeritatea. În concluzie, pentru omul care pierde în sala "
        "de judecată, realitatea socială și exemplul concret contează.",
        notes="teza contraargument concluzie",
    )
    assert strong["structure"] >= 6
    assert strong["critical_thinking"] >= 6
    assert strong["social_reality"] >= 6
    assert strong["total"] == (
        strong["structure"] + strong["critical_thinking"] + strong["social_reality"]
    )
    empty = analyze_text_analysis("")
    assert empty["total"] == 0 and empty["feedback"]


def test_report_includes_text_analysis():
    transcript = [
        {"role": "agent", "message": "Prezentați-vă."},
        {"role": "user", "message": "Aleg judecător, experiență concretă, volum de dosare."},
    ] * 6
    report = grade_transcript(transcript, text_notes="teza contraargument")
    assert "text_analysis" in report
    assert report["text_analysis"]["max"] == 30


def test_context_helper_notes_only_after_entry():
    case = TEXTS[0]
    before = unseen_text_context(case, written_analysis="teza mea secreta", entered=False)
    assert case["text"] in before
    assert "teza mea secreta" not in before  # înainte de intrare: nu e la comisie
    after = unseen_text_context(case, written_analysis="teza mea secreta", entered=True)
    assert "teza mea secreta" in after  # copiile predate la intrare
    assert "ANALIZA SCRISĂ" in after
