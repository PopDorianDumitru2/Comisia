"""Componența reală a comisiei (Legea 303/2022): 5 membri."""
from comisia_live.characters import BY_ID, CHARACTERS
from comisia_live.director import Director


def test_five_members_real_composition():
    assert len(CHARACTERS) == 5
    assert [c.name for c in CHARACTERS] == [
        "Ana Enache",
        "Mara Ionescu",
        "Elena Vasilescu",
        "Andrei Petrescu",
        "Victor Stan",
    ]
    roles = [c.role for c in CHARACTERS]
    assert roles[0] == "Psiholog"
    assert roles[1] == "Judecător"
    assert roles[2] == "Judecător, președinta comisiei"  # președinta e judecător
    assert roles[3] == "Procuror"
    assert roles[4] == "Profesor universitar"
    # doi judecători în total, niciun membru în plus
    assert sum("Judecător" in r for r in roles) == 2


def test_seats_and_pans():
    assert [c.seat for c in CHARACTERS] == [0, 1, 2, 3, 4]
    pans = [c.pan for c in CHARACTERS]
    assert pans == sorted(pans)
    assert BY_ID["presedinte"].seat == 2  # președinta la centru
    assert BY_ID["presedinte"].pan == 0


def test_director_only_picks_existing_members():
    director = Director(seed=3)
    answers = [
        "Vreau să devin magistrat pentru că îmi place dreptul și vreau stabilitate.",
        "Am terminat facultatea și am făcut stagiu la un cabinet de avocatură.",
        "De fapt nu mă interesează banii deloc, dar salariul mic m-ar deranja mult.",
        "Textul vorbește despre adevăr și despre curajul de a-l spune în public.",
        "Contraargumentul e că adevărul fără procedură poate produce nedreptate.",
        "Concluzia mea e că magistratul trebuie să fie independent și rezervat.",
        "Aș refuza avantajul, m-aș abține și aș consemna totul procedural.",
        "Aș informa conducerea instanței și nu aș discuta cauza cu nimeni.",
        "Măsura concretă: refuz, abținere, informare, comunicare oficială.",
        "Nu aș accepta nimic și aș păstra aparența de imparțialitate.",
    ]
    for answer in answers:
        decision = director.observe_candidate(answer)
        assert decision.character_id in BY_ID
        assert decision.next_member_id in BY_ID
