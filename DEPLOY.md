# Deploy Comisia (fără LiveKit)

Un singur serviciu Docker servește frontendul și API-ul. Apelul audio/video
merge direct din browser la Anam; serverul doar emite tokenuri de sesiune,
ține coada și calculează raportul. Deepgram transcrie răspunsurile, cu ElevenLabs
Scribe ca rezervă. Varianta Anam + ElevenLabs nu cere LiveKit sau Simli.

## Variabile de mediu (în platforma de deploy, niciodată în cod)

Obligatorii pentru live:

- `COMISIA_MOCK=0`
- `COMISIA_ACCESS_CODE=<un cod lung, ales de tine>` pentru testarea privată.
  Browserul cere o parolă (utilizatorul poate fi orice, parola e codul). La
  lansarea publică se lasă gol și se configurează Stripe.
- `ANAM_API_KEY=...`
- `ELEVENLABS_API_KEY=...`
- `COMISIA_ANAM_AVATAR_PSIHOLOG=...`, `COMISIA_ANAM_AVATAR_JUDECATOR_CIVIL=...`,
  `COMISIA_ANAM_AVATAR_PRESEDINTE=...`, `COMISIA_ANAM_AVATAR_PROCUROR=...`,
  `COMISIA_ANAM_AVATAR_PROFESOR=...` (membru fără ID = poster, fără față live)
- `COMISIA_ELEVEN_AGENT_PSIHOLOG=...`, `COMISIA_ELEVEN_AGENT_JUDECATOR_CIVIL=...`,
  `COMISIA_ELEVEN_AGENT_PRESEDINTE=...`, `COMISIA_ELEVEN_AGENT_PROCUROR=...`,
  `COMISIA_ELEVEN_AGENT_PROFESOR=...`
- `OPENROUTER_API_KEY=...` — modelul de text (`meta/muse-ember-1.1`) care formulează
  reacțiile comisiei, notează interviul și citește pozele cu notițe. Fără cheie, întrebările
  sunt cele de rezervă, iar nota e doar o estimare după cuvinte-cheie.
- `DEEPGRAM_API_KEY=...` — transcrie răspunsurile. Cheia trebuie creată cu rolul
  **Member**; altfel se folosește ElevenLabs.

Opționale: `COMISIA_MAX_CONCURRENT_SESSIONS=1` (implicit),
`COMISIA_TEXT_PREP_SECONDS=1800` (implicit, timpul oficial).

Avatarurile live sunt realizate pe fundal verde. Pagina decupează fundalul și
plasează fiecare personaj între imaginea sălii și masa comisiei. ID-urile
avatarurilor folosite la test se află în `.env` local. Copiază-le în variabilele
platformei de deploy.

Portul și hostul sunt rezolvate automat: platforma dă `PORT`, imaginea
ascultă pe `0.0.0.0`. `/api/health` răspunde fără parolă, pentru healthcheck.

## Identitatea operatorului și proxy-ul

- `COMISIA_LEGAL_NAME` este denumirea juridică a operatorului, afișată în
  subsol și în paginile legale. Implicit apare „Memento Media”.
- `COMISIA_LEGAL_DETAILS` conține forma juridică, CUI, numărul din registrul
  comerțului și sediul, pe un singur rând. Completează datele reale înaintea
  lansării. Verifică și paginile `/termeni`, `/confidentialitate`, `/cookies`
  și `/contact`.
- `COMISIA_PROXY_HOPS=0` (implicit) înseamnă că nu avem un proxy de încredere
  înaintea serverului. Configurează `1` dacă platforma adaugă adresa clientului
  la `X-Forwarded-For`, sau `2` pentru două proxy-uri care fac același lucru.
  Serverul trebuie să fie accesibil exclusiv prin acele proxy-uri. Înainte de
  lansare, accesează `/api/health` din două rețele diferite și verifică adresa
  `ip` din răspuns, inclusiv trimițând un `X-Forwarded-For` fals. Aceasta trebuie
  să fie adresa reală a vizitatorului, nu valoarea introdusă manual.

## Pași (Render / Railway / Fly.io, similar)

1. Împinge codul curent pe GitHub (fără `.env`, fără chei — `.gitignore` le
   exclude deja). Atenție: commit-urile locale recente trebuie împinse întâi,
   altfel platforma construiește o versiune veche.
2. Creează un serviciu web din repo; platforma detectează `Dockerfile`-ul.
3. Setează variabilele de mai sus în dashboard-ul platformei.
4. Deploy, apoi deschide URL-ul. Dacă ai configurat codul de acces, browserul
   cere parola. Verifică `GET /api/health` și răspunsul cu `"ok": true`.

## Limite cinstite

- O singură instanță: coada și biletele sunt în memorie; la restart se pierd
  sesiunile în curs. Nu scala la mai multe instanțe fără stare partajată.
- Codul de acces e o parolă comună, bună pentru testeri cunoscuți. Pentru vânzare
  folosește plata Stripe (mai jos) și lasă `COMISIA_ACCESS_CODE` gol.
- Planul gratuit Anam taie sesiunile la ~3 minute; asta e limita planului,
  nu a arhitecturii.

## Plata prin Stripe

### Conturi Firebase

