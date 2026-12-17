# Comisia Live

Simulator live de interviu INM: candidat în browser, comisie fictivă cu cinci membri,
în componența din proba reală (Legea 303/2022 art. 18 alin. (1): un psiholog, doi
judecători, un procuror și un cadru didactic universitar; în simulator una dintre
judecătoare conduce ca președintă și profesorul intervine rar — regie, vezi
[SOURCES.md](SOURCES.md) pentru fapte vs regie),
conversație vocală în română, voci distincte, avatar lip-sync doar pentru membrul activ
și loopuri video de reacție pentru ceilalți.

Prototipul static anterior rămâne separat. Acest folder este varianta live, backend + frontend.

## Arhitectură

```text
Browser candidat
  │ WebRTC: microfon, audio comisie, video avatar activ, data channel
  ▼
LiveKit room
  │
  ├─ Agent Python (LiveKit Agents)
  │    ├─ Deepgram Nova-3, română, streaming, keyterms juridici
  │    ├─ Director determinist: etapă, membru vorbitor, contradicții, intenție
  │    ├─ LLM „regizor” compatibil OpenAI: formulează replica membrului ales
  │    ├─ ElevenLabs TTS streaming, română, voce diferită per membru
  │    └─ Simli AvatarSession doar pentru membrul activ, dacă e activat
  │
  └─ Frontend: 5 loopuri video + slot pentru avatarul live + raport
```

Ideea centrală: **un singur creier, cinci personaje**. Directorul din
`src/comisia_live/director.py` decide etapa oficială, membrul care întreabă și intenția.
LLM-ul nu conduce singur interviul; primește instrucțiunea directorului și formulează replica.

Etapele urmărite:

1. prezentarea candidatului și motivația;
2. analiza unui text la prima vedere;
3. speță de etică profesională;
4. raport pe criteriile publice: motivație /20, aptitudini /40, etică /40.

Întrebările sunt de antrenament, construite pe structura și criteriile publice.
Nu sunt subiecte reale INM și nu pretindem acces la subiecte nepublice.

## Structură

```text
comisia-live/
  .env.example
  pyproject.toml
  requirements-live.txt
  src/comisia_live/
    agent.py          # LiveKit Agents + Deepgram + LLM + ElevenLabs + Simli
    budget.py         # limită dură de cost Simli: contor, refuz, oprire forțată
    characters.py     # cei 5 membri, personalități, voci, face ID-uri, asseturi
    config.py         # variabile de mediu și validare live
    content.py        # prompt, întrebări, texte, spețe, keyterms juridici
    director.py       # regizor determinist, etape, contradicții
    mock.py           # demo local fără servicii externe
    scoring.py        # raport 20/40/40
    token_server.py   # frontend local + token LiveKit cu dispatch către agent
  frontend/
    index.html
    styles.css
    app.js
    public/assets/    # portrete, imagine grup, loopuri individuale
  tests/
```

## Mod mock, fără chei

Nu ai nevoie de conturi pentru logica directorului și scoring.

```bash
cd ~/workspace/comisia-live
PYTHONPATH=src python3 -m comisia_live.mock
PYTHONPATH=src python3 -m comisia_live.mock --json
```

Frontend mock:

```bash
cd ~/workspace/comisia-live
PYTHONPATH=src python3 -m comisia_live.token_server
```

Apoi deschide `http://127.0.0.1:8765` și apasă „Pornește demo mock”.

Teste:

```bash
cd ~/workspace/comisia-live
python3 -m pytest -q
```

Dacă `pytest` nu e instalat, verificarea minimă este:

```bash
PYTHONPATH=src python3 -m compileall -q src tests
PYTHONPATH=src python3 -m comisia_live.mock --json >/tmp/comisia-mock.json
```

## Mod live

### 1. Instalează dependențele live

```bash
cd ~/workspace/comisia-live
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[live]'
```

### 2. Configurează `.env`

