# Comisia

Simulator de interviu în limba română pentru candidații la INM. În sală sunt cinci membri virtuali, fiecare cu propria voce. Candidatul poate susține interviul vocal sau în scris și primește la final stenograma și o evaluare orientativă. Sursele și convențiile de antrenament sunt descrise în [SOURCES.md](SOURCES.md).

## Pornire locală

Pe Windows, din folderul cu `start.ps1`, cu Python 3.12 instalat:

```powershell
powershell -ExecutionPolicy Bypass -File .\start.ps1 demo
```

Deschide [sala de așteptare](http://127.0.0.1:8765/) și alege **Exersați în scris**. Modul demo rulează cu biblioteca standard Python și folosește întrebările directorului local.

Pentru interviul vocal, creează un fișier `.env` din `.env.example` la prima configurare. Dacă ai deja un `.env`, editează-l direct. Completează:

- `COMISIA_MOCK=0`, `COMISIA_FACE_PROVIDER=anam`, `COMISIA_ANAM_ENABLED=1`.
- `ANAM_API_KEY` și `ELEVENLABS_API_KEY`.
- `OPENROUTER_API_KEY`, pentru reacțiile comisiei și evaluare.
- `DEEPGRAM_API_KEY`, pentru transcriere. Cheia are nevoie de rolul **Member**; fără ea se folosește ElevenLabs.
- Câte un `COMISIA_ANAM_AVATAR_<MEMBRU>` și un `COMISIA_ELEVEN_AGENT_<MEMBRU>` pentru `PSIHOLOG`, `JUDECATOR_CIVIL`, `PRESEDINTE`, `PROCUROR` și `PROFESOR`.
- În ElevenLabs, fiecare agent folosește româna, intrare audio PCM la 16 kHz, prima replică `{{first_line}}` și variabilele `{{context_summary}}` și `{{director_instruction}}` în prompt.

```powershell
powershell -ExecutionPolicy Bypass -File .\start.ps1
```

Deschide aceeași adresă, selectează **Intrați cu microfonul** și permite accesul la microfon. Scriptul încarcă fișierul local de configurare la pornire. Pe Linux, cu mediul deja exportat, comanda este `PYTHONPATH=src python3 -m comisia_live.token_server`.

Pentru o probă scurtă, deschide [testul cu Ana și Andrei](http://127.0.0.1:8765/anam-test.html?pair). Apasă **Vorbește: Ana Enache**, răspunde, apoi selectează **Vorbește: Andrei Petrescu**. Pagina există numai pe calculatorul local. Serverul autorizează fiecare sesiune la cerere. **Oprește** eliberează locul în sală.

## Desfășurarea interviului

1. Candidatul completează fișa, extrage textul la prima vedere și pregătește analiza în scris. Cronometrul pornește de la 30 de minute. Candidatul poate termina pregătirea mai devreme.
2. La intrarea în proba vocală, serverul alocă un loc sau înscrie candidatul în coadă. La intrarea în sală fișa și notițele însoțesc conversația. Notițele de pe hârtie se pot încărca la final ca poze; modelul le transcrie, iar candidatul verifică textul.
3. Președinta deschide interviul. Directorul alege pe rând membrii comisiei și conduce cele trei părți: prezentarea și motivația, susținerea analizei textului și speța de etică. Membrii pot cere clarificări. La etică, speța se citește înainte de a introduce schimbarea de situație.
4. În timpul deliberării, un evaluator AI citește tot interviul și dă notele celor cinci membri, cu citate din răspunsuri. Serverul verifică punctajele și citatele. Fără evaluator, nota este o estimare după cuvinte-cheie și raportul spune asta. După deliberare, raportul reunește stenograma, notele estimate ale membrilor și justificările pe criterii. Ponderile sunt 20 de puncte pentru motivație, 40 pentru aptitudini și 40 pentru etică.

## Cum decurge un schimb de replici

Fața live consumă minute, deci este deschisă numai cât membrul rostește replica:

1. Se deschide sesiunea Anam a membrului, cu replica lui gata scrisă. Agentul ElevenLabs îi dă vocea și o rostește.
2. Când replica s-a auzit până la capăt, sesiunea se închide. Cei cinci rămân animați local.
3. Microfonul candidatului merge direct la serviciul de transcriere (Deepgram sau, dacă refuză, ElevenLabs Scribe), cu o legitimație scurtă cerută de la server.
4. La fiecare pauză, directorul simulează pasul următor, iar modelul de text spune dacă ideea este încheiată și formulează reacția: o clarificare de la același membru (cel mult două) sau întrebarea colegului care urmează. Dacă răspunsul continuă, reacția se aruncă.
5. Când candidatul a terminat, se deschide fața membrului care reacționează.

Dacă fața nu pornește, întrebarea apare scrisă și candidatul răspunde tot cu voce. Dacă microfonul sau transcrierea nu merg, răspunsul se tastează. Codul este în `frontend/app.js` (secțiunea „Vocal”), `frontend/listen.js`, `frontend/mic.js` și `src/comisia_live/jurors.py`.

## Operare și verificare

- **Deploy** — un singur serviciu Docker, cu mediul configurat pe platformă și cu plata Stripe sau `COMISIA_ACCESS_CODE` pentru accesul public. Instrucțiuni în [DEPLOY.md](DEPLOY.md).
- **Conturi** — Firebase Authentication (Google și e-mail/parolă) este configurat pentru proiectul Comisia. Cumpărăturile Stripe sunt asociate identificatorului contului și apar după autentificarea de pe orice dispozitiv. Codurile emise anterior pot fi asociate contului; pentru Google Sign-In local folosiți `http://localhost:8765/`.
- **Înlocuirea unui avatar** — omul se filmează pe verde, iar pagina îl pune între sala goală și masă ([frontend/avatar-fit.js](frontend/avatar-fit.js), [frontend/greenscreen.js](frontend/greenscreen.js)). Imaginile sursă sunt în [tools/avatar-sources](tools/avatar-sources): `python tools/make_avatars.py psiholog` creează avatarul și afișează ID-ul de pus în `COMISIA_ANAM_AVATAR_…`; apoi repornește serviciul.
- **Paginile** — `frontend/index.html` și `frontend/pages/*.html`; serverul completează `{{PUBLIC_URL}}`, `{{YEAR}}`, `{{LEGAL_NAME}}` și `{{LEGAL_DETAILS}}`. Se servesc numai aceste pagini, fișierele `.js`/`.css` din `frontend/` și `frontend/public/assets/`.
- **Coada** — `COMISIA_MAX_CONCURRENT_SESSIONS` controlează numărul de candidați simultani. Coada și starea directorului sunt în memoria procesului. `GET /api/health` verifică serverul, iar `GET /api/config` arată furnizorul și locurile configurate.
- **Teste** — cu `pytest` instalat, rulează `python -m pytest -q`. În PowerShell, testele JavaScript se rulează cu `node --test (Get-ChildItem frontend/*.test.mjs).FullName`, iar în Bash cu `node --test frontend/*.test.mjs`. În demo, pagina [de simulare vocală](http://127.0.0.1:8765/?simulare) folosește clienți falși și acceptă răspunsuri prin `window.__comisiaSay("…")`.
- **Alte integrări** — `COMISIA_FACE_PROVIDER=simli` activează calea alternativă Simli cu agenții ElevenLabs. Integrarea istorică LiveKit are un worker Python separat și dependențele din `requirements-live.txt`. Pentru configurația implicită Anam pornește doar serverul de mai sus.
