import { AnamSeatManager } from "./anam.js";

// [id, etichetă, asset] — componența reală: psiholog, 2 judecători,
// procuror, profesor universitar.
const MEMBERS = [
  ["psiholog", "Ana Enache · Psiholog", "psiholog"],
  ["judecator-civil", "Mara Ionescu · Judecător", "judecator-civil"],
  ["presedinte", "Elena Vasilescu · Judecător, președinte", "presedinte"],
  ["procuror", "Andrei Petrescu · Procuror", "procuror"],
  ["profesor", "Victor Stan · Profesor universitar", "membru-tacut"],
];

const seatsEl = document.querySelector("#seats");
const controlsEl = document.querySelector("#controls");
const statusEl = document.querySelector("#status");
const bannerEl = document.querySelector("#banner");
const logEl = document.querySelector("#log");
let gateTicket = null;
let config = {};
let unseenText = null;
let usedTextIds = [];
let prepInterval = null;
let notesPhotoId = null;

function log(text) {
  const line = document.createElement("div");
  line.className = "line";
  line.innerHTML = "<p></p>";
  line.querySelector("p").textContent = text;
  logEl.appendChild(line);
  logEl.scrollTop = logEl.scrollHeight;
}

seatsEl.innerHTML = MEMBERS.map(([id, label, asset]) => `
  <article class="seat" data-seat="${id}">
    <img class="loop-img" src="assets/${asset}.jpg" alt="${label}" />
    <div class="avatar-slot"></div>
    <span class="tag">${label}</span>
  </article>`).join("");

const anam = new AnamSeatManager({
  getSeat: (id) => {
    const el = document.querySelector(`[data-seat="${id}"]`);
    if (!el) return null;
    return {
      slot: el.querySelector(".avatar-slot"),
      show: () => el.classList.add("avatar-on"),
      hide: (remove) => {
        el.classList.remove("avatar-on");
        if (remove) window.setTimeout(() => el.querySelector(".avatar-slot").replaceChildren(), 250);
      },
    };
  },
  onTranscript: (evt) => log(`${evt.role}: ${evt.content}`),
  onFallback: (id, reason) => log(`${id}: fără față Anam (${reason}), rămâne pe imagine.`),
  onToolSwitch: (id) => start(id),
  onClosed: (reason) => { statusEl.textContent = `Sesiune închisă (${reason})`; },
  onError: (error) => log(`Eroare: ${error.message || error}`),
});

async function ensureGate() {
  if (config.mock || gateTicket) return gateTicket;
  const res = await fetch("/api/session/acquire", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_id: `anam-test-${Date.now()}` }),
  });
  const data = await res.json();
  if (!data.admitted) {
    log(`Comisia e ocupată (locul ${data.position} în coadă). Reîncearcă mai târziu.`);
    return null;
  }
  gateTicket = data.ticket_id;
  window.setInterval(() => {
    fetch("/api/session/heartbeat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ticket_id: gateTicket }),
    }).catch(() => {});
  }, 10000);
  return gateTicket;
}

async function start(memberId) {
  const ticket = await ensureGate();
  if (!config.mock && !ticket) return;
  statusEl.textContent = `Pornesc ${memberId}…`;
  const result = await anam.switchTo(memberId, { ticketId: ticket });
  statusEl.textContent = result.fallback
    ? `${memberId}: fallback pe imagine`
    : result.ok
      ? `${memberId}: ${result.mock ? "MOCK (client fals)" : "live"}`
      : `${memberId}: eroare`;
}

controlsEl.innerHTML =
  MEMBERS.map(([id, label]) => `<button type="button" data-start="${id}">Vorbește: ${label.split(" ·")[0]}</button>`).join("") +
  `<button type="button" id="stopBtn">Oprește</button>` +
  `<button type="button" id="reportBtn">Raport 20/40/40</button>`;
controlsEl.addEventListener("click", (event) => {
  const id = event.target.dataset?.start;
  if (id) start(id);
  if (event.target.id === "stopBtn") {
    anam.stop();
    statusEl.textContent = "Oprit";
  }
  if (event.target.id === "reportBtn") showReport();
});