```bash
cp .env.example .env
```

Completează local, fără să comiți fișierul:

- LiveKit: `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`
- Deepgram: `DEEPGRAM_API_KEY`
- ElevenLabs: `ELEVEN_API_KEY` și câte un voice ID fictiv pentru fiecare membru
- LLM compatibil OpenAI: `LLM_API_KEY`, `LLM_MODEL`, opțional `LLM_BASE_URL`
- Simli, opțional dar recomandat pentru realism: `SIMLI_ENABLED=1`, `SIMLI_API_KEY`
  și câte un face ID pentru fiecare portret fictiv

Setează `COMISIA_MOCK=0` pentru live.

Important: pentru Simli, `LIVEKIT_URL` trebuie să fie accesibil din internet.
Un LiveKit local pe `localhost` nu este suficient, pentru că avatarul Simli intră în cameră
din afara mașinii tale. LiveKit Cloud este varianta simplă pentru primul test.

### 3. Pornește agentul

Terminal 1:

```bash
cd ~/workspace/comisia-live
source .venv/bin/activate
PYTHONPATH=src python3 -m comisia_live.agent dev
```

### 4. Pornește frontendul + token serverul

Terminal 2:

```bash
cd ~/workspace/comisia-live
source .venv/bin/activate
PYTHONPATH=src python3 -m comisia_live.token_server
```

Deschide `http://127.0.0.1:8765`, apasă „Conectează live” și permite microfonul.
Token serverul emite tokenul LiveKit și include dispatch către `COMISIA_AGENT_NAME`,
implicit `comisia-agent`.

Nu expune token serverul public fără autentificare: oricine poate cere token ar putea
consuma minute LiveKit, Deepgram, ElevenLabs, LLM și Simli.

## Cum funcționează vocile și avatarul

- Deepgram transcrie candidatul în română, cu keyterms precum „imparțialitate”,
  „abținere”, „incompatibilitate”, „aparența de părtinire”.
- Directorul alege membrul următor în `on_user_turn_completed`, înainte de generarea replicii.
- Agentul schimbă `voice_id` în ElevenLabs TTS prin `update_options`.
- Frontendul primește evenimentul `director` pe data channel, evidențiază membrul activ
  și mută slotul avatarului live peste loopul lui.
- Dacă Simli e activ, `AvatarManager` pornește o singură sesiune Simli pentru membrul activ.
  La schimbarea vorbitorului încearcă să oprească sesiunea veche și să pornească fața nouă.
  Dacă Simli eșuează, interviul continuă voice-only, cu loopurile vizuale.

Limitare cunoscută: schimbarea feței Simli în timpul sesiunii poate introduce latență și
poate fi taxată ca sesiune separată, în funcție de plan. Codul actual prioritizează
corectitudinea funcțională și fallbackul sigur.

## Tranziția lină loop ↔ avatar vorbitor

Seam-ul dintre loopul de reacție și avatarul care vorbește e tratat în patru straturi,
toate în aceeași poziție/framing, fără salt de postură:

1. **Straturi vizuale (frontend):** poster → loop → poster neutru → slot avatar.
   Loopul rămâne mereu dedesubt ca fallback; dacă video-ul live cade, membrul
   revine vizual pe loop fără gaură neagră.
2. **Crossfade 250 ms:** avatarul intră prin fade peste posterul neutru, după
   primul frame real (`requestVideoFrameCallback`, cu timeout de siguranță
   600 ms), și iese prin fade peste același poster. La mutarea între scaune:
   fade-out, mutare, fade-in. `prefers-reduced-motion` dezactivează tranziția.
3. **Pre-warm:** evenimentul `director` include `next_member`, predicția
   directorului pentru următorul vorbitor. Frontendul îl „așază” din timp în
   poza neutră peste loop (clasa `prewarm`), iar `AvatarManager.prewarm()`
   validează face ID-ul și marchează intenția. Nu pornim o a doua sesiune
   Simli în paralel: o singură sesiune activă e regula care ține testul sub
   plafonul total de 5 USD. Predicția poate fi contrazisă de o contradicție
   sau un semnal etic; atunci pre-warm-ul se mută, fără efecte vizuale urâte.
