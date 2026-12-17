from __future__ import annotations

import argparse
import json

from .characters import BY_ID
from .director import Director, Stage
from .scoring import score_director

DEMO_ANSWERS = (
    "Am terminat dreptul și am lucrat doi ani într-un cabinet, unde am văzut cât de mult contează procedura pentru oameni. Aleg judecător pentru că vreau să decid imparțial, după probe, nu să reprezint o parte. Știu că primii ani pot fi departe de casă, cu volum mare de dosare, și îmi asum asta.",
    "Nu avocatura, pentru că nu vreau să-mi construiesc identitatea profesională în jurul câștigării cauzei clientului. Ca judecător, responsabilitatea este față de lege, egalitate și interesul general al unei justiții credibile.",
    "O experiență concretă a fost un dosar în care o persoană vulnerabilă nu înțelegea procedura. Am învățat că răbdarea și claritatea nu sunt slăbiciuni, dar nici nu înseamnă părtinire.",
    "Defectul meu este că uneori vreau să rezolv prea repede. Îl țin sub control prin structură, verificare a probelor și motivare scrisă înainte de concluzie.",
    "Teza textului este că procedura protejează încrederea în justiție. Argumentul principal este că verdictul nu ajunge; contează cum s-a ajuns la el. Contraargumentul este că procedura poate deveni formalism și poate întârzia dreptatea. Totuși, fără reguli egale, puterea decide dinainte.",
    "În sala de judecată, omul care pierde trebuie să înțeleagă că a fost ascultat și că regulile au fost aceleași. Asta ține de realitatea socială și de încrederea în instituții.",
    "Concluzia este că procedura nu este birocrație goală. Este garanția că decizia aparține legii, nu celui mai puternic.",
    "Nu dau sfatul și nu discut dosarul. Explic sec că nu pot interveni și nu pot oferi asistență în afara limitelor legii. Dacă există aparență de părtinire sau conflict de interese, mă abțin și informez conducerea, consemnând situația.",
    "Afectați sunt părțile, colegul repartizat și încrederea publică. Chiar intenția bună creează aparența că accesul personal contează mai mult decât procedura.",
    "Regula este imparțialitatea, dublată de integritate, confidențialitate și rezervă. Măsura concretă este refuzul, abținerea dacă e cazul și sesizarea conducerii sau a CSM dacă presiunea continuă.",
)


def run_demo(seed: int | None = 7) -> dict[str, object]:
    director = Director(seed=seed)
    # Flux oficial: bilet + pregătire scrisă în sala de așteptare (fără
    # gate), candidat intră în coadă când decide, admis -> intrare în sală
    # cu copiile analizei scrise -> deschidere + prezentare.
    director.start_text_prep()
    director.join_entry_queue(
        notes="Teză: procedura protejează încrederea. Contraargument: formalismul."
    )
    decision = director.enter_room()
    transcript: list[dict[str, str]] = []
    for answer in DEMO_ANSWERS:
        character = BY_ID[decision.character_id]
        transcript.append({"speaker": character.name, "role": character.role, "text": decision.fallback_question})
        transcript.append({"speaker": "Candidat", "role": "Candidat", "text": answer})
        decision = director.observe_candidate(answer)
        if decision.stage == Stage.DELIBERATION:
            character = BY_ID[decision.character_id]
            transcript.append({"speaker": character.name, "role": character.role, "text": decision.fallback_question})
            decision = director.finish_deliberation()
            break
    character = BY_ID[decision.character_id]
    transcript.append({"speaker": character.name, "role": character.role, "text": decision.fallback_question})
    return {"transcript": transcript, "report": score_director(director).as_dict()}


def main() -> None:
    parser = argparse.ArgumentParser(description="Rulează interviul Comisia în mod mock, fără servicii externe.")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--json", action="store_true", help="Afișează rezultatul ca JSON")
    args = parser.parse_args()
    result = run_demo(seed=args.seed)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    for item in result["transcript"]:
        print(f"{item['speaker']} ({item['role']}): {item['text']}\n")
    report = result["report"]
    print(
        "Raport: "
        f"motivație {report['motivation']}/20, aptitudini {report['aptitude']}/40, "
        f"etică {report['ethics']}/40, total {report['total']}/100, notă {report['grade']}"
    )


if __name__ == "__main__":
    main()
