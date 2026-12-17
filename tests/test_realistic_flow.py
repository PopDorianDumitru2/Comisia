from comisia_live.content import (
    REALISTIC_TIMING, ethics_case_context, formal_opening,
    presentation_sheet_context,
)
from comisia_live.director import Director, Stage

ANSWER = ("Experiență concretă, aleg judecător pentru imparțialitate, îmi asum primii ani "
          "departe de casă, teză argument contraargument concluzie, refuz ajutorul informal, "
          "mă abțin la conflict de interese și consemnez, fără comentarii publice.")

def test_formal_opening_announces_recording_structure_no_feedback():
    text = formal_opening("Ana Pop")
    assert "înregistrat audio-video" in text
    assert "trei părți" in text and "nu veți primi feedback" in text
    assert "Ana Pop" in text

def test_sheet_context_and_opening_uses_name():
    d = Director(seed=3)
    d.set_presentation_sheet({"nume": "Ana Pop", "functie": "judecător"})
    assert "FIȘA DE PREZENTARE" in d.sheet_context()
    opening = d.opening()
    assert opening.intent == "deschidere_formala"
    assert "Ana Pop" in opening.fallback_question
    assert presentation_sheet_context({}) == ""

def test_ethics_case_not_known_before_stage():
    d = Director(seed=3)
    assert d.ethics_case is None
    d.opening()
    stages = []
    for _ in range(12):
        dec = d.observe_candidate(ANSWER)
        stages.append(dec.stage)
        if dec.stage == Stage.DELIBERATION:
            break
    assert stages.index(Stage.TEXT) < stages.index(Stage.ETHICS) < stages.index(Stage.DELIBERATION)
    assert d.ethics_case is not None
    assert "nu se dau note" in ethics_case_context(d.ethics_case)

def test_deliberation_before_report_no_feedback():
    d = Director(seed=3); d.opening()
    dec = None
    for _ in range(12):
        dec = d.observe_candidate(ANSWER)
        if dec.stage == Stage.DELIBERATION: break
    assert "deliberare" in dec.fallback_question.lower()
    wait = d.observe_candidate("Ce notă am?")
    assert wait.intent == "asteptare_deliberare"
    assert d.finish_deliberation().stage == Stage.DONE

def test_realistic_timing_defaults():
    assert REALISTIC_TIMING["text_prep_seconds"] == 1800
    assert REALISTIC_TIMING["deliberation_seconds"] == 120

def test_official_order_prep_queue_entry_presentation_text_ethics():
    d = Director(seed=3)
    assert d.stage == Stage.PREP  # sala de așteptare, înainte de intrare
    d.start_text_prep()
    wait = d.observe_candidate("Bună ziua?")
    assert wait.intent == "asteptare_pregatire"  # comisia nu vorbește înainte de intrare
    joined = d.join_entry_queue("teza contraargument concluzie")
    assert joined["admitted"] is False and not d.entered_room
    opening = d.enter_room()
    assert opening.intent == "deschidere_formala" and d.stage == Stage.PRESENTATION
    stages = []
    for _ in range(12):
        dec = d.observe_candidate(ANSWER)
        stages.append(dec.stage)
        if dec.stage == Stage.DELIBERATION:
            break
    assert stages.index(Stage.TEXT) < stages.index(Stage.ETHICS) < stages.index(Stage.DELIBERATION)

def test_grade_is_mean_of_five_member_grades():
    from comisia_live.scoring import member_grades, score_director
    grades = member_grades(14, 28, 28)
    assert len(grades) == 5
    d = Director(seed=3); d.enter_room(notes="teza contraargument")
    for _ in range(10):
        if d.observe_candidate(ANSWER).stage == Stage.DELIBERATION:
            break
    report = score_director(d)
    assert len(report.member_grades) == 5
    expected = int(sum(report.member_grades.values()) / 5 * 100) / 100
    assert report.grade == expected  # media celor cinci, fără rotunjire
    assert report.passed == (report.grade >= 7)
