import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from comisia_live.content import (
    ETHICS_CASES,
    TEXTS,
    choose_ethics_case,
    choose_unseen_text,
)


def test_text_bank_size_and_no_dupes():
    assert len(TEXTS) >= 150
    ids = [t["id"] for t in TEXTS]
    assert len(ids) == len(set(ids))
    texts = [str(t["text"]).strip().lower() for t in TEXTS]
    assert len(texts) == len(set(texts))


def test_text_bank_shape_and_kinds():
    kinds = {t["kind"] for t in TEXTS}
    assert {"citat", "proverb", "filosofic", "social"} <= kinds
    for t in TEXTS:
        assert t["title"] and str(t["text"]).strip()
        assert len(t["themes"]) >= 2
        assert len(t["follow_ups"]) == 2
        assert all(len(str(f).strip()) > 20 for f in t["follow_ups"])


def test_ethics_bank_size_no_dupes_twists():
    assert len(ETHICS_CASES) >= 60
    titles = [c["title"] for c in ETHICS_CASES]
    assert len(titles) == len(set(titles))
    bodies = [c["text"].strip().lower() for c in ETHICS_CASES]
    assert len(bodies) == len(set(bodies))
    assert sum("Răsturnare:" in c["text"] for c in ETHICS_CASES) >= 50


def test_draw_excludes_seen():
    rng = random.Random(7)
    seen_texts = tuple(t["id"] for t in TEXTS[:-1])
    assert choose_unseen_text(rng, exclude_ids=seen_texts)["id"] == TEXTS[-1]["id"]
    seen_cases = tuple(c["title"] for c in ETHICS_CASES[:-1])
    assert choose_ethics_case(rng, exclude_titles=seen_cases)["title"] == ETHICS_CASES[-1]["title"]


def test_no_repeat_until_bank_exhausted():
    rng = random.Random(11)
    drawn, seen = [], ()
    for _ in range(len(TEXTS)):
        t = choose_unseen_text(rng, exclude_ids=seen)
        drawn.append(t["id"])
        seen += (t["id"],)
    assert len(set(drawn)) == len(TEXTS)