4. **Sincronizare audio-video (`COMISIA_AV_SYNC_MS`, implicit 150):** gura
   animată laghează vocea cu ~150 ms (leg-ul Simli). Întârzierea se aplică
   **la redare, în frontend**, printr-un `DelayNode` WebAudio pe track-ul
   audio al comisiei — nu în agent, unde ar întârzia egal și vocea, și gura.
   Se aplică doar cât avatarul e vizibil; voice-only nu plătește latență
   suplimentară. Valoarea vine din `/api/config` și din evenimentul
   `director`, e clampată 0–1000 ms și se schimbă cu rampă scurtă, fără pocnituri.

În modul mock, aceeași mașinărie vizuală rulează fără avatar: membrul activ și
cel pre-încălzit trec prin posterul neutru, ca tranziția să poată fi judecată
vizual fără servicii plătite.

**Neverificat live:** primul frame Simli și timpul de schimbare a feței între
membri, dacă vocea ajunge pe track-ul audio al agentului sau muxată în
participantului avatar (atunci întârzierea trebuie mutată pe acel track),
latența reală cap-coadă pe telefon și calitatea crossfade-ului pe fețele
generate. Toate cer o sesiune live reală; nimic din ele nu a fost pornit
plătit pentru verificările locale.

## Limită dură de cost Simli

Avatarul live e singura componentă cu facturare per minut pornită din cod,
deci are un plafon impus în `src/comisia_live/budget.py`, nu doar estimat:

| Variabilă | Implicit | Rol |
|---|---:|---|
| `COMISIA_SIMLI_BUDGET_USD` | `5` | buget total pentru toate sesiunile Simli |
| `COMISIA_SIMLI_RATE_USD_PER_MIN` | `0.01` | tarif presupus, folosit de contor |
| `COMISIA_SIMLI_MAX_SESSION_SECONDS` | `1800` | durată maximă per sesiune (clampat 60–3600) |
| `COMISIA_SIMLI_BUDGET_STATE_FILE` | `.comisia-simli-budget.json` | persistența contorului; gol = doar în memorie |

Reguli aplicate de `AvatarManager` înainte de fiecare pornire:

- **o singură sesiune activă** odată; schimbarea vorbitorului închide
  sesiunea veche și deschide alta, fiecare taxată separat;
- **contor de minute facturabile**: minim 1 minut per sesiune, apoi pași
  de 5 secunde (61 s → 65 s facturabile). O sesiune eșuată la start se
  taxează tot minimul, conservator;
- **refuz la pornire** dacă nici minimul de 1 minut nu mai încape în
  buget — interviul continuă voice-only, pe loopurile vizuale;
- **oprire forțată** printr-un timer la minimul dintre durata maximă per
  sesiune și secundele care încap în bugetul rămas; același plafon e
  trimis și către Simli ca `max_session_length`;
- cheltuiala **persistă** în fișierul de stare, deci limita supraviețuiește
  restartului agentului. Dacă procesul moare cu o sesiune activă, la
  repornire sesiunea e taxată pentru durata scursă (plafonată la maximul
  per sesiune). Stare coruptă sau nesalvabilă = fail-closed, nu se mai
  pornesc sesiuni.

Starea curentă e expusă read-only în `GET /api/config`, sub cheia `simli`:
`budget_usd`, `rate_usd_per_min`, `max_session_seconds`, `spent_usd`,
`remaining_usd`, `sessions_started`, `total_billable_minutes`,
`active_session`.