Proiectul dedicat `comisia-inm-app-2026` are autentificarea Google și e-mail/parolă activată. Configurația web publică se află în `src/comisia_live/firebase_project.py`. Pentru alt proiect, setați `COMISIA_FIREBASE_CONFIG` la obiectul JSON Firebase cu `apiKey`, `authDomain`, `projectId` și `appId`. Nu este necesară o cheie privată de service account.

Pentru autentificarea Google pe domeniul public, adăugați domeniul real, fără protocol sau cale, în [Firebase Authentication → Settings → Authorized domains](https://console.firebase.google.com/project/comisia-inm-app-2026/authentication/settings). Local, folosiți `http://localhost:8765/`. Parolele sunt gestionate de Firebase, iar Comisia validează tokenul și emite o sesiune HttpOnly. Conturile și soldurile sunt păstrate în registru (Firestore, mai jos).

1. `STRIPE_SECRET_KEY` — cheia din Stripe (întâi cea de test, `sk_test_...`).
2. `COMISIA_PUBLIC_URL` — adresa site-ului, de exemplu `https://comisia.ro`.
3. Registrul simulărilor plătite stă în **Firestore**, baza `(default)` din proiectul
   `comisia-inm-app-2026`, în `europe-west3` (Frankfurt), cu protecție la ștergere.
   Regulile Firestore refuză orice acces din browser; scrie doar serverul.
   - În Firebase → Project settings → Service accounts → **Generate new private key**.
     Copiază fișierul JSON doar pe server (de exemplu `/srv/comisia/firestore-key.json`,
     `chmod 600`), niciodată în repo sau în imagine.
   - `COMISIA_FIRESTORE_PROJECT=comisia-inm-app-2026` și
     `GOOGLE_APPLICATION_CREDENTIALS=/run/secrets/firestore-key.json` (calea din container;
     montează fișierul cu `-v /srv/comisia/firestore-key.json:/run/secrets/firestore-key.json:ro`).
   - Fără Firestore, `COMISIA_DATA_DIR` pe un disc permanent ține registrul într-un fișier SQLite
     (varianta pentru dezvoltare locală).
   - Testele rulează aceleași reguli pe ambele registre: `COMISIA_TEST_LEDGER=memory` (Firestore
     simulat) sau `COMISIA_TEST_LEDGER=firestore` cu cheia și proiectul setate (colecții de test,
     șterse la final).
4. În Stripe, la Webhooks, adaugă `<adresa>/api/billing/webhook` cu evenimentele
   `checkout.session.completed` și `checkout.session.async_payment_succeeded`, apoi
   pune secretul lui în `STRIPE_WEBHOOK_SECRET`.

Fiecare client cumpără după autentificare și vede simulările disponibile în cont, inclusiv de pe alte dispozitive. Codurile vechi se asociază o singură dată unui cont din panoul de prețuri. Codul rămâne pe chitanță pentru identificarea achiziției. Simulări oferite fără plată:
`py -3.12 tools/give_sessions.py 1` (rulat pe server). Rambursările se fac din Stripe;
ele nu retrag singure simulările rămase. Proba gratuită e legată de browser, cu cel mult
un număr limitat de la aceeași adresă IP și `COMISIA_TRIALS_PER_DAY` în total.

## Verificări înainte de lansare

1. Configurează domeniul public și certificatul HTTPS. Folosește originea exactă
   a site-ului în `COMISIA_PUBLIC_URL`, fără cale sau bară la sfârșit.
2. Verifică registrul Firestore: o simulare oferită cu `tools/give_sessions.py` apare
   în colecția `codes`. Rulează o singură instanță a serverului (coada și interviurile
   sunt în memorie).
3. Configurează proxy-ul conform instrucțiunilor de mai sus și verifică limitele
   probelor gratuite.
4. Completează identitatea operatorului și confirmă politica de păstrare a
   datelor cu furnizorii de AI și de găzduire. Revizuiește paginile legale.
5. Testează Stripe cu cheile de test, webhook-ul și confirmarea plății; activează
   trimiterea chitanțelor. Verifică autentificarea Google și e-mail/parolă pe domeniul public, acceptarea termenilor și faptul că soldul cumpărat apare doar în contul care a efectuat plata.
   Configurează `COMISIA_SMTP_HOST`, `COMISIA_SMTP_PORT` (465 sau 587),
   `COMISIA_SMTP_FROM`, `COMISIA_SMTP_USER` și `COMISIA_SMTP_PASSWORD`, apoi
   verifică formularul `/retragere` cu o achiziție de test. Clientul și operatorul
   primesc o confirmare prin e-mail; declarația este păstrată în colecția
   `withdrawals` din Firestore. Rambursarea și ajustarea simulărilor se
   gestionează manual. Dacă expedierea eșuează, cererea rămâne în registru;
   verifică în consola Firebase declarațiile cu `acknowledged` sau `operator_notified`
   fals și confirmă-le fără întârziere. Confirmările trimise nu declanșează automat
   o rambursare.
6. Verifică planurile, limitele și creditele Anam, ElevenLabs, Deepgram și
   OpenRouter. Rulează un interviu live complet pe desktop și pe telefon și
   măsoară latența evaluării.
7. Înlocuiește cheile de test sau expuse în alte locuri, configurează cheia Stripe
   live, webhook-ul live și lasă `COMISIA_ACCESS_CODE` gol. Confirmă că pagina
   principală și paginile de contact, termeni, confidențialitate, cookie-uri,
   retragere, `robots.txt` și `sitemap.xml` sunt accesibile.
