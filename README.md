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
- Câte un `COMISIA_ANAM_AVATAR_<MEMBRU>` și un `COMISIA_ELEVEN_AGENT_<MEMBRU>` pentru `PSIHOLOG`, `JUDECATOR_CIVIL`, `PRESEDINTE`, `PROCUROR` și `PROFESOR`.
- În ElevenLabs, fiecare agent folosește româna, intrare audio PCM la 16 kHz, prima replică `{{first_line}}` și variabilele `{{context_summary}}` și `{{director_instruction}}` în prompt.

```powershell
powershell -ExecutionPolicy Bypass -File .\start.ps1
```

Deschide aceeași adresă, selectează **Intrați cu microfonul** și permite accesul la microfon. Scriptul încarcă fișierul local de configurare la pornire. Pe Linux, cu mediul deja exportat, comanda este `PYTHONPATH=src python3 -m comisia_live.token_server`.

Pentru o probă scurtă, deschide [testul cu Ana și Andrei](http://127.0.0.1:8765/anam-test.html?pair). Apasă **Vorbește: Ana Enache**, răspunde, apoi selectează **Vorbește: Andrei Petrescu**. Serverul autorizează fiecare sesiune la cerere. **Oprește** eliberează locul în sală.

## Desfășurarea interviului

1. Candidatul completează fișa, extrage textul la prima vedere și pregătește analiza în scris. Cronometrul pornește de la 30 de minute. Candidatul poate termina pregătirea mai devreme.
2. La intrarea în proba vocală, serverul alocă un loc sau înscrie candidatul în coadă. La intrarea în sală fișa și notițele însoțesc conversația.
3. Președinta deschide interviul. Directorul alege pe rând membrii comisiei și conduce cele trei părți: prezentarea și motivația, susținerea analizei textului și speța de etică. Membrii pot cere clarificări. La etică, speța se citește înainte de a introduce schimbarea de situație.
4. După deliberare, raportul reunește stenograma, notele estimate ale membrilor și justificările pe criterii. Ponderile sunt 20 de puncte pentru motivație, 40 pentru aptitudini și 40 pentru etică.

## Cum se schimbă membrul care vorbește

Browserul comunică cu un singur serviciu Python pentru admitere, deciziile directorului, autorizarea fețelor și raport. Microfonul și fluxul audio-video folosesc SDK-ul Anam în browser. Fiecare loc din sală are un avatar Anam și un agent ElevenLabs. Membrii care ascultă folosesc animații locale.

La finalul unui răspuns vocal, directorul poate anticipa următorul membru. Acesta își poate formula întrebarea cât timp conversația curentă se încheie. La predarea cuvântului, aplicația folosește formularea pregătită dacă răspunsul final și decizia directorului încă se potrivesc. Altfel, membrul deschide cu întrebarea directorului. Autorizarea următoarei fețe poate rula în paralel cu închiderea sesiunii precedente. Pornirea fluxului următor așteaptă eliberarea celui vechi.

La fiecare schimbare de membru se stabilește o conexiune media nouă. Timpul până la prima replică depinde și de Anam, ElevenLabs și rețea. Directorul păstrează o pauză de gândire când candidatul pare să-și fi început răspunsul. La pierderea vocii, candidatul poate răspunde în scris la întrebarea curentă.

## Operare și verificare

- **Deploy** — un singur serviciu Docker, cu mediul configurat pe platformă și `COMISIA_ACCESS_CODE` pentru accesul public. Instrucțiuni în [DEPLOY.md](DEPLOY.md).
- **Înlocuirea unui avatar** — creează avatarul în Anam, setează ID-ul nou în mediul local și pe platforma de deploy, apoi repornește serviciul. Fotografia sursă pentru Mara este în [tools/avatar-sources/mara.jpg](tools/avatar-sources/mara.jpg). Alinierea peste scaun și măștile se generează din imaginea landscape returnată de Anam cu [tools/fit_avatars.py](tools/fit_avatars.py).
- **Coada** — `COMISIA_MAX_CONCURRENT_SESSIONS` controlează numărul de candidați simultani. Coada și starea directorului sunt în memoria procesului. `GET /api/health` verifică serverul, iar `GET /api/config` arată furnizorul și locurile configurate.
- **Teste** — cu `pytest` instalat, rulează `python -m pytest -q`. În PowerShell, testele JavaScript se rulează cu `node --test (Get-ChildItem frontend/*.test.mjs).FullName`, iar în Bash cu `node --test frontend/*.test.mjs`. În demo, pagina [de simulare vocală](http://127.0.0.1:8765/?simulare) folosește clienți falși și acceptă răspunsuri prin `window.__comisiaSay("…")`.
- **Alte integrări** — `COMISIA_FACE_PROVIDER=simli` activează calea alternativă Simli cu agenții ElevenLabs. Integrarea istorică LiveKit are un worker Python separat și dependențele din `requirements-live.txt`. Pentru configurația implicită Anam pornește doar serverul de mai sus.