fetch("/api/config")
  .then((r) => r.json())
  .then((data) => {
    config = data;
    const missing = data.anam?.missing || [];
    if (data.mock) {
      bannerEl.hidden = false;
      bannerEl.textContent =
        "MOD MOCK: client Anam fals, etichetat MOCK ANAM. Nicio sesiune live, niciun minut consumat. " +
        "Pentru live: COMISIA_MOCK=0 + ANAM_API_KEY + ELEVENLABS_API_KEY în .env (vezi README).";
      statusEl.textContent = "Mock pregătit";
    } else if (missing.length) {
      bannerEl.hidden = false;
      bannerEl.textContent = `Live blocat: lipsesc ${missing.join(", ")} în .env pe server.`;
      statusEl.textContent = "Chei lipsă";
    } else {
      statusEl.textContent = "Live pregătit — apasă un membru";
    }
    const ready = Object.entries(data.anam?.members || {})
      .filter(([, has]) => has).map(([id]) => id);
    log(`Fețe Anam disponibile acum: ${ready.join(", ") || "niciuna"}. Restul: fallback.`);
  })
  .catch(() => { statusEl.textContent = "Pornește token serverul mai întâi"; });

async function showReport() {
  await anam.stop();
  statusEl.textContent = "Calculez raportul în backend…";
  const res = await fetch("/api/report", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      ticket_id: gateTicket,
      transcript: anam.transcript.map((l) => ({ role: l.role, message: l.content })),
      text_notes: document.querySelector("#prepNotes")?.value || "",
      notes_photo_id: notesPhotoId || "",
    }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) { log(`Raport eșuat: ${data.error || res.status}`); return; }
  const r = data.report;
  log(`RAPORT (${data.source}): motivație ${r.motivation}/20 · aptitudini ${r.aptitude}/40 · ` +
      `etică ${r.ethics}/40 · total ${r.total}/100 · notă ${r.grade} · ${r.passed ? "peste pragul 7" : "sub pragul 7"}`);
  if (r.notes_photo?.received) log(`Poza notițelor: primită, OCR ${r.notes_photo.ocr_status} (folosită doar la scor).`);
  if (r.text_analysis) {
    const t = r.text_analysis;
    log(`Analiza textului: structură ${t.structure}/10 · gândire critică ${t.critical_thinking}/10 · ` +
        `realitate socială ${t.social_reality}/10 · total ${t.total}/${t.max}`);
    (t.feedback || []).forEach((f) => log(`Text: ${f}`));
  }
  (r.risks || []).forEach((risk) => log(`Risc: ${risk}`));
  (r.exercises || []).forEach((ex) => log(`Exercițiu: ${ex}`));
  statusEl.textContent = "Raport gata";
}

// --- Poza notițelor: cameră/fișier -> preview -> upload backend (doar scor) ---
const notesPhotoInput = document.querySelector("#notesPhotoInput");
const notesPhotoPreview = document.querySelector("#notesPhotoPreview");
const notesPhotoStatus = document.querySelector("#notesPhotoStatus");
notesPhotoInput?.addEventListener("change", () => {
  const file = notesPhotoInput.files?.[0];
  notesPhotoId = null;
  if (!file) return;
  if (!file.type.startsWith("image/")) { notesPhotoStatus.textContent = "Fișierul trebuie să fie o imagine."; return; }
  const reader = new FileReader();
  reader.onload = async () => {
    notesPhotoPreview.src = reader.result;
    notesPhotoPreview.hidden = false;
    notesPhotoStatus.textContent = "Încarc poza notițelor…";
    try {
      const res = await fetch("/api/notes-photo", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ image_data_url: reader.result, filename: file.name }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || res.status);
      notesPhotoId = data.notes_photo.photo_id;
      notesPhotoStatus.textContent = "Poza notițelor a fost primită. Comisia nu o vede; e folosită doar la scor, după interviu.";
    } catch (error) {
      notesPhotoStatus.textContent = `Poza nu a putut fi încărcată: ${error.message}. Poți tasta notițele în schimb.`;
    }
  };
  reader.readAsDataURL(file);
});

// --- Text la prima vedere: extragere -> pregătire cu cronometru -> oral ---
const prepBox = document.querySelector("#prepBox");
const prepTimerEl = document.querySelector("#prepTimer");
const unseenTextEl = document.querySelector("#unseenText");
const unseenMetaEl = document.querySelector("#unseenMeta");
const prepNotesEl = document.querySelector("#prepNotes");

function fmtClock(totalSeconds) {
  const m = Math.floor(totalSeconds / 60);
  const sec = String(totalSeconds % 60).padStart(2, "0");
  return `${m}:${sec}`;
}

