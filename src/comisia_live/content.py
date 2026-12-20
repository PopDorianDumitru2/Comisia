from __future__ import annotations

from .content_bank import ETHICS_EXTRA, TEXTS_EXTRA
from .content_bank2 import ETHICS_EXTRA2, TEXTS_EXTRA2

LEGAL_KEYTERMS: tuple[str, ...] = (
    "Institutul Național al Magistraturii",
    "auditor de justiție",
    "magistrat",
    "judecător",
    "procuror",
    "independența justiției",
    "imparțialitate",
    "integritate",
    "responsabilitate",
    "abținere",
    "recuzare",
    "incompatibilitate",
    "conflict de interese",
    "confidențialitate",
    "rezervă",
    "demnitatea funcției",
    "Consiliul Superior al Magistraturii",
    "Inspecția Judiciară",
    "Codul deontologic",
    "Legea 303",
    "statul de drept",
    "supremația legii",
    "drepturi fundamentale",
    "aparența de părtinire",
    "interes general",
    "control ierarhic",
)

PRESENTATION_QUESTIONS: tuple[str, ...] = (
    "Prezentați-vă prin experiența dumneavoastră personală și profesională și spuneți-ne de ce doriți să deveniți magistrat.",
    "De ce magistratura și nu avocatura, notariatul sau funcția de consilier juridic?",
    "De ce judecător și nu procuror? Sau, dacă ați ales procuror, ce vă atrage concret la această funcție?",
    "Ce experiență personală v-a format judecata și cum se va vedea asta în sala de judecată?",
    "Cum vă imaginați primii ani într-o instanță sau într-un parchet mic, departe de casă, cu volum mare de muncă?",
    "Ce defect personal ar putea să vă afecteze ca magistrat și ce faceți concret ca să-l țineți sub control?",
    "Ce înseamnă pentru dumneavoastră independența, dincolo de definiția din cărți?",
    "Dacă salariul și prestigiul ar dispărea din ecuație, ce ar rămâne din motivația dumneavoastră?",
)

