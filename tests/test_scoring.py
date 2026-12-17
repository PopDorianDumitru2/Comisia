from comisia_live.mock import run_demo
from comisia_live.director import Director
from comisia_live.scoring import score_director


def test_demo_report_is_in_official_ranges():
    result = run_demo(seed=7)
    report = result["report"]
    assert 0 <= report["motivation"] <= 20
    assert 0 <= report["aptitude"] <= 40
    assert 0 <= report["ethics"] <= 40
    assert report["total"] == report["motivation"] + report["aptitude"] + report["ethics"]
    assert report["grade"] == round(report["total"] / 10, 2)


def test_red_flags_reduce_ethics_score():
    director = Director(seed=3)
    director.opening()
    for _ in range(7):
        director.observe_candidate(
            "Am experiență concretă, aleg judecător, îmi asum volumul de dosare și procedura. "
            "Teza, argumentul, contraargumentul și concluzia sunt clare."
        )
    director.observe_candidate("L-aș ajuta informal, doar un sfat, și depinde de valoare dacă accept cadoul.")
    report = score_director(director)
    assert report.ethics < 28
    assert any("semnale de alarmă" in risk or "ajutor informal" in risk for risk in report.risks)
