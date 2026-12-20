import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from comisia_live.evaluator import apply_evaluation, ask_evaluator, case_file
from comisia_live.grading import grade_transcript
from comisia_live.interview import MAX_EVALUATIONS, InterviewStore

MEMBERS = ("psiholog", "judecator-civil", "presedinte", "procuror", "profesor")
TRANSCRIPT = [
    {"role": "agent", "message": "Cine sunteți?", "member_id": "presedinte", "stage": "prezentare"},
    {"role": "user", "message": "Sunt grefieră și am văzut un om care nu a înțeles hotărârea.", "stage": "prezentare"},
    {"role": "agent", "message": "Susțineți analiza, vă rog, acum, pe larg.", "member_id": "presedinte", "stage": "text"},
    {"role": "user", "message": "Textul greșește când confundă explicația cu soluția.", "stage": "text"},
    {"role": "agent", "message": "Colegul vine băut. Ce faceți?", "member_id": "procuror", "stage": "etica"},
    {"role": "user", "message": "Opresc ședința și anunț conducerea în scris.", "stage": "etica"},
]


def answer(**changes):
    data = {
        "motivatie": {"rezumat": "Concret.", "dovezi": [
            {"raspuns": 1, "fel": "plus", "citat": "am văzut un om care nu a înțeles", "observatie": "Trăit."},
            {"raspuns": 1, "fel": "plus", "citat": "am salvat lumea întreagă", "observatie": "Inventat."}]},
        "aptitudini": {"rezumat": "Bun.", "dovezi": []},
        "etica": {"rezumat": "Ferm.", "dovezi": [
            {"raspuns": 1, "fel": "risc", "citat": "Anunț conducerea, în scris", "observatie": "Număr greșit, citat real."}]},
        "text": {"structura": 7, "gandire_critica": 8, "realitate_sociala": 6, "observatii": ["Bine."]},
        "membri": {m: {"motivatie": 15, "aptitudini": 30, "etica": 32, "motivare": "Convingător."} for m in MEMBERS},
        "puncte_tari": ["a"], "riscuri": [], "exercitii": ["b"],
    }
    return json.dumps(data | changes, ensure_ascii=False)


def test_grade_is_the_mean_of_members_and_only_real_quotes_survive():
    report = apply_evaluation(grade_transcript(TRANSCRIPT), "```json\n" + answer() + "\n```")
    assert report["evaluator"] == "ai" and report["grade"] == 7.7 and report["passed"]
    assert (report["motivation"], report["aptitude"], report["ethics"], report["total"]) == (15, 30, 32, 77)
    motivation, _, ethics = report["rationale"]
    assert [e["quote"] for e in motivation["evidence"]] == ["am văzut un om care nu a înțeles"]
    assert ethics["evidence"][0]["candidate_turn"] == 3  # mutat la răspunsul unde chiar apare
    assert report["members"][0]["comment"] == "Convingător."


def test_unheld_part_scores_zero_and_never_passes():
    report = apply_evaluation(grade_transcript(TRANSCRIPT[:4]), answer())
    assert report["ethics"] == 0 and not report["complete"] and not report["passed"]


@pytest.mark.parametrize("raw", [
    "", "Nu pot evalua.", "{", "[1]",
    answer(membri={m: {"motivatie": 99, "aptitudini": 30, "etica": 30} for m in MEMBERS}),
    answer(membri={"psiholog": {"motivatie": 10, "aptitudini": 30, "etica": 30}}),
    answer(text={"structura": "bun"}),
])
def test_unusable_answers_are_refused(raw):
    with pytest.raises(ValueError):
        apply_evaluation(grade_transcript(TRANSCRIPT), raw)


def test_case_file_numbers_answers_and_marks_missing_parts():
    text = case_file(grade_transcript(TRANSCRIPT[:4])["transcript"], written="Teza mea")
    assert "CANDIDAT, răspunsul 2: Textul greșește" in text and "Teza mea" in text
    assert "„etica” (criteriul etica): NESUSȚINUTĂ" in text


def test_evaluations_are_capped_per_interview():
    store = InterviewStore()
    interview_id, _ = store.start(written_analysis="Teza mea", seed=1)
    assert store.evaluation_material(interview_id)["written"] == "Teza mea"
    assert [bool(store.evaluation_material(interview_id)) for _ in range(MAX_EVALUATIONS)][-1] is False
    assert store.evaluation_material("necunoscut") is None


def test_ask_evaluator_reads_the_model_answer():
    import io
    sent = {}

    def opener(request, timeout):
        sent.update(json.loads(request.data), auth=request.get_header("Authorization"))
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": sent["reply"]}}]}).encode())

    sent["reply"] = answer()
    assert ask_evaluator("k", "meta/muse-ember-1.1", "dosar", opener=opener) == answer()
    assert sent["auth"] == "Bearer k" and sent["model"] == "meta/muse-ember-1.1" and sent["messages"][1]["content"] == "dosar"
    sent["reply"] = "nu pot"
    with pytest.raises(ValueError):
        ask_evaluator("k", "m", "dosar", opener=opener)