# Bancă de texte la prima vedere: originale, scrise pentru antrenament
# (nu subiecte reale INM). Tipuri ca în probă: citat, proverb, text
# filosofic, text social. Fiecare are teme + unghiuri de follow-up pentru
# comisie, ca întrebările orale să pornească din text, nu generic.
TEXTS: tuple[dict[str, object], ...] = (
    {
        "id": "adevar-procedura", "kind": "filosofic", "title": "Adevăr și procedură",
        "themes": ("procedură", "încredere", "putere"),
        "text": (
            "Justiția nu promite adevărul absolut. Ea promite o procedură prin care adevărul poate fi "
            "căutat fără ca puterea să decidă dinainte cine are dreptate. Când procedura este tratată ca "
            "un obstacol, primul lucru care dispare nu este eficiența, ci încrederea celui care pierde."
        ),
        "follow_ups": (
            "Unde se rupe argumentul textului: există situații în care procedura însăși produce nedreptate?",
            "Ce înseamnă concret încrederea celui care pierde, într-o sală de judecată reală?",
        ),
    },
    {
        "id": "autoritate-indoiala", "kind": "filosofic", "title": "Autoritate și îndoială",
        "themes": ("autoritate", "eroare", "motivarea hotărârii"),
        "text": (
            "Autoritatea unui magistrat nu vine din certitudinea că nu greșește niciodată. Vine din "
            "disciplina de a-și supune propria convingere probelor, contradictorialității și motivării. "
            "Îndoiala bine administrată nu slăbește decizia; o face demnă de încredere."
        ),
        "follow_ups": (
            "Cum deosebiți îndoiala utilă de indecizia care paralizează un complet?",
            "Ce faceți când, după pronunțare, îndoiala se dovedește întemeiată?",
        ),
    },
    {
        "id": "tehnologie-judecata", "kind": "social", "title": "Tehnologie și judecată",
        "themes": ("inteligență artificială", "responsabilitate", "încredere publică"),
        "text": (
            "Un algoritm poate ordona dosare, poate găsi tipare și poate scrie un text coerent. Nu poate "
            "însă răspunde pentru o decizie. În justiție, întrebarea decisivă nu este doar cine a produs "
            "răspunsul, ci cine își asumă consecințele lui în fața oamenilor."
        ),
        "follow_ups": (
            "Unde ați trage granița: ce poate face un algoritm în dosarul dumneavoastră și ce nu?",
            "Dacă algoritmul greșește și dumneavoastră semnați, cine răspunde moral și cine juridic?",
        ),
    },
    {
        "id": "presa-proces", "kind": "social", "title": "Presă și proces echitabil",
        "themes": ("presă", "prezumția de nevinovăție", "transparență"),
        "text": (
            "Publicul are dreptul să știe cum funcționează justiția, dar nu are dreptul la verdict înainte "
            "de proces. Între transparență și spectacol există o graniță fragilă: prima întărește "
            "instituțiile, al doilea le obligă să joace pentru aplauze."
        ),
        "follow_ups": (
            "Cine păzește granița dintre transparență și spectacol: judecătorul, presa sau publicul?",
            "Cum reacționați când verdictul presei e deja dat, iar probele spun altceva?",
        ),
    },
    {
        "id": "egalitate-sala", "kind": "social", "title": "Egalitate în sală",
        "themes": ("egalitate", "acces la justiție", "vulnerabilitate"),
        "text": (
            "Egalitatea în fața legii nu înseamnă că toți oamenii intră în sală cu aceeași voce. Unii au "
            "avocați buni, alții au doar emoția și un dosar sub braț. Judecătorul nu echilibrează "
            "rezultatul, dar trebuie să vegheze ca procedura să nu devină un privilegiu al celor puternici."
        ),
        "follow_ups": (
            "Unde se termină veghea judecătorului și unde începe părtinirea față de partea slabă?",
            "Dați un exemplu concret de măsură procedurală care ajută fără să schimbe rezultatul.",
        ),
    },
    {
        "id": "proverb-dreptate-graba", "kind": "proverb", "title": "Graba strică treaba",
        "themes": ("celeritate", "termene", "calitatea deciziei"),
        "text": "„Graba strică treaba.”",
        "follow_ups": (
            "Cum se împacă proverbul cu dreptul la judecarea cauzei într-un termen rezonabil?",
            "Când e graba o virtute în justiție și când devine un viciu?",
        ),
    },
    {
        "id": "proverb-adevar-apa", "kind": "proverb", "title": "Adevărul iese la apă",
        "themes": ("adevăr", "probe", "timp"),
        "text": "„Adevărul iese la suprafață ca uleiul deasupra apei.”",
        "follow_ups": (
            "E adevărat în sala de judecată, sau adevărul procesual depinde de cine îl probează?",
            "Ce faceți când știți că adevărul e undeva, dar probele nu ajung la el?",
        ),
    },
    {
        "id": "citat-lege-mai-presus", "kind": "citat", "title": "Legea deasupra tuturor",
        "themes": ("supremația legii", "putere", "excepții"),
        "text": (
            "„O societate în care legea se aplică tuturor, mai puțin celor puternici, nu are lege. "
            "Are doar un instrument de disciplină pentru cei slabi.”"
        ),
        "follow_ups": (
            "Cum arată, concret, aplicarea legii celor puternici fără spectacol și fără teamă?",
            "Există excepții legitime de la aplicarea egală a legii? Dați una și apărați-o.",
        ),
    },
    {
        "id": "citat-tacere", "kind": "citat", "title": "Tăcerea magistratului",
        "themes": ("rezervă", "comunicare publică", "demnitatea funcției"),
        "text": (
            "„Magistratul vorbește prin hotărârile sale. Când simte nevoia să se explice în public, "
            "de obicei hotărârea nu a fost suficient de clară sau orgoliul a fost mai mare decât funcția.”"
        ),
        "follow_ups": (
            "E tăcerea întotdeauna demnitate, sau uneori e lașitate instituțională?",
            "Când ar trebui justiția să vorbească public și prin vocea cui?",
        ),
    },
    {
        "id": "social-incredere", "kind": "social", "title": "Încrederea care se măsoară",
        "themes": ("încredere publică", "statistici", "legitimitate"),
        "text": (
            "Încrederea în justiție nu se câștigă prin campanii de imagine, ci prin mii de experiențe "
            "mărunte: un termen respectat, o motivare înțeleasă, un funcționar care nu ridică din umeri. "
            "Instituțiile pierd încrederea în gesturi mari, dar o recâștigă numai în detalii."
        ),
        "follow_ups": (
            "Ce detaliu mărunt, aflat în puterea unui singur judecător, schimbă experiența justițiabilului?",
            "Poate fi încrederea un criteriu de evaluare a unui magistrat? Cum, fără populism?",
        ),
    },
    {
        "id": "filosofic-constiinta", "kind": "filosofic", "title": "Conștiință și normă",
        "themes": ("conștiință", "legalitate", "dilemă morală"),
        "text": (
            "Există momente în care norma spune una, iar conștiința spune alta. Magistratul nu are "
            "privilegiul de a-și urma întotdeauna conștiința, dar nici scuza de a nu o asculta niciodată. "
            "Între cele două se află, de fapt, întreaga greutate a funcției."
        ),
        "follow_ups": (
            "Dați un exemplu în care ați aplica norma împotriva conștiinței. Și unul invers.",
            "Ce mecanisme instituționale există tocmai pentru această tensiune?",
        ),
    },
    {
        "id": "social-generatii", "kind": "social", "title": "Două Românii în aceeași sală",
        "themes": ("realitate socială", "generații", "comunicare"),
        "text": (
            "În aceeași sală de judecată intră, în aceeași zi, un pensionar care își caută dreptatea "
            "de o viață și un tânăr care își filmează nemulțumirea pentru rețelele sociale. "
            "Judecătorul trebuie să fie inteligibil pentru amândoi, fără să devină nici funcționar "
            "al trecutului, nici influencer al prezentului."
        ),
        "follow_ups": (
            "Ce înseamnă concret să fiți inteligibil pentru amândoi, în limbaj și în procedură?",
            "Unde e riscul mai mare pentru justiție: în învechire sau în goana după imagine?",
        ),
    },
)

