from comisia_live.director import Director, Stage


def test_opening_is_president_and_presentation():
    director = Director(seed=7)
    decision = director.opening()
    assert decision.character_id == "presedinte"
    assert decision.stage == Stage.PRESENTATION
    assert "înregistrat audio-video" in decision.fallback_question


def test_stage_progression_reaches_deliberation_then_done():
    director = Director(seed=7)
    director.opening()
    answer = (
        "Am experiență concretă, aleg judecător pentru imparțialitate și responsabilitate, "
        "îmi asum primii ani departe de casă, cu volum mare de dosare și procedură clară. "
        "Teza, argumentul, contraargumentul și concluzia trebuie legate de realitatea socială. "
        "La etică refuz ajutorul informal, mă abțin dacă există conflict de interese, informez "
        "conducerea și consemnez situația, fără să comentez public."
    )
    stages = []
    for _ in range(12):
        decision = director.observe_candidate(answer)
        stages.append(decision.stage)
        if decision.stage == Stage.DELIBERATION:
            break
    assert Stage.TEXT in stages
    assert Stage.ETHICS in stages
    assert stages[-1] == Stage.DELIBERATION
    assert director.finish_deliberation().stage == Stage.DONE


def test_contradiction_triggers_prosecutor():
    director = Director(seed=1)
    director.opening()
    director.observe_candidate("Vreau judecător, pentru că vreau să decid imparțial după probe.")
    decision = director.observe_candidate("De fapt vreau procuror, pentru că vreau să conduc ancheta.")
    assert decision.intent == "contradictie"
    assert decision.character_id == "procuror"


def test_short_cliche_answer_is_pressed():
    director = Director(seed=1)
    director.opening()
    decision = director.observe_candidate("Îmi place dreptatea și sunt corect.")
    assert decision.intent == "aprofundare"
    assert "cliseu" in decision.signals


def test_payload_includes_next_member_for_prewarm():
    director = Director(seed=7)
    decision = director.opening()
    payload = decision.payload()
    assert payload["next_member"]
    assert payload["next_member"] != decision.character_id
