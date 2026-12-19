# Deploy Comisia (fără LiveKit)

Un singur serviciu Docker servește frontendul și API-ul. Apelul audio/video
merge direct din browser la Anam; serverul doar emite tokenuri de sesiune,
ține coada și calculează raportul. Nu ai nevoie de LiveKit, Deepgram sau Simli
pentru varianta Anam + ElevenLabs.

## Variabile de mediu (în platforma de deploy, niciodată în cod)

Obligatorii pentru live:

- `COMISIA_MOCK=0`
- `COMISIA_ACCESS_CODE=<un cod lung, ales de tine>` — fără el, oricine are
  linkul poate consuma minute Anam/ElevenLabs pe contul tău. Cu el, browserul
  cere o parolă (utilizatorul poate fi orice, parola e codul).
- `ANAM_API_KEY=...`
- `ELEVENLABS_API_KEY=...`
- `COMISIA_ANAM_AVATAR_PSIHOLOG=...`, `COMISIA_ANAM_AVATAR_JUDECATOR_CIVIL=...`,
  `COMISIA_ANAM_AVATAR_PRESEDINTE=...`, `COMISIA_ANAM_AVATAR_PROCUROR=...`,
  `COMISIA_ANAM_AVATAR_PROFESOR=...` (membru fără ID = poster, fără față live)
- `COMISIA_ELEVEN_AGENT_PSIHOLOG=...`, `COMISIA_ELEVEN_AGENT_JUDECATOR_CIVIL=...`,
  `COMISIA_ELEVEN_AGENT_PRESEDINTE=...`, `COMISIA_ELEVEN_AGENT_PROCUROR=...`,
  `COMISIA_ELEVEN_AGENT_PROFESOR=...`

Opționale: `COMISIA_MAX_CONCURRENT_SESSIONS=1` (implicit),
`COMISIA_TEXT_PREP_SECONDS=1800` (implicit, timpul oficial).

Pentru portretul cu privirea înainte al Marei, setează pe platformă
`COMISIA_ANAM_AVATAR_JUDECATOR_CIVIL` la ID-ul avatarului **Mara Ionescu - privire directa**.
Valoarea folosită la test se află în `.env` local. Imaginea Docker include
măștile de aliniere pentru acest avatar.

Portul și hostul sunt rezolvate automat: platforma dă `PORT`, imaginea
ascultă pe `0.0.0.0`. `/api/health` răspunde fără parolă, pentru healthcheck.

## Pași (Render / Railway / Fly.io, similar)

1. Împinge codul curent pe GitHub (fără `.env`, fără chei — `.gitignore` le
   exclude deja). Atenție: commit-urile locale recente trebuie împinse întâi,
   altfel platforma construiește o versiune veche.
2. Creează un serviciu web din repo; platforma detectează `Dockerfile`-ul.
3. Setează variabilele de mai sus în dashboard-ul platformei.
4. Deploy, apoi deschide URL-ul: trebuie să ceară parola (codul de acces),
   apoi să vezi sala de așteptare. Verifică `GET /api/health` → `{"ok": true}`.

## Limite cinstite

- O singură instanță: coada și biletele sunt în memorie; la restart se pierd
  sesiunile în curs. Nu scala la mai multe instanțe fără stare partajată.
- Codul de acces e o parolă comună, bună pentru testeri cunoscuți, nu un cont
  de utilizator. Pentru vânzare trebuie autentificare + plată.
- Planul gratuit Anam taie sesiunile la ~3 minute; asta e limita planului,
  nu a arhitecturii.