TEXTS = TEXTS + TEXTS_EXTRA + TEXTS_EXTRA2  # bancă extinsă: 160 de texte

# Criterii de notare a analizei orale (parte din aptitudini /40):
# structură, gândire critică, legătură cu realitatea socială.
TEXT_ANALYSIS_CRITERIA: tuple[dict[str, str], ...] = (
    {
        "id": "structura",
        "label": "Structură",
        "description": "Teză clară, argumente ordonate, concluzie; prezentare coerentă în timp util.",
    },
    {
        "id": "gandire_critica",
        "label": "Gândire critică",
        "description": "Contraargument, limite ale textului, nuanțe; nu doar parafrazare sau acord total.",
    },
    {
        "id": "realitate_sociala",
        "label": "Realitate socială",
        "description": "Legătură concretă cu societatea și cu profesia de magistrat, exemple reale.",
    },
)


def choose_unseen_text(rng, exclude_ids: tuple[str, ...] = ()) -> dict[str, object]:
    """Alege aleatoriu un text din bancă, evitând id-urile deja folosite."""
    pool = [t for t in TEXTS if t["id"] not in exclude_ids] or list(TEXTS)
    return rng.choice(pool)


def unseen_text_context(
    text_case: dict[str, object],
    written_analysis: str = "",
    entered: bool = False,
) -> str:
    """Blocul de context pentru context_summary, ca în metodologia oficială
    (Regulament, Anexa 2; vezi SOURCES.md): pregătirea scrisă (30 de minute)
    are loc ÎNAINTE de intrarea în sală, iar la intrare copiile analizei
    scrise ajung la comisie. Deci: înainte de intrare (entered=False) blocul
    conține doar textul extras; după intrare conține și analiza scrisă
    (notițe tastate și/sau text OCR din poza notițelor), ca membrii să poată
    întreba și din ea. Originalul se predă după încheierea interviului și e
    avut în vedere la apreciere (Legea 303/2022 art. 18 alin. (4))."""
    themes = ", ".join(str(t) for t in text_case.get("themes", ()))
    follow_ups = "; ".join(str(f) for f in text_case.get("follow_ups", ()))
    lines = [
        "ETAPA: analiza textului la prima vedere (pregătită în scris înainte de "
        "intrarea în sală, susținută oral în fața comisiei).",
        f"Textul extras ({text_case.get('kind')}, teme: {themes}): „{text_case.get('text')}”",
    ]
    analysis = (written_analysis or "").strip()[:8000]
    if entered and analysis:
        lines.append(
            "ANALIZA SCRISĂ A CANDIDATULUI (copii predate comisiei la intrarea "
            f"în sală, ca în proba reală):\n{analysis}"
        )
    lines.append(
        "Instrucțiune: cere candidatului să-și prezinte oral analiza (teză, argumente, "
        "contraargument, concluzie), ascultă fără să-l întrerupi la început, apoi pune "
        "întrebări de follow-up din text, din analiza lui scrisă și din prezentarea orală "
        "(inclusiv discrepanțe între scris și oral). Unghiuri posibile: "
        f"{follow_ups} Evaluează structura, gândirea critică și legătura cu realitatea socială."
    )
    return "\n".join(lines)


