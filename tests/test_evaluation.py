"""Nota trebuie să despartă un răspuns bun de unul slab, nu să numere termeni."""
from comisia_live.grading import grade_transcript

STAGES = ("prezentare", "text", "etica")


def interview(parts, split=False):
    rows = []
    for stage, answers in zip(STAGES, parts):
        for answer in answers:
            rows.append({"role": "agent", "message": "Care este răspunsul dumneavoastră la întrebarea aceasta?", "member_id": "procuror", "stage": stage})
            pieces = answer.split(". ") if split else [answer]
            for piece in pieces:
                rows.append({"role": "user", "message": piece, "stage": stage})
                if split:
                    rows.append({"role": "agent", "message": "Vă ascult.", "member_id": "procuror", "stage": stage})
    return rows


NATURAL = (
    ["Am terminat Dreptul la Cluj și am lucrat trei ani ca asistent judiciar. Am văzut zeci de oameni care plecau fără să înțeleagă de ce au pierdut, iar asta m-a făcut să vreau să fiu judecător și să explic altfel.",
     "Îmi amintesc de un bărbat care citise hotărârea de trei ori. L-am dus la grefier și i-am arătat unde scrie calea de atac. Atunci am înțeles că o soluție corectă, dar neexplicată, e pentru el doar o ușă închisă.",
     "La început mi-ar fi greu. Orașul e mic, sunt multe dosare și toată lumea se cunoaște. Mi-aș face o regulă simplă și aș ține-o: nu discut dosare în afara instanței, nici cu prietenii."],
    ["Textul spune că o regulă fără oameni care o explică rămâne literă moartă. Ideea e că încrederea nu vine din sancțiune, ci din felul în care instanța vorbește cu omul din fața ei.",
     "Punctul slab este că presupune părți egale. Un om fără avocat nu pornește de la același nivel, iar o explicație nu repară asta. Totuși, fără explicație ar pleca și mai nedreptățit.",
     "S-ar putea spune că legea trebuie doar respectată, nu și iubită. În schimb, eu cred că o parte care înțelege hotărârea o și respectă mai ușor, de exemplu atunci când trebuie să plătească."],
    ["Îi opresc din prima propoziție și îi spun că nu pot vorbi despre dosar. Apoi notez în dosar că am fost căutat și îi scriu președintelui instanței, în aceeași zi.",
     "Cer să fie dat altcuiva dosarul, pentru că oricine ne-a văzut împreună s-ar întreba de ce am judecat tot eu. Nu contează că eu știu că sunt corect față de ambele părți.",
     "Aș face la fel pentru oricine, și pentru un prieten. Dacă e nevoie, formulez o cerere de abținere în scris și răspund pentru ea, chiar dacă un coleg se supără."],
)
KEYWORDS = tuple([["teza argument contraargument concluzie experienta concret impartial integritate abtinere confidential rezerva egalitate procedura refuz"] * 4] * 3)
OFFTOPIC = (["Azi am mâncat paste cu sos de roșii și au ieșit foarte bune, data viitoare pun mai mult busuioc."] * 3,
            ["Echipa mea a jucat prost aseară, portarul a greșit de două ori și am pierdut meciul acasă."] * 3,
            ["În weekend merg la munte, dacă nu plouă, și îmi iau bocancii cei noi și un termos cu ceai."] * 3)
VAGUE = (["Îmi place dreptatea.", "Nu știu.", "Depinde."], ["E un text bun.", "Da.", "Cam atât."], ["Aș fi corect.", "Nu știu sigur.", "Depinde."])


def test_good_passes_and_bad_fails_by_a_wide_margin():
    good = grade_transcript(interview(NATURAL))
    assert good["passed"], good["grade"]
    for weak in (KEYWORDS, OFFTOPIC, VAGUE):
        report = grade_transcript(interview(weak))
        assert report["grade"] < 5 and good["grade"] - report["grade"] > 2.5


def test_spoken_fragments_grade_like_whole_answers():
    whole, pieces = grade_transcript(interview(NATURAL)), grade_transcript(interview(NATURAL, split=True))
    assert pieces["candidate_turns"] == whole["candidate_turns"] == 9
    assert abs(whole["grade"] - pieces["grade"]) < .5
    assert {t["stage"] for t in pieces["transcript"]} == set(STAGES)


def test_refusals_are_not_red_flags_and_no_invented_contradictions():
    parts = (["Aleg funcția de judecător, nu funcția de procuror. Nu contează salariul și nici prestigiul, banii nu contează."], NATURAL[1],
             ["Nu accept cadoul și îl returnez. Nu postez nimic despre dosar.", "Refuz să mă uit peste dosar, chiar informal."])
    report = grade_transcript(interview(parts))
    assert not [e for c in report["rationale"] for e in c["evidence"] if e["kind"] == "risk"]


def test_real_red_flag_still_counts():
    report = grade_transcript(interview((NATURAL[0], NATURAL[1], ["Accept cadoul dacă e mic și i-aș da doar un sfat."])))
    assert [e for e in report["rationale"][2]["evidence"] if e["kind"] == "risk"]


def test_unfinished_interview_gets_no_verdict_on_missing_parts():
    report = grade_transcript(interview((NATURAL[0], [], [])))
    assert report["complete"] is False and report["passed"] is False
    assert report["covered"] == {"prezentare": True, "text": False, "etica": False}
    assert not any("etică" in r or "textului" in r for r in report["risks"])
