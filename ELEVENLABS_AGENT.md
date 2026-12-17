# ElevenLabs — Comisia

- Agent creat: `Comisia INM - simulator interviu`
- Agent ID: completat local, nu se comite
- Limbă: română (`ro`)
- Voce agent/președinte: Ioana Alexandra - Professional Voice (``)
- Primul mesaj: „Bună ziua. Luați loc. Sunt Elena Vasilescu, președinta comisiei. Vă rugăm să vă prezentați și să ne spuneți de ce doriți să deveniți magistrat.”

## Voci selectate pentru cei șase membri

| Membru | Voce ElevenLabs | Voice ID |
|---|---|---|
| Ana Enache, psiholog | Mirela | `` |
| Mihai Dumitrescu, judecător penal | LIVOX Resonance – Deep & Warm | `` |
| Elena Vasilescu, președinte | Ioana Alexandra - Professional Voice | `` |
| Andrei Petrescu, procuror | Cornel | `` |
| Mara Ionescu, judecător civil | Andreea - Expressive narrator | `` |
| Victor Stan, membru tăcut | Paul - Calm Romanian from Transylvania | `` |

Notă: vocea Amalia a fost respinsă pentru agent deoarece are live moderation activată; de aceea președinta folosește Ioana Alexandra.

Agentul ElevenLabs este prototipul vocal rapid, cu o singură voce. Varianta completă cu șase voci comutate de regizor este codul LiveKit din acest folder și mai are nevoie de cheile LiveKit, Deepgram, ElevenLabs API, LLM și, pentru lip-sync, Simli.

## Buget strict test: maximum 5 USD total

- Nu se cumpără planuri plătite pentru test fără aprobare explicită.
- Fiecare agent ElevenLabs are conversația limitată la maximum 720 secunde.
- Testul vocal se face întâi în ElevenLabs, fără Simli și fără avatar live plătit.
- Varianta LiveKit/Deepgram/Simli rămâne în cod, dar nu se pornește pe servicii plătite până nu verificăm costul real și rămânem sub plafonul de 5 USD.
- Cei șase membri sunt agenți separați în ElevenLabs, fiecare cu voce diferită, legați prin transferuri între ei. ID-urile sunt în `elevenlabs-agents.json`.