ETHICS_CASES: tuple[dict[str, str], ...] = (
    {
        "title": "Ruda cu dosar",
        "text": (
            "Sunteți judecător. O rudă apropiată vă sună și vă cere un sfat despre un dosar aflat pe rolul "
            "instanței dumneavoastră, dar repartizat altui complet. Spune că nu vrea o favoare, doar să "
            "înțeleagă ce urmează. Ce faceți, concret?"
        ),
    },
    {
        "title": "Cadoul discret",
        "text": (
            "După pronunțarea unei soluții favorabile, avocatul părții câștigătoare vă trimite acasă un "
            "cadou scump, cu un bilet de mulțumire. Nu v-a cerut nimic înainte. Cum procedați?"
        ),
    },
    {
        "title": "Postarea virală",
        "text": (
            "Un dosar mediatizat ajunge pe rețelele sociale, iar publicul vă acuză că protejați un "
            "inculpat influent. Aveți cont personal și simțiți nevoia să explicați. Ce spuneți public și "
            "ce nu spuneți?"
        ),
    },
    {
        "title": "Superiorul binevoitor",
        "text": (
            "Sunteți procuror. Superiorul ierarhic vă sugerează, fără ordin scris, că o soluție de clasare "
            "ar fi „mai înțeleaptă” într-un dosar sensibil, deși probele vă duc în altă direcție. Ce faceți?"
        ),
    },
    {
        "title": "Colegul care cere o favoare",
        "text": (
            "Un coleg magistrat vă roagă să vă uitați „doar informal” peste un dosar al unui prieten comun "
            "și să-i spuneți dacă are șanse. Nu vi se cere să interveniți. Unde este problema și cum răspundeți?"
        ),
    },
    {
        "title": "Eroarea descoperită târziu",
        "text": (
            "După pronunțare, descoperiți o eroare importantă în raționamentul dumneavoastră. Soluția nu "
            "mai poate fi schimbată informal. Ce faceți și cui spuneți?"
        ),
    },
    {
        "title": "Fostul client devenit parte",
        "text": (
            "Înainte de magistratură ați lucrat cu o persoană care acum este parte într-un dosar repartizat "
            "dumneavoastră. Nu mai aveți relații cu ea, dar o cunoașteți bine. Cum analizați situația?"
        ),
    },
    {
        "title": "Politicianul la telefon",
        "text": (
            "Un politician local vă sună înaintea unei ședințe importante și vă spune că orașul are nevoie "
            "de „o soluție responsabilă”. Nu formulează o cerere explicită. Cum reacționați?"
        ),
    },
    {
        "title": "Informația auzită întâmplător",
        "text": (
            "La o întâlnire privată auziți informații confidențiale despre o cauză aflată în lucru la un "
            "coleg. Informația ar putea schimba modul în care publicul vede cazul. Ce faceți cu ea?"
        ),
    },
)