Limite ale garanției: contorul e per proces agent și presupune tariful
configurat; dacă planul Simli real taxează altfel (alt tarif, alt minim,
rotunjiri diferite), ajustează `COMISIA_SIMLI_RATE_USD_PER_MIN`. Nu rula
mai multe procese agent pe același fișier de stare. Limita acoperă doar
Simli — Deepgram, ElevenLabs, LLM și LiveKit au propriile contoare la
furnizori.

## Session gate: concurență și coadă

Simli limitează sesiunile simultane pe plan (Free 1, Hobby 2, Pro 10,
Scale 50), iar o sesiune în curs nu trebuie niciodată întreruptă de alt
candidat. `src/comisia_live/gate.py` impune asta în token server:

| Variabilă | Implicit | Rol |
|---|---:|---|
| `COMISIA_MAX_CONCURRENT_SESSIONS` | `1` | sesiuni live simultane (clampat 1–100) |
| `COMISIA_SESSION_HEARTBEAT_TIMEOUT_SECONDS` | `45` | fără heartbeat atâta timp = sesiune abandonată, locul se eliberează |
| `COMISIA_EXPECTED_SESSION_SECONDS` | `900` | durata presupusă a unei sesiuni, doar pentru estimarea așteptării |

Fluxul: frontendul cere întâi un loc (`POST /api/session/acquire`, idempotent
per `client_id`), abia apoi tokenul LiveKit. Dacă toate locurile sunt
ocupate, candidatul intră în **coadă FIFO** și vede „Comisia e ocupată.
Ești pe locul X în coadă, așteptare estimată …", cu poll + heartbeat la
5 s și buton de renunțare. Cât sesiunea e activă, heartbeat la 10 s ține
locul; eliberarea se face la „Încheie", la deconectare, la închiderea
tabului (`sendBeacon`) sau, ca plasă de siguranță, la expirarea
heartbeat-ului. Promovarea din coadă e strict în ordinea sosirii.

Endpointuri: `POST /api/session/acquire`, `POST /api/session/heartbeat`,
`POST /api/session/release`, `GET /api/session/status?ticket_id=…`.
`GET /api/token` cere `ticket_id` admis și răspunde `409` altfel — deci
niciun client nu poate porni peste o sesiune activă, chiar ocolind
frontendul. Starea gate-ului e expusă read-only în `GET /api/config`,
sub `session_gate`. Modul mock nu ocupă niciun loc.

Limite: starea e în memorie, per proces token-server — un singur proces
pentru test; la scalare pe mai multe procese, gate-ul trebuie mutat într-un
store partajat (Redis) sau în spatele unui singur serviciu de admitere.
Estimarea de așteptare e un ordin de mărime, nu o promisiune.

## Costuri orientative pentru 30 de minute

Estimare de lucru, de reverificat la furnizori înainte de lansare:

| Componentă | Ipoteză | Cost estimat |
|---|---:|---:|
| Deepgram Nova-3 streaming | candidat vorbește ~18 min | ~0,09 USD |
| ElevenLabs TTS | comisia vorbește ~10 min, ~8.000 caractere | ~0,32 USD |
| Simli | avatar activ ~30 min sesiune | ~0,30 USD |
| LLM regizor | întrebări scurte, context controlat | ~0,20–1,00 USD |
| LiveKit | transport WebRTC | dependent de plan |
| **Total tehnic** | fără LiveKit enterprise | **~1,50–2,50 USD / simulare** |

La un preț de test de 149 lei per simulare, marja tehnică rămâne foarte bună,
dacă latența și calitatea vocii sunt la nivel premium.

## Ce lipsește pentru live real

- conturi și chei: LiveKit, Deepgram, ElevenLabs, LLM, opțional Simli;
- cinci voci românești fictive în ElevenLabs, potrivite cu vârsta și rolul fiecărui membru;
- cinci face ID-uri Simli create din portretele fictive;
- test real de latență cap-coadă: endpointing, primul token LLM, primul audio TTS,
  primul frame Simli, întreruperi și ecou;
