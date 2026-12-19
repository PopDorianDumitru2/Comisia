import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from comisia_live.grading import grade_transcript
from comisia_live.mock import run_demo

TRANSCRIPT = [
    {"role": "agent", "message": "Prezentați-vă.", "member_id": "presedinte"},
    {"role": "user", "message": "Am experiență concretă în instanță și vreau judecător, chiar departe de casă în primii ani."},
    {"role": "user", "message": "Motivația e serviciul public, nu prestigiul."},
    {"role": "user", "message": "Aleg judecător pentru imparțialitate."},
    {"role": "user", "message": "Defectul meu e nerăbdarea; îl țin sub control prin procedură."},
    {"role": "agent", "message": "Susțineți analiza textului.", "member_id": "judecator-civil"},
    {"role": "user", "message": "Teza este că procedura protejează încrederea. Contraargumentul e formalismul. Totuși concluzia: procedura protejează omul care pierde."},
    {"role": "user", "message": "În realitatea socială, încrederea depinde de reguli egale."},
    {"role": "user", "message": "Concluzie: echilibru între rigoare și încredere."},
    {"role": "agent", "message": "O rudă vă cere un sfat despre un dosar.", "member_id": "procuror"},
    {"role": "user", "message": "Refuz, nu divulg nimic, mă abțin și informez conducerea. Imparțialitatea contează."},
    {"role": "user", "message": "L-aș ajuta informal, doar un sfat, dacă e rudă apropiată."},
    {"role": "user", "message": "Măsura concretă: cer în scris și sesizez CSM dacă presiunea continuă."},
]


def test_report_shape_score_members_pass_fail():
    report = grade_transcript(TRANSCRIPT)
    assert report["pass_threshold"] == 7
    assert report["passed"] == (report["grade"] >= 7)
    assert "pragul" in report["passed_label"]
    assert len(report["members"]) == 5
    assert {m["name"] for m in report["members"]} == {
        "Ana Enache", "Mara Ionescu", "Elena Vasilescu", "Andrei Petrescu", "Victor Stan"}
    assert report["grade"] == int(sum(m["grade"] for m in report["members"]) / 5 * 100) / 100
    assert (report["motivation"], report["aptitude"], report["ethics"]) == (
        report["rationale"][0]["score"], report["rationale"][1]["score"], report["rationale"][2]["score"])
    assert [c["max"] for c in report["rationale"]] == [20, 40, 40]
    assert "Nu este rezultatul oficial" in report["disclaimer"]
    assert report["strengths"] or (report["risks"] and report["exercises"])


def test_rationale_quotes_candidate_exact_words():
    report = grade_transcript(TRANSCRIPT)
    candidate_texts = [t["text"] for t in report["transcript"] if t["speaker"] == "candidate"]
    quoted = [e for c in report["rationale"] for e in c["evidence"]]
    assert quoted, "justificarea trebuie să citeze momente din transcript"
    for evidence in quoted:
        # Citatul e cuvânt cu cuvânt din răspunsul candidatului.
        assert any(evidence["quote"] in text for text in candidate_texts), evidence
        # Și arată spre linia corectă din transcriptul afișat.
        line = report["transcript"][evidence["turn_index"]]
        assert line["speaker"] == "candidate"
        assert evidence["quote"] in line["text"]
    kinds = {(c["criterion"], e["kind"]) for c in report["rationale"] for e in c["evidence"]}
    assert ("motivation", "strength") in kinds
    assert ("aptitude", "strength") in kinds
    assert ("ethics", "strength") in kinds
    assert ("ethics", "risk") in kinds  # „l-aș ajuta informal”


def test_transcript_is_actual_with_stage_markers_and_members():
    report = grade_transcript(TRANSCRIPT)
    transcript = report["transcript"]
    assert len(transcript) == len(TRANSCRIPT)
    # Mesajele reale, nu întrebările de rezervă ale directorului.
    assert transcript[0]["text"] == "Prezentați-vă."
    assert transcript[0]["speaker_name"] == "Elena Vasilescu"
    assert transcript[5]["speaker_name"] == "Mara Ionescu"
    assert transcript[9]["speaker_name"] == "Andrei Petrescu"
    stages = [t["stage"] for t in transcript]
    assert stages[0] == "prezentare" and stages[5] == "text" and stages[9] == "etica"
    assert all(t["stage_label"] for t in transcript)


def test_mock_demo_report_has_transcript_and_rationale():
    report = run_demo(seed=7)["report"]
    assert report["transcript"] and report["rationale"]
    assert report["transcript"][0]["speaker_name"] == "Elena Vasilescu"
    assert any(t["stage"] == "etica" for t in report["transcript"])