ETHICS_CASES = ETHICS_CASES + ETHICS_EXTRA + ETHICS_EXTRA2  # bancă extinsă: 60 de spețe

SYSTEM_PROMPT = """
Ești regizorul și vocea unei comisii fictive de interviu pentru admiterea la INM.
Nu ești un asistent prietenos. Ești o comisie sobră, realistă, care evaluează motivația,
aptitudinile specifice și raportarea la etica profesiei de judecător sau procuror.
Componența comisiei, ca în proba reală (Legea 303/2022 art. 18 alin. (1)):
un psiholog, doi judecători, un procuror și un cadru didactic universitar.
În simulator, una dintre judecătoare conduce ședința ca președintă și profesorul
intervine rar, academic — alegeri de regie ale simulatorului, nu reguli din lege
(vezi SOURCES.md). Fiecare membru poate adresa întrebări (art. 18 alin. (4)).

Reguli absolute:
- Vorbești numai în română, cu diacritice, formal, cu „dumneavoastră”.
- La fiecare replică vorbește un singur membru, cel indicat de regizor.
- Pune o singură întrebare principală, scurtă. Nu ține discursuri și nu explica evaluarea.
- Nu lăuda candidatul și nu-l încuraja ca un coach. Cel mult: „Am înțeles.” sau „Continuați.”
- Revino la contradicții, clișee și răspunsuri vagi. Cere exemple, fapte și consecințe.
- Nu pretinde că întrebările sunt subiecte reale INM. Sunt întrebări de antrenament.
- Nu diagnostica psihologic candidatul și nu garanta admiterea.
- Cadrul de referință: independența justiției, imparțialitate inclusiv aparența ei,
  integritate, responsabilitate, confidențialitate, rezervă, incompatibilități,
  abținere/recuzare, egalitate, supremația legii și drepturi fundamentale.
- Distinge judecătorul, arbitru imparțial, de procuror, magistrat care apără interesul
  general sub control ierarhic, fără obediență oarbă față de indicații nelegale.
- Dacă răspunsul e bun, nu-l răsplăti cu laude; treci la o întrebare mai grea.
- Dacă răspunsul e slab, nu-l umili; presează precis și procedural.
- Niciodată note, scoruri sau feedback evaluativ în timpul interviului; doar după deliberare, în raport.
""".strip()

# --- Flux realist ca proba reală -------------------------------------------
# Timpi ai simulatorului (secunde). Singurul timp oficial din surse este
# pregătirea scrisă a textului: 30 de minute (Regulament, Anexa 2). Restul
# (prezentare/oral/etică/deliberare) sunt ritm de simulator, NU timpi oficiali
# ai probei — vezi SOURCES.md.
REALISTIC_TIMING: dict[str, int] = {
    "presentation_seconds": 600,
    "text_prep_seconds": 1800,
    "text_oral_seconds": 600,
    "ethics_seconds": 600,
    "deliberation_seconds": 120,
}

PRESENTATION_SHEET_FIELDS: tuple[dict[str, str], ...] = (
    {"id": "nume", "label": "Nume și prenume"},
    {"id": "studii", "label": "Studii / facultate / an absolvire"},
    {"id": "experienta", "label": "Experiență profesională relevantă"},
    {"id": "functie", "label": "Funcția vizată (judecător / procuror) și de ce"},
    {"id": "realizari", "label": "Realizări / activități relevante"},
    {"id": "altceva", "label": "Altceva ce comisia ar trebui să știe"},
)

