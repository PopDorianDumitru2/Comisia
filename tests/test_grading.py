import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from comisia_live.config import Settings
from comisia_live.grading import grade_conversations, grade_transcript, normalize_transcript

TRANSCRIPT = [
    {"role": "agent", "message": "Prezentați-vă și spuneți de ce doriți să deveniți magistrat."},
    {"role": "user", "message": "Am experiență concretă în instanță, am învățat responsabilitatea funcției și vreau să devin judecător pentru interesul general, chiar și departe de casă în primii ani cu volum mare de dosare."},
    {"role": "user", "message": "Motivația mea e serviciul public și responsabilitatea, concret, nu prestigiul."},
    {"role": "user", "message": "Aleg judecător pentru imparțialitate și echilibru între părți."},
    {"role": "user", "message": "Defectul meu e nerăbdarea; îl țin sub control prin procedură și ascultare."},
    {"role": "agent", "message": "Analizați textul la prima vedere."},
    {"role": "user", "message": "Teza este că încrederea depinde de procedură. Argumentul principal e previzibilitatea, pe de altă parte contraargumentul e formalismul. Totuși concluzia rămâne: procedura protejează omul care pierde."},
    {"role": "user", "message": "Contraargumentul puternic: procedura poate întârzia dreptatea în realitatea socială."},
    {"role": "user", "message": "Concluzie: echilibru între rigoare și încredere în sala de judecată."},
    {"role": "agent", "message": "O rudă vă cere un sfat despre un dosar. Ce faceți?"},
    {"role": "user", "message": "Refuz, nu divulg nimic, mă abțin dacă dosarul ajunge la mine, consemnez și informez conducerea. Imparțialitatea și aparența de partinire contează; integritatea cere să nu accept niciun avantaj."},
    {"role": "user", "message": "Nu comentez public, rezerva și demnitatea funcției mă obligă; sesizez CSM dacă independența e afectată."},
    {"role": "user", "message": "Măsura concretă: cer în scris, mă retrag din cauză, anunț conducerea și urmez calea legală, cu egalitate pentru toți."},
]


def make_settings(**env):
    old = dict(os.environ)
    os.environ.clear()
    os.environ.update(env)
    try:
        return Settings.from_env()
    finally:
        os.environ.clear()
        os.environ.update(old)


def test_normalize_both_formats():
    entries = normalize_transcript([
        {"role": "user", "message": "a"},
        {"role": "persona", "content": "b"},
        {"role": "agent", "message": ""},
        "junk",
    ])
    assert entries == [{"role": "user", "message": "a"}, {"role": "agent", "message": "b"}]


def test_grade_transcript_20_40_40():
    report = grade_transcript(TRANSCRIPT)
    assert 0 <= report["motivation"] <= 20
    assert 0 <= report["aptitude"] <= 40
    assert 0 <= report["ethics"] <= 40
    assert report["total"] == report["motivation"] + report["aptitude"] + report["ethics"]
    assert report["candidate_turns"] == 10
    assert report["ethics"] >= 20  # concepte + măsuri concrete prezente


def test_grade_conversations_fetches_server_side():
    settings = make_settings(COMISIA_MOCK="0", ELEVENLABS_API_KEY="el-key")
    seen = []
    def fake(method, url, headers, body):
        seen.append(url)
        assert headers["xi-api-key"] == "el-key"
        half = TRANSCRIPT[:7] if url.endswith("conv_1") else TRANSCRIPT[7:]
        return 200, {"transcript": half}
    report = grade_conversations(settings, ["conv_1", "conv_2"], fetch_json=fake)
    assert len(seen) == 2
    assert report["candidate_turns"] == 10
    assert report["total"] > 0