- autentificare înainte de expunere publică; limitarea de cost e rezolvată
  doar pentru Simli (vezi secțiunea de mai sus), nu și pentru ceilalți furnizori;
- politică de retenție pentru audio/transcript: implicit, nu salva înregistrări fără consimțământ;
- validare juridică a afirmațiilor comerciale și a folosirii denumirii INM în marketing.

## Note de produs

- Nu folosi voci sau fețe ale unor magistrați reali. Membrii sunt fictivi.
- Nu promite admiterea și nu prezenta scorul ca verdict oficial.
- Raportul este antrenament: arată riscuri, concepte lipsă și exerciții.
- Realismul vine din latență mică, întrebări scurte, tăcere controlată,
  follow-up pe contradicții și voci distincte, nu doar din imagine.

## Anam + ElevenLabs (fețe vorbitoare, test 2 fețe)

Arhitectură: browserul vorbește cu Anam (WebRTC, SDK JS), Anam vorbește
server-side cu agentul ElevenLabs al membrului activ. Serverul nostru doar
emite tokenuri: cere ElevenLabs signed URL (`xi-api-key`), apoi creează
tokenul Anam (`POST /v1/auth/session-token`, `personaConfig.avatarId`,
`avatarModel: cara-4`, `maxSessionLengthSeconds: 180`,
`directorNotes` calm/serious (`customStylePrompt` cu cap aproape complet
nemișcat — fără nodding/tilting/swaying, doar buze și ochi — și
`expressivity: 0.1`; warm/0.5 pe cara-4.1-express părea uncanny la testul
live, iar 0.25 încă mișca prea mult capul),
`environment.elevenLabsAgentSettings {signedUrl, agentId}`). Cheile
(`ANAM_API_KEY`, `ELEVENLABS_API_KEY`) stau numai în `.env` local, niciodată
în cod, chat sau browser.

- O sesiune Anam per tur de vorbire (plafon gratuit 3 min, 1 concurentă).
  Schimbarea vorbitorului închide sesiunea curentă și deschide fața noului
  membru în același scaun, cu crossfade-ul de 250ms existent.
- Fețe disponibile acum (panoul nou): psiholog + procuror (ID-uri completate local, prin env).
  Restul se completează prin `COMISIA_ANAM_AVATAR_<MEMBRU>` după creare;
  membrii fără avatar rămân pe loop-urile de reacție (fallback automat).
  Agenții ElevenLabs per membru: `COMISIA_ELEVEN_AGENT_<MEMBRU>`, default
  agenții existenți. Valorile goale în `.env` nu suprascriu defaulturile.
- Gate-ul de sesiune se aplică și aici: în live, tokenul Anam cere bilet
  admis; maxim 40 de porniri per bilet (protejează minutele gratuite).
- Raport backend: `POST /api/report` cu `conversation_ids` (live: transcript
  luat server-side de la ElevenLabs cu cheia din env) sau `transcript`
  (mock/test, din evenimentele SDK). Notarea rulează `scoring.py`
  (motivație /20, aptitudini /40, etică /40) în backend.

### Risc de nepotrivire voce ↔ față (onest)