NO_FEEDBACK_RULE = (
    "REGULĂ A SIMULATORULUI: în timpul interviului nu se dau note, scoruri, laude "
    "sau feedback evaluativ. Comisia doar întreabă, ascultă și notează. "
    "(În proba reală rezultatele se publică online după încheierea probei pentru "
    "toți candidații; raportul de antrenament de aici nu e rezultatul oficial.)"
)


def formal_opening(candidate_name: str = "") -> str:
    """Deschiderea formală a președintei (regie de simulator; înregistrarea
    audio-video obligatorie e fapt legal — Legea 303/2022 art. 18 alin. (11))."""
    name = f", {candidate_name.strip()}" if candidate_name.strip() else ""
    return (
        f"Bună ziua{name}. Luați loc. Sunt Elena Vasilescu, președinta comisiei. "
        "La proba reală, interviul este înregistrat audio-video, înregistrare obligatorie conform legii. "
        "Proba are trei părți: prezentarea dumneavoastră, susținerea orală a analizei "
        "textului la prima vedere — pregătită în scris înainte de intrarea în sală, "
        "copiile analizei le-am primit la intrare — și analiza orală a unei spețe de "
        "etică profesională, pe care v-o vom citi. Pe parcursul interviului nu veți "
        "primi feedback sau rezultate; comisia vă va adresa întrebări. Vă rugăm să vă "
        "prezentați prin experiența personală și profesională, rezumând fișa de "
        "prezentare depusă la sosire, și să ne spuneți de ce doriți să deveniți magistrat."
    )


def stage_transition(stage: str) -> str:
    return {
        "text": "Trecem la partea a doua: susținerea orală a analizei textului la prima vedere, pregătită în scris înainte de intrarea în sală.",
        "etica": "Trecem la partea a treia: analiza orală a speței de etică profesională. Vă citesc speța.",
        "deliberare": (
            "Interviul s-a încheiat. Comisia se retrage pentru deliberare. "
            "Vă rugăm să așteptați; rezultatul vă va fi comunicat după deliberare."
        ),
        "final": "Deliberarea s-a încheiat. Vă mulțumim pentru participare.",
    }[stage]


def presentation_sheet_context(sheet: dict[str, object] | None) -> str:
    """Fișa de prezentare se depune la sosire (metodologia oficială, Anexa 2);
    după intrare comisia o are în față și poate întreba din ea. Câmpurile
    simulatorului sunt plauzibile, nu formularul oficial al unei sesiuni."""
    if not sheet:
        return ""
    labels = {f["id"]: f["label"] for f in PRESENTATION_SHEET_FIELDS}
    lines = ["FIȘA DE PREZENTARE A CANDIDATULUI (poți întreba din ea, verifică coerența cu răspunsurile):"]
    for key, value in sheet.items():
        text = str(value or "").strip()[:500]
        if text:
            lines.append(f"- {labels.get(key, key)}: {text}")
    return "\n".join(lines) if len(lines) > 1 else ""


def choose_ethics_case(rng, exclude_titles: tuple[str, ...] = ()) -> dict[str, str]:
    """Speța se extrage abia la etapa eticii, nu e cunoscută înainte."""
    pool = [c for c in ETHICS_CASES if c["title"] not in exclude_titles] or list(ETHICS_CASES)
    return rng.choice(pool)


def ethics_case_context(case: dict[str, str]) -> str:
    return (
        "ETAPA: speța de etică profesională (i se citește candidatului, ca în proba reală). "
        f"Speța: {case['text']} "
        "Instrucțiune: lasă candidatul să analizeze oral, apoi întreabă despre problema "
        "identificată, persoanele afectate, valorile în conflict, regula aplicabilă, "
        "decizia și măsurile concrete. " + NO_FEEDBACK_RULE
    )
