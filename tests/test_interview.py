from comisia_live.anam import build_session_token_body, dynamic_variables
from comisia_live.config import Settings
from comisia_live.content import TEXTS
from comisia_live.interview import InterviewStore

LONG = (
    "Am lucrat trei ani ca asistent judiciar într-o instanță de fond și am văzut cât contează "
    "o motivare clară pentru omul care pierde, de aceea vreau să devin judecător."
)


def test_start_uses_drawn_text_and_opens_with_president():
    text = TEXTS[5]
    store = InterviewStore()
    interview_id, decision = store.start(
        sheet={"nume": "Ioana Pop"}, text_id=str(text["id"]), written_analysis="Teza: ..."
    )
    assert interview_id
    assert decision["member_id"] == "presedinte"
    assert decision["stage"] == "prezentare"
    assert "Ioana Pop" in decision["first_line"]
    assert "înregistrat" in decision["first_line"]
    assert decision["done"] is False


def test_answer_retry_returns_same_decision_without_advancing():
    store = InterviewStore()
    interview_id, _ = store.start(seed=1)
    decision, advanced = store.answer_once(interview_id, LONG, "answer-1")
    assert advanced
    again, advanced = store.answer_once(interview_id, LONG, "answer-1")
    assert again == decision and not advanced
    assert store.upcoming(interview_id) == decision
    _, advanced = store.answer_once(interview_id, LONG, "answer-2")
    assert advanced


def test_only_current_member_can_speak_the_director_or_generated_line():
    store = InterviewStore()
    interview_id, decision = store.start(seed=2)
    member = decision["member_id"]
    assert store.may_speak(interview_id, member, decision["first_line"])
    assert not store.may_speak(interview_id, member, "O replică arbitrară")
    store.remember_line(interview_id, member, "[pauză] Vă ascult. „De ce considerați importantă independența?”")
    assert store.may_speak(interview_id, member, "De ce considerați importantă independența?")
    assert not store.may_speak(interview_id, "psiholog", "De ce considerați importantă independența?")


def test_full_interview_runs_through_three_parts_to_deliberation():
    text = TEXTS[7]
    store = InterviewStore()
    interview_id, _ = store.start(text_id=str(text["id"]), written_analysis="Analiza mea scrisă.")
    stages, members = [], set()
    ethics_case = None
    for _ in range(30):
        decision = store.answer(interview_id, LONG)
        stages.append(decision["stage"])
        members.add(decision["member_id"])
        if decision.get("ethics_case"):
            ethics_case = decision["ethics_case"]
        if decision["stage"] == "text" and decision["intent"] == "analiza_text":
            # membrii care întreabă din text au textul extras și analiza scrisă
            assert str(text["text"])[:40] in decision["director_instruction"]
            assert "Analiza mea scrisă." in decision["director_instruction"]
        if decision["done"]:
            break
    assert stages[-1] == "deliberare"
    assert "text" in stages and "etica" in stages
    assert ethics_case and ethics_case["text"]
    assert len(members) >= 4


def test_unknown_interview_returns_none():
    assert InterviewStore().answer("nu-exista", "x") is None


def test_preview_preserves_the_floor_and_matches_the_committed_decision():
    store = InterviewStore()
    interview_id, current = store.start(seed=3)
    while not current["done"]:
        preview = store.preview(interview_id, LONG)
        assert store.may_improvise(interview_id, current["member_id"])
        assert store.preview(interview_id, LONG) == preview
        current = store.answer(interview_id, LONG)
        assert current == preview


def test_dynamic_variables_carry_director_line_only_when_given():
    assert dynamic_variables("procuror") == {}
    variables = dynamic_variables("procuror", "", "Ce aparență creați?", "Intenție: etică.")
    assert variables["first_line"] == "Ce aparență creați?"
    assert variables["director_instruction"] == "Intenție: etică."
    assert variables["member_name"] == "Andrei Petrescu"


def test_session_body_passes_first_line_to_elevenlabs(monkeypatch):
    monkeypatch.setenv("COMISIA_ANAM_AVATAR_PROCUROR", "avatar-x")
    monkeypatch.setenv("COMISIA_ELEVEN_AGENT_PROCUROR", "agent-x")
    settings = Settings.from_env()
    body = build_session_token_body(settings, "procuror", "wss://signed", "", "Întrebarea mea?", "Intenție")
    dyn = body["environment"]["elevenLabsAgentSettings"]["dynamicVariables"]
    assert dyn["first_line"] == "Întrebarea mea?"
    assert dyn["director_instruction"] == "Intenție"


def play(seed, answer):
    store = InterviewStore()
    interview_id, decision = store.start(text_id=str(TEXTS[0]["id"]), seed=seed)
    decisions = [decision]
    while not decision["done"]:
        decision = store.answer(interview_id, answer)
        decisions.append(decision)
    return store, interview_id, decisions[:-1]


def test_length_varies_with_the_answers_and_everyone_speaks():
    lengths = {"solid": [], "vag": []}
    for seed in range(60):
        for kind, answer in (("solid", LONG), ("vag", "Îmi place dreptatea.")):
            _, _, asked = play(seed, answer)
            lengths[kind].append(len(asked))
            lines = [d["first_line"] for d in asked]
            speakers = [d["member_id"] for d in asked]
            assert len(set(lines)) == len(lines)
            assert len(set(speakers)) == 5
            assert not any(line.startswith("Prezentați-vă") for line in lines)
    everything = lengths["solid"] + lengths["vag"]
    assert 8 <= min(everything) and max(everything) <= 14
    assert len(set(everything)) > 3
    assert sum(lengths["vag"]) > sum(lengths["solid"]) + 60


def test_members_improvise_but_transitions_are_scripted():
    store, interview_id, asked = play(3, LONG)
    for decision in asked:
        scripted = decision["intent"] in ("deschidere_formala", "tranzitie_text", "tranzitie_etica", "rasturnare")
        assert bool(decision["brief"]) != scripted


def test_only_the_member_with_the_floor_may_improvise():
    store = InterviewStore()
    interview_id, _ = store.start(seed=1)
    decision = store.answer(interview_id, LONG)
    other = "procuror" if decision["member_id"] != "procuror" else "psiholog"
    assert store.may_improvise(interview_id, decision["member_id"])
    assert not store.may_improvise(interview_id, other)
    assert not store.may_improvise("nu-exista", "procuror")
    assert not all(store.may_improvise(interview_id, decision["member_id"]) for _ in range(200))