async function drawText() {
  await anam.stop();
  const exclude = usedTextIds.join(",");
  const res = await fetch(`/api/unseen-text${exclude ? `?exclude=${exclude}` : ""}`);
  const data = await res.json().catch(() => ({}));
  if (!res.ok || !data.text) { log("Nu am putut extrage textul."); return; }
  unseenText = data.text;
  usedTextIds.push(unseenText.id);
  unseenTextEl.textContent = `„${unseenText.text}”`;
  unseenMetaEl.textContent =
    `${unseenText.kind} · ${unseenText.title} · teme: ${(data.themes || []).join(", ")} · ` +
    `criterii: ${(data.criteria || []).map((c) => c.label).join(" / ")}`;
  prepNotesEl.value = "";
  notesPhotoId = null; if (notesPhotoPreview) notesPhotoPreview.hidden = true; if (notesPhotoInput) notesPhotoInput.value = "";
  prepBox.hidden = false;
  prepNotesEl.focus();
  let remaining = data.prep_seconds || config.text_prep_seconds || 600;
  prepTimerEl.hidden = false;
  prepTimerEl.textContent = `Pregătire: ${fmtClock(remaining)}`;
  statusEl.textContent = "Pregătire în scris — comisia așteaptă"; setStage("2/3 text la prima vedere (pregătire în scris)");
  log(`Text extras (${unseenText.kind}). Ai ${fmtClock(remaining)} de pregătire.`);
  window.clearInterval(prepInterval);
  prepInterval = window.setInterval(() => {
    remaining -= 1;
    prepTimerEl.textContent = `Pregătire: ${fmtClock(Math.max(0, remaining))}`;
    if (remaining <= 0) presentOrally(true);
  }, 1000);
}

async function presentOrally(auto = false) {
  window.clearInterval(prepInterval);
  prepTimerEl.textContent = "Pregătire încheiată";
  if (!unseenText) return;
  // Doar textul extras intră în context_summary; notițele rămân private
  // în timpul interviului și merg doar la /api/report pentru scor.
  anam.setUnseenTextContext(unseenText);
  log(auto
    ? "Timpul de pregătire a expirat. Președinta cere susținerea orală."
    : "Prezentare orală: președinta deschide faza de susținere a analizei.");
  await start("presedinte");
}

document.querySelector("#drawTextBtn")?.addEventListener("click", drawText);
document.querySelector("#presentBtn")?.addEventListener("click", () => presentOrally(false));

// --- Flux realist: fișă -> deschidere -> etape -> deliberare -> raport ---
const stageEl = document.querySelector("#stageTracker");
function setStage(label) { if (stageEl) stageEl.textContent = `Etapa: ${label}`; }
document.querySelector("#startInterviewBtn")?.addEventListener("click", async () => {
  const sheet = Object.fromEntries(new FormData(document.querySelector("#sheetForm")).entries());
  anam.setPresentationSheet(sheet);
  setStage("1/3 prezentare (deschidere formală: înregistrare, structură, fără feedback)");
  log(config.formal_opening || "Deschidere formală a președintei.");
  await start("presedinte");
});
document.querySelector("#ethicsBtn")?.addEventListener("click", async () => {
  const res = await fetch("/api/ethics-case");
  const data = await res.json().catch(() => ({}));
  if (!data.case) { log("Nu am putut extrage speța."); return; }
  const box = document.querySelector("#ethicsCase");
  box.hidden = false; box.textContent = data.case.text;
  anam.setEthicsContext(data.case);
  setStage("3/3 speță de etică (extrasă acum)");
  log(`${data.transition || "Partea a treia."} ${data.case.text}`);
  await start("presedinte");
});
document.querySelector("#deliberateBtn")?.addEventListener("click", async () => {
  await anam.stop();
  setStage("deliberare — comisia s-a retras, candidatul așteaptă");
  log(config.transitions?.deliberare || "Comisia se retrage pentru deliberare.");
  const timerEl = document.querySelector("#delibTimer");
  let remaining = config.deliberation_seconds ?? 120;
  timerEl.hidden = false;
  const tick = () => { timerEl.textContent = `Deliberare: ${fmtClock(Math.max(0, remaining))}`; };
  tick();
  const iv = window.setInterval(async () => {
    remaining -= 1; tick();
    if (remaining <= 0) {
      window.clearInterval(iv);
      setStage("final — raport");
      log(config.transitions?.final || "Deliberarea s-a încheiat.");
      await showReport();
    }
  }, 1000);
});