Transferul intern ElevenLabs (`transfer_to_agent`) schimbă vocea, dar nu
emite un eveniment documentat în browser, deci fața nu urmează automat.
Mitigări implementate: (1) butoane/director declanșează `switchTo(membru)`;
(2) handler pentru client tool-ul `switch_face` — trebuie adăugat în
dashboard ElevenLabs pe fiecare agent (parametru `member_id`); (3) contextul
se cară între sesiuni ca `dynamicVariables.context_summary`: rezumat
structurat anti-repetare (întrebări deja puse, max 15 + afirmații ale
candidatului, max 10, deduplicate, plafonat la 4000 de caractere), construit
în `frontend/anam.js` din evenimentele SDK și trimis la mintarea tokenului
următor. Toți cei cinci agenți au acum în prompt blocul „REGULI
ANTI-REPETARE” cu `{{context_summary}}`: nu repeta întrebări nici
reformulate, teme acoperite, follow-up pe cuvintele exacte ale candidatului,
o întrebare scurtă o dată, unghi variat. Dynamic variables se coc în token
la mintare — browserul nu le poate adăuga după; pagina standalone
(`anam-live-test-template.html`, tokenuri pre-mintate) colectează transcriptul
și afișează rezumatul, dar pentru testul următor tokenul trebuie re-mintat cu
el (`anam.py session-token <avatar> <agent> 3600 "<rezumat>"`). Fără (2)+(3), fiecare segment pornește proaspăt și fața se mută
doar manual/din director. În plus, în dashboard: user input audio
**PCM 16000Hz** (Advanced), altfel Anam nu alimentează corect agentul.
Nu rula simultan calea LiveKit și calea Anam: ar dubla conversația.

### Text la prima vedere (pregătire înainte de intrare, susținere orală în sală)

Ca în metodologia oficială (Regulament, Anexa 2; SOURCES.md): (1)
**extragere bilet** în sala de așteptare — `GET /api/unseen-text` întoarce
un text aleatoriu din banca originală de antrenament (160 de texte, 60 de
spețe; variante originale, nu subiecte oficiale; `?exclude=` evită
repetarea); (2) **pregătire în scris 30 de minute** (limita oficială,
`COMISIA_TEXT_PREP_SECONDS` implicit 1800, cronometru afișat) în sala de
așteptare — pregătirea NU ocupă locul de sesiune din gate; candidatul
apasă «Am terminat — intru în coadă pentru sală» când decide (oricând,
inclusiv după depășirea limitei: overtime marcat în UI/raport, fără mutare
forțată); (3) **coadă pentru sală** — abia acum se cere biletul de gate,
locul în coadă se vede în sala de așteptare, admiterea nu e automată și
sesiunea celui din sală nu e întreruptă; (4) **intrare în sală** — copiile
analizei scrise (notițe tastate + OCR din poza notițelor, `POST
/api/notes-photo`, OCR mock marcat până la furnizorul real) ajung la
comisie în `context_summary`, ca membrii să întrebe și din analiza scrisă;
înainte de intrare analiza nu e în contextul comisiei; (5) **susținere
orală** în partea a doua a interviului. În director: `start_text_prep()` →
`join_entry_queue()` → (gate) → `enter_room()` → `text_context_summary()`.
Notarea analizei e subscor al aptitudinilor (`text_analysis` /30, instrument
de antrenament declarat).

### Test mock (fără chei, 0 minute)

```bash
cd ~/workspace/comisia-live
PYTHONPATH=src python3 -m comisia_live.token_server
# deschide http://127.0.0.1:8765/anam-test.html
```

Clientul Anam fals e etichetat `MOCK ANAM · <membru>`; butoanele comută
fețele, membrii fără avatar cad pe fallback, butonul „Raport 20/40/40”
notează transcriptul în backend. Sala principală (`/`) în mock folosește
același manager de fețe.

### Primul test live cu 2 fețe (Ana + Andrei)

Blocker plain: credențialele deja conectate (Anam/ElevenLabs în Muse)
sunt în stocare securizată și nu pot fi citite în `.env`-ul local fără a le
expune. Serverul local are nevoie de cheile brute în mediul lui, deci
Le pui singur, o dată:

1. Copiază `.env.example` în `.env` (în `~/workspace/comisia-live/`).
2. Pune în `.env`: `COMISIA_MOCK=0`, `ANAM_API_KEY=...`,
   `ELEVENLABS_API_KEY=...` (din dashboard-urile Anam/ElevenLabs; nu le
   trimite în chat). Restul variabilelor Anam pot rămâne goale.
3. (Recomandat) În ElevenLabs, pe agenții Ana/Andrei: PCM 16000Hz,
   `{{context_summary}}` în prompt, client tool `switch_face`.
4. `PYTHONPATH=src python3 -m comisia_live.token_server`, deschide
   `http://127.0.0.1:8765/anam-test.html`, permite microfonul.
5. Apasă „Vorbește: Ana Enache”, vorbește, apoi „Vorbește: Andrei
   Petrescu” pentru comutarea feței+voce. Fiecare pornire consumă minute
   Anam gratuite (30/lună, sesiuni de max 3 min) + minute ElevenLabs —
   ține testul scurt, în plafonul total de 5$.
6. „Raport 20/40/40” notează transcriptul acumulat în backend. Pentru
   notarea din transcriptul oficial ElevenLabs, trimite
   `conversation_ids` la `/api/report` (ID-urile din dashboard ElevenLabs;
   SDK-ul Anam nu garantează expunerea lor în browser).

### Neverificat live încă

Importul SDK Anam din CDN, primul cadru și latența comutării de față,
încadrarea video Anam în scaun vs loop, recunoașterea românei, comportamentul
transferurilor, sincronul audio-video și dacă `switch_face`/`context_summary`
sunt onorate de agenți. Nimic din astea nu a fost rulat live; minutele
gratuite sunt intacte.

## Flux realist ca proba INM

Ordine ca în metodologia oficială (diferențele rămase, declarate în SOURCES.md):

1. **Sosire**: fișa de prezentare depusă; extragere bilet cu textul.
2. **Pregătire scrisă 30 de minute în sala de așteptare**
   (`COMISIA_TEXT_PREP_SECONDS`, implicit 1800 oficial), cronometru afișat;
   nu ocupă locul de sesiune. Candidatul intră în coadă pentru sală când
   apasă butonul, oricând; depășirea limitei se marchează (overtime), fără
   mutare forțată.
3. **Coadă pentru sală** (gate abia acum; loc în coadă afișat; admitere
   niciodată automată, sesiunea în curs neatinsă), apoi **intrare**:
   copiile analizei scrise + fișa ajung la comisie (`context_summary`).
4. **Deschidere formală** (președinta): anunță înregistrarea audio-video
   obligatorie, structura în 3 părți și că nu se dă feedback pe parcurs.
5. **Partea 1 — prezentare** (rezumatul fișei + dialog).
6. **Partea 2 — susținerea orală a analizei textului**; comisia întreabă
   din text, din analiza scrisă și din prezentare.
7. **Partea 3 — speță de etică citită de comisie** (`GET /api/ethics-case`).
8. **Deliberare** (simulator: așteptare + raport imediat; în probă
   rezultatele se publică online), apoi **ecranul de raport**: nota finală =
   media aritmetică a notelor estimate ale celor 5 membri (afișate individual),
   admis/respins față de pragul 7, defalcare 20/40/40, **transcriptul complet**
   al conversației cu marcaje de etapă și **justificare per criteriu** cu citate
   exacte din răspunsurile candidatului (puncte tari, riscuri, exerciții).
   Etichetat explicit: estimare euristică de antrenament, nu rezultat oficial.
   Backend: `rationale` + `transcript` + `members` în răspunsul `/api/report`
   (transcriptul real ElevenLabs/frontend, nu întrebările de rezervă);
   frontend: `frontend/report.js`, folosit de sala principală și pagina Anam.

Timpi: `REALISTIC_TIMING` în `content.py`, expuși în `/api/config`. Oficial e
doar pregătirea scrisă de 30 min; restul e ritm de simulator (SOURCES.md).
Bănci de antrenament originale: 160 de texte la prima vedere, 60 de spețe de
etică cu răsturnări. Sala de așteptare din frontend e o scenă CSS/SVG generică
de instituție juridică, nu interiorul real INM.

Rămâne neverificat live: agentul ElevenLabs respectând deschiderea formală /
fără-feedback / susținerea neîntreruptă, și comutarea automată a feței la
tranzițiile de etapă (azi butoane/director).
