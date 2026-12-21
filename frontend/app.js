import { leaveLanding, openInitialSection, renderPanel } from "./landing.js";
import { initNavigation, currentEntry, markView, goHome, closePanels } from "./navigation.js";
import { AnamSeatManager } from "./anam.js";
import { HEADS, SQUARES, liveLayers } from "./avatar-fit.js";
import { startKey } from "./greenscreen.js";
import { MicListener, waitForLine } from "./mic.js";
import { AnswerListener, patience, sameWords } from "./listen.js";
import { IdleLoops } from "./loops.js";
import { IMPROVISE_TIMEOUT_MS, acceptLine } from "./improvise.js";
import { renderReport } from "./report.js";
import { mayEnter, openPrices, refreshBilling, setupBilling } from "./billing.js";
import { ensureAccountSession, openAccount } from "./account.js";

// Componența reală (Legea 303/2022): psiholog, doi judecători (președinta
// e unul dintre ei, la centru), procuror, cadru didactic universitar.
const MEMBERS = [
  { id: "psiholog", name: "Ana Enache", role: "Psiholog", pan: -0.8, asset: "psiholog" },
  { id: "judecator-civil", name: "Mara Ionescu", role: "Judecător", pan: -0.4, asset: "judecator-civil" },
  { id: "presedinte", name: "Elena Vasilescu", role: "Judecător, președinta comisiei", pan: 0, asset: "presedinte" },
  { id: "procuror", name: "Andrei Petrescu", role: "Procuror", pan: 0.4, asset: "procuror" },
  { id: "profesor", name: "Victor Stan", role: "Profesor universitar", pan: 0.8, asset: "profesor" },
];

const $ = (selector) => document.querySelector(selector);
const membersEl = $("#members");
const transcriptEl = $("#transcript");
const statusEl = $("#status");
const stageLabel = $("#stageLabel");
const activeLabel = $("#activeLabel");
const questionEl = $("#currentQuestion");
const questionNumber = $("#questionNumber");
const passageEl = $("#passage");
const reportEl = $("#report");
const mockButton = $("#mockButton");
const liveButton = $("#liveButton");
const muteButton = $("#muteButton");
const endButton = $("#endButton");
const returnButton = $("#returnButton");
const leaveQueueButton = $("#leaveQueueButton");
const mockForm = $("#mockForm");
const answerEl = $("#answer");
const captionButton = $("#captionButton");
const deskHintEl = $("#deskHint");
const waitingHallEl = $("#waitingHall");
const waitingTicketEl = $("#waitingTicket");
const queuePositionEl = $("#queuePosition");
const queueWaitEl = $("#queueWait");
const clockEl = $("#sessionClock");
const stenogramEl = $("#stenogram");
const stenogramCountEl = $("#stenogramCount");
const hallNoticeEl = $("#hallNotice");
const sheetForm = $("#stepSheet");
const sheetFieldsEl = $("#sheetFields");
const prepNotesEl = $("#prepNotes");
const prepClockEl = $("#prepClock");

let config = {};
let readyStatus = "";
let activeId = "presedinte";
let prewarmId = null;
let room = null;          // doar calea LiveKit
let micEnabled = true;

// ---------- Holul: sosire -> fișă -> bilet și pregătire -> coadă -> chemare ----------

// Pașii sosirii, în același hol: intro (pagina de intrare), fișa, biletul.
function showStep(step) {
  waitingHallEl.dataset.step = step;
  sheetForm.hidden = step !== "sheet";
  $("#stepPrep").hidden = step !== "prep";
  if (step === "sheet") { leaveLanding(); $("#sheetTitle").focus({ preventScroll: true }); }
  if (step === "prep") { leaveLanding(); }
}

// Sala de așteptare: coada, legătura cu sala și chemarea. La chemare, holul
// se stinge și sala apare; timerul se anulează la orice schimbare de stare,
// ca o conexiune eșuată să nu fie urmată de intrarea în sală.
let entranceTimer;
function setWaiting(state, position = null, waitSeconds = null) {
  window.clearTimeout(entranceTimer);
  hallNoticeEl.hidden = true;
  const queuedNow = state === "queued";
  const entering = state === "called";
  waitingHallEl.classList.toggle("called", entering);
  waitingHallEl.inert = entering;
  if (entering) {
    markView("room", { replace: currentEntry().view === "queue" });
    leaveLanding();
    idleLoops.start();
    const duration = matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 680;
    entranceTimer = window.setTimeout(() => {
      document.body.dataset.phase = "room";
      window.scrollTo(0, 0);
      const target = document.body.dataset.session === "mock" ? answerEl : muteButton;
      const fine = matchMedia("(pointer: fine)").matches && !target.hidden;
      (fine ? target : activeLabel).focus({ preventScroll: true });
    }, duration);
    return;
  }
  if (state === "connecting" || queuedNow) markView("queue");
  document.body.dataset.phase = "hall";
  idleLoops.stop();
  showStep("intro");
  const idle = state === "idle";
  $("#intro").hidden = !idle;
  waitingTicketEl.hidden = idle;
  leaveQueueButton.hidden = !queuedNow;
  queuePositionEl.parentElement.hidden = !queuedNow;
  waitingHallEl.setAttribute("aria-labelledby", idle ? "waitingTitle" : "queueTitle");
  if (idle) {
    window.scrollTo(0, 0);
    document.querySelector(".start:not([hidden])")?.focus({ preventScroll: true });
    return;
  }
  $("#queueMessage").textContent = queuedNow
    ? "Comisia examinează alt candidat. Vă chemăm când se eliberează sala."
    : "Se face legătura cu sala…";
  queuePositionEl.textContent = position ?? "";
  queueWaitEl.textContent = waitSeconds ? `Așteptare estimată: ${formatWait(waitSeconds)}` : "";
  if (state === "connecting") $("#queueTitle").focus({ preventScroll: true });
}

function hallNotice(text) {
  hallNoticeEl.textContent = text;
  hallNoticeEl.hidden = false;
  hallNoticeEl.scrollIntoView({ block: "nearest" });
}

// Sala nu s-a deschis: candidatul rămâne la pregătire, cu analiza păstrată.
function backToPreparation(text) {
  setWaiting("idle");
  markView("prep", { replace: true });
  showStep("prep");
  prepNotesEl.disabled = false;
  $("#prepPhotoInput").disabled = false;
  $("#prepDone").disabled = false;
  $("#prepNotice").textContent = text;
  $("#prepNotice").hidden = false;
  $("#prepWritten").hidden = interview.mode !== "voice";
  $("#prepDone").focus({ preventScroll: true });
}

// Ce controale are candidatul la pupitru, după starea ședinței.
// idle: în hol · mock: răspuns scris · live: microfon · ended: după ședință.
function setSession(state) {
  document.body.dataset.session = state;
  const place = { mock: "În sală", live: "În sală", deliberating: "Deliberare", ended: "Fișă de evaluare" }[state];
  document.title = place ? `${place} · Comisia` : "Comisia · simularea probei de interviu INM";
  if (state === "ended") stenogramEl.open = false;
  stenogramEl.hidden = state === "ended"; // fișa are stenograma completă
  disarmEnd();
  mockForm.hidden = state !== "mock";
  // În sală candidatul nu știe câte întrebări urmează; contorul e doar în scris.
  questionNumber.hidden = state !== "mock";
  muteButton.hidden = state !== "live";
  captionButton.hidden = state !== "live";
  endButton.hidden = !(state === "mock" || state === "live");
  returnButton.hidden = state !== "ended";
  deskHintEl.hidden = state !== "live" && state !== "deliberating";
  if (state === "mock" || state === "live") startClock();
  else stopClock();
}

let clockStart = 0;
let clockTimer = null;
function startClock() {
  if (clockTimer) return;
  clockStart = Date.now();
  clockEl.hidden = false;
  const tick = () => { clockEl.querySelector("time").textContent = fmtClock(Math.floor((Date.now() - clockStart) / 1000)); };
  tick();
  clockTimer = window.setInterval(tick, 1000);
}
function stopClock() {
  if (clockTimer) window.clearInterval(clockTimer);
  clockTimer = null;
}

function fmtClock(totalSeconds) {
  const s = Math.max(0, totalSeconds);
  return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}

// Structura probei: partea curentă luminată, cele trecute marcate.
const PART_ORDER = ["prezentare", "text", "etica"];
function setStage(stage) {
  const current = PART_ORDER.indexOf(stage);
  const finished = stage === "deliberare" || stage === "final";
  stageLabel.querySelectorAll("li").forEach((li, i) => {
    li.classList.toggle("done", finished || (current >= 0 && i < current));
    if (i === current) li.setAttribute("aria-current", "step");
    else li.removeAttribute("aria-current");
  });
}

// Butonul rămâne focalizabil cât comisia formulează.
let canSend = true;
function setCanSend(ready) {
  canSend = ready;
  mockForm.querySelector("button").setAttribute("aria-disabled", String(!ready));
}

// Cititoarele de ecran aud o singură dată întrebarea, nu fiecare fragment.
function announce(text) { $("#announce").textContent = text; }
function alertDesk(text) {
  deskHintEl.hidden = false;
  deskHintEl.textContent = text;
  $("#deskAlert").textContent = text;
}

function setQuestion(text, { waiting = false } = {}) {
  questionEl.textContent = text || "";
  questionEl.classList.toggle("waiting", waiting);
}

function memberById(id) {
  return MEMBERS.find((member) => member.id === id) || MEMBERS.find((m) => m.id === "presedinte");
}

// O singură scenă continuă (comisia-5.webp, din scaunul candidatului).
// Fiecare membru e doar felia lui din aceeași fotografie (seat-*.jpg), în
// care intră avatarul live, aliniat exact pe scaun.
const idleLoops = new IdleLoops();

// Straturile feței Anam (avatar-fit.js): sala goală, omul, masa. Alți furnizori
// nu filmează pe verde: rămân pe tot scaunul.
function fitSeats() {
  if (config.mock || config.face_provider !== "anam") return;
  for (const id of Object.keys(SQUARES)) {
    const el = memberEl(id);
    const slot = el.querySelector(".avatar-slot");
    slot.classList.add("fitted");
    const live = document.createElement("div");
    live.className = "live";
    live.innerHTML = liveLayers(id);
    live.append(slot);
    el.querySelector(".plane").append(live);
  }
}
function renderMembers() {
  $("#roster").innerHTML = MEMBERS.map(({ name, role }) =>
    `<div><dt>${name}</dt><dd>${role}</dd></div>`
  ).join("");
  membersEl.innerHTML = MEMBERS.map((member) => `
    <div class="member" data-member="${member.id}">
      <div class="idle" aria-hidden="true">
        <video muted playsinline preload="none"></video>
        <video muted playsinline preload="none"></video>
      </div>
      <div class="seat">
        <img class="poster" width="410" height="1152" src="assets/seat-${member.asset}.jpg" alt="" aria-hidden="true" />
        <img class="neutral-poster" width="410" height="1152" src="assets/seat-${member.asset}.jpg" alt="" aria-hidden="true" />
        <div class="avatar-slot" aria-hidden="true"></div>
      </div>
      <div class="plane"></div>
    </div>
  `).join("");
  MEMBERS.forEach(({ id }) => idleLoops.add(id, memberEl(id)));
  setActive(activeId, "prezentare");
}

function setActive(id, stage = null, nextId = null) {
  activeId = id;
  prewarmId = nextId && nextId !== id ? nextId : null;
  const active = memberById(id);
  idleLoops.setSpeaker(id);
  document.querySelectorAll(".member").forEach((el) => {
    const isActive = el.dataset.member === id;
    el.classList.toggle("active", isActive);
    if (isActive) el.setAttribute("aria-current", "true");
    else el.removeAttribute("aria-current");
    el.classList.toggle("prewarm", el.dataset.member === prewarmId);
  });
  const role = active.id === "presedinte" ? "Președinta comisiei" : active.role;
  activeLabel.textContent = `${active.name} · ${role}`;
  if (stage) setStage(stage);
}

function memberEl(id) {
  return document.querySelector(`[data-member="${id}"]`);
}

// ---------- Stenograma ----------

let lineCount = 0;
function addLine(speaker, text, kind = "") {
  const line = document.createElement("div");
  const notice = speaker === "Sistem";
  line.className = `line ${notice ? "notice" : kind}`;
  line.innerHTML = `<b></b><p></p>`;
  line.querySelector("b").textContent = speaker;
  line.querySelector("p").textContent = text;
  transcriptEl.appendChild(line);
  transcriptEl.scrollTop = transcriptEl.scrollHeight;
  if (!notice) lineCount += 1;
  stenogramCountEl.textContent = lineCount ? `· ${lineCount} ${lineCount === 1 ? "replică" : lineCount >= 20 ? "de replici" : "replici"}` : "";
  // Anunțurile de sistem nu se pierd în stenogramă: în hol apar sub
  // titlu, în sală în bara de sus.
  if (notice && document.body.dataset.phase === "hall") hallNotice(text);
  else if (notice) statusEl.textContent = text;
}

function clearTranscript() {
  transcriptEl.innerHTML = "";
  lineCount = 0;
  stenogramCountEl.textContent = "";
}

function speakerLine(id) {
  const member = memberById(id);
  return `${member.name} · ${member.role}`;
}

const REPORT_STORAGE = "comisia-report";
let reportSaved = false;
function savedReport() {
  try { return JSON.parse(sessionStorage.getItem(REPORT_STORAGE)); } catch { return null; }
}
function saveReport(report) {
  try { sessionStorage.setItem(REPORT_STORAGE, JSON.stringify({ report, trial: interview.trial })); reportSaved = true; }
  catch { reportSaved = false; }
  $("#lastReport").hidden = !reportSaved;
}
function clearSavedReport() {
  try { sessionStorage.removeItem(REPORT_STORAGE); } catch { /* spațiu indisponibil */ }
  reportSaved = false;
  $("#lastReport").hidden = true;
}

function showReport(report) {
  document.body.dataset.phase = "report";
  markView("report");
  saveReport(report);
  renderReport(reportEl, report);
  const actions = document.createElement("div");
  actions.className = "report-actions";
  const again = document.createElement("button");
  again.type = "button";
  again.className = "btn btn-again";
  const trial = interview.trial;
  again.textContent = trial ? "Continuați cu toată comisia" : "Reluați simularea";
  again.addEventListener("click", async () => {
    if (!await confirmLeave(lossMessage("report", "home"))) return;
    await returnToHall("home");
    markView("home", { replace: true });
    if (trial) openPrices();
  });
  const back = document.createElement("button");
  back.type = "button";
  back.className = "btn";
  back.textContent = "Înapoi la pagina principală";
  back.addEventListener("click", navigateHome);
  const print = document.createElement("button");
  print.type = "button";
  print.className = "btn";
  print.textContent = "Tipăriți / salvați fișa";
  print.addEventListener("click", () => {
    const details = reportEl.querySelector("details");
    if (details) details.open = true;
    window.print();
  });
  actions.append(back, print, again);
  reportEl.append(actions);
}

// ---------- Fețele live (Anam / Simli + agenți ElevenLabs, din browser) ----------

const anam = new AnamSeatManager({
  nameOf: (id) => MEMBERS.find((m) => m.id === id)?.name || "Comisia",
  getSeat: (id) => {
    const el = memberEl(id);
    if (!el) return null;
    return {
      slot: el.querySelector(".avatar-slot"),
      show: () => showAvatar(el),
      hide: (remove) => hideAvatar(el, remove),
      freeze: () => freezeAvatar(el),
    };
  },
  hearsCandidate: false,
  onFallback: (id) => console.info(`${memberById(id).name} nu are față live configurată.`),
  onClosed: (reason, details) => onVoiceClosed(reason, details),
  onError: (error) => onVoiceError(error),
});

// Sesiunea unică (limita furnizorilor de fețe): un singur candidat în sală.
// Restul așteaptă în coadă; nu pornim niciodată peste o sesiune activă.
const clientId = (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random());
let gateTicket = null;
let gateHeartbeatTimer = null;
let gatePollTimer = null;
let queued = false;

// Calea LiveKit: crossfade loop <-> avatar și întârziere audio pentru AV-sync.
const CROSSFADE_MS = 450; // la fel ca --crossfade din CSS
let avSyncMs = 150;
let avatarPresent = false;
const audioGraphs = new Map(); // element audio -> { ctx, delay, panner }

const keys = new Map(); // membru -> desenul care scoate verdele din video-ul lui

// Avatarul intră prin crossfade peste posterul neutru; loopul rămâne dedesubt.
async function showAvatar(memberElement) {
  if (!memberElement) return;
  // O mână ridicată la față ar rămâne tăiată sub bustul live.
  const live = memberElement.querySelector(".avatar-slot")?.firstElementChild;
  await idleLoops.settled(memberElement.dataset.member);
  if (live && !live.isConnected) return;
  const canvas = memberElement.querySelector(".live canvas");
  if (canvas && live) {
    keys.get(memberElement)?.stop();
    const key = startKey(live, canvas, HEADS[memberElement.dataset.member]);
    if (!key) return; // fără WebGL: vocea merge, pe scaun rămâne animația
    keys.set(memberElement, key);
  }
  memberElement.classList.add("avatar-on");
  idleLoops.cover(memberElement.dataset.member, CROSSFADE_MS + 50);
  avatarPresent = true;
  refreshAudioDelay();
}

// La ieșire, avatarul se stinge peste posterul neutru, apoi poza neutră
// se topește înapoi în loop (clasa prewarm/active controlează posterul).
function hideAvatar(memberElement, removeAfter = false) {
  if (!memberElement) return;
  // Omul se așază întâi ca în animație, apoi se topește în ea.
  keys.get(memberElement)?.settle();
  keys.delete(memberElement);
  memberElement.classList.remove("avatar-on");
  idleLoops.uncover(memberElement.dataset.member);
  if (!document.querySelector(".member.avatar-on")) {
    avatarPresent = false;
    refreshAudioDelay();
  }
  if (removeAfter) {
    const old = [...(memberElement.querySelector(".avatar-slot")?.childNodes || [])];
    window.setTimeout(() => {
      // Doar ce era acolo: între timp poate a intrat din nou un avatar.
      old.forEach((node) => node.remove());
    }, CROSSFADE_MS + 400);
  }
}

// Înainte de oprirea sesiunii: ultimul cadru al avatarului rămâne pe loc
// (canvas), ca ieșirea să fie o topire înapoi în bucla comisiei, nu un
// ecran negru când fluxul video se închide.
function freezeAvatar(memberElement) {
  const key = keys.get(memberElement);
  if (key) { key.stop(); return; } // canvas-ul păstrează singur ultimul cadru
  const video = memberElement?.querySelector(".avatar-slot video");
  if (!video || !video.videoWidth) return;
  try {
    const still = document.createElement("canvas");
    still.width = video.videoWidth;
    still.height = video.videoHeight;
    still.getContext("2d").drawImage(video, 0, 0);
    still.className = "avatar-live avatar-still";
    video.after(still);
  } catch {
    // cadrul nu poate fi copiat: ieșirea rămâne doar topirea obișnuită
  }
}


function attachAvatarVideo(track) {
  const slot = memberEl(activeId)?.querySelector(".avatar-slot");
  if (!slot) return;
  const video = track.attach();
  video.className = "avatar-live";
  video.autoplay = true;
  video.playsInline = true;
  video.muted = true; // vocea vine pe track-ul audio, întârziat cu avSyncMs
  slot.replaceChildren(video);
  const memberElement = memberEl(activeId);
  // Așteptăm primul frame real înainte de crossfade, cu timeout de siguranță.
  let shown = false;
  const reveal = () => {
    if (shown) return;
    shown = true;
    showAvatar(memberElement);
    statusEl.textContent = "Avatar live conectat";
  };
  if (typeof video.requestVideoFrameCallback === "function") {
    video.requestVideoFrameCallback(reveal);
  } else {
    video.addEventListener("loadeddata", reveal, { once: true });
  }
  window.setTimeout(reveal, 600);
}

function formatWait(seconds) {
  if (!seconds) return "câteva momente";
  const minutes = Math.ceil(seconds / 60);
  return minutes <= 1 ? "aprox. 1 minut" : `aprox. ${minutes} ${minutes >= 20 ? "de " : ""}minute`;
}

async function gatePost(path, body) {
  await ensureAccountSession();
  const response = await fetch(path, {
    method: "POST",
    signal: AbortSignal.timeout(10000),
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return { ok: response.ok, status: response.status, data: await response.json().catch(() => ({})) };
}

function stopGateTimers() {
  if (gateHeartbeatTimer) window.clearInterval(gateHeartbeatTimer);
  if (gatePollTimer) window.clearTimeout(gatePollTimer);
  gateHeartbeatTimer = null;
  gatePollTimer = null;
}

function startGateHeartbeat() {
  stopGateTimers();
  gateHeartbeatTimer = window.setInterval(async () => {
    if (!gateTicket) return;
    const ticket = gateTicket;
    try {
      const { status } = await gatePost("/api/session/heartbeat", { ticket_id: ticket });
      if (status !== 404 || gateTicket !== ticket) return; // o eroare de rețea trece
      // Locul a expirat: cerem altul, fără să oprim interviul.
      const { ok, data } = await gatePost("/api/session/acquire", { client_id: clientId, interview_id: interview.id });
      if (!ok || !data.ticket_id) return;
      if (gateTicket === ticket) gateTicket = data.ticket_id;
      else await gatePost("/api/session/release", { ticket_id: data.ticket_id });
    } catch { /* încercăm la următorul semnal */ }
  }, 10000);
}

async function releaseGate() {
  stopGateTimers();
  const ticket = gateTicket;
  gateTicket = null;
  queued = false;
  if (ticket) await gatePost("/api/session/release", { ticket_id: ticket }).catch(() => {});
}

// Cere un loc; dacă comisia e ocupată, așteaptă în coadă (poll + heartbeat)
// și rezolvă doar când e admis. Returnează ticketul sau null la anulare.
async function acquireGate() {
  const generation = arrivalGeneration;
  const { ok, data } = await gatePost("/api/session/acquire", { client_id: clientId });
  if (!ok || !data.ticket_id) throw Object.assign(new Error(data.error || "Sala nu este disponibilă"), { pay: data.pay, account: data.account });
  if (generation !== arrivalGeneration) {
    await gatePost("/api/session/release", { ticket_id: data.ticket_id }).catch(() => {});
    return null;
  }
  gateTicket = data.ticket_id;
  if (data.admitted) return gateTicket;
  queued = true;
  liveButton.disabled = true;
  const showQueue = (status) => {
    setWaiting("queued", status.position, status.estimated_wait_seconds);
    statusEl.textContent = `În coadă · locul ${status.position}`;
  };
  showQueue(data);
  return new Promise((resolve, reject) => {
    const schedule = () => { gatePollTimer = window.setTimeout(() => poll().catch((e) => { if (generation === arrivalGeneration) releaseGate(); reject(e); }), 5000); };
    const poll = async () => {
      if (!queued || !gateTicket || generation !== arrivalGeneration) return resolve(null);
      const { ok, data: status } = await gatePost("/api/session/heartbeat", { ticket_id: gateTicket });
      if (!queued || generation !== arrivalGeneration) return resolve(null);
      if (!ok) {
        // Bilet expirat cât așteptam: cerem altul, la coada cozii.
        const again = await gatePost("/api/session/acquire", { client_id: clientId });
        if (!again.ok || !again.data.ticket_id) throw new Error("Sala nu este disponibilă");
        if (!queued || generation !== arrivalGeneration) {
          await gatePost("/api/session/release", { ticket_id: again.data.ticket_id });
          return resolve(null);
        }
        gateTicket = again.data.ticket_id;
        if (again.data.admitted) {
          queued = false;
          return resolve(gateTicket);
        }
        showQueue(again.data);
      } else if (status.admitted) {
        queued = false;
        statusEl.textContent = "E rândul dumneavoastră. Se face legătura…";
        return resolve(gateTicket);
      } else {
        showQueue(status);
      }
      schedule();
    };
    schedule();
    gateCancelResolve = () => resolve(null);
  });
}

let gateCancelResolve = null;

async function connectLive() {
  const generation = arrivalGeneration;
  // Intrarea în sală: abia acum locul în gate (coada pentru sală), apoi
  // tokenul. Pregătirea din sala de așteptare nu ocupă locul. În mock, nimic.
  const config = await fetch("/api/config").then((r) => r.json()).catch(() => ({}));
  if (generation !== arrivalGeneration || config.billing_enabled) return;
  let ticket = null;
  if (!config.mock) {
    statusEl.textContent = "Se verifică dacă sala e liberă…";
    ticket = await acquireGate();
    if (generation !== arrivalGeneration) return;
    if (!ticket) {
      statusEl.textContent = "Ați renunțat la coadă.";
      liveButton.disabled = false;
      setWaiting("idle");
      return;
    }
    setWaiting("connecting");
    startGateHeartbeat();
  }
  statusEl.textContent = "Se face legătura cu sala…";
  const response = await fetch(ticket ? `/api/token?ticket_id=${encodeURIComponent(ticket)}` : "/api/token");
  const data = await response.json();
  if (generation !== arrivalGeneration) return;
  if (!response.ok || data.mock) {
    if (ticket) await releaseGate();
    liveButton.disabled = false;
    setWaiting("idle");
    setSession("idle");
    statusEl.textContent = readyStatus;
    addLine("Sistem", data.mock
      ? "Sala live nu e configurată pe acest server. Puteți exersa în scris, fără microfon."
      : "Interviul vocal nu a putut începe. Încercați din nou sau alegeți exercițiul în scris.");
    return;
  }

  const { Room, RoomEvent, Track } = await import("https://cdn.jsdelivr.net/npm/livekit-client@2/dist/livekit-client.esm.mjs");
  if (generation !== arrivalGeneration) return;
  room = new Room({ adaptiveStream: true, dynacast: true });
  const liveRoom = room;

  room.on(RoomEvent.TrackSubscribed, (track, publication, participant) => {
    if (generation !== arrivalGeneration) return;
    if (track.kind === Track.Kind.Video) {
      attachAvatarVideo(track);
    }
    if (track.kind === Track.Kind.Audio) {
      const audio = track.attach();
      audio.autoplay = true;
      audio.dataset.participant = participant.identity;
      document.body.appendChild(audio);
      applyAudioGraph(audio, memberById(activeId).pan);
    }
  });

  room.on(RoomEvent.TrackUnsubscribed, (track) => {
    if (track.kind === Track.Kind.Video) {
      // Crossfade de ieșire peste posterul neutru, apoi curățăm elementul.
      document.querySelectorAll(".member.avatar-on").forEach((el) => hideAvatar(el, true));
      track.detach();
      return;
    }
    track.detach().forEach((el) => {
      audioGraphs.delete(el);
      el.remove();
    });
  });

  room.on(RoomEvent.DataReceived, (payload, participant, kind, topic) => {
    if (topic !== "comisia" || generation !== arrivalGeneration) return;
    try {
      const message = JSON.parse(new TextDecoder().decode(payload));
      if (message.type === "director") {
        if (Number.isFinite(message.av_sync_ms)) avSyncMs = message.av_sync_ms;
        setActive(message.active_character, message.stage, message.next_member);
        if (window.__comisiaAnamEnabled) {
          anam.switchTo(message.active_character, { ticketId: gateTicket });
        } else {
          moveAvatarToActiveSlot();
        }
        refreshAudioDelay();
        updateAudioPan();
      }
      if (message.type === "report") showReport(message.report);
    } catch (error) {
      console.warn("Eveniment Comisia invalid", error);
    }
  });

  room.on(RoomEvent.Disconnected, () => {
    document.querySelectorAll(".member.avatar-on").forEach((el) => hideAvatar(el, true));
    if (generation !== arrivalGeneration) return;
    statusEl.textContent = "Ședința s-a încheiat";
    setSession("ended");
    liveButton.disabled = false;
    releaseGate();
  });

  await liveRoom.connect(data.url, data.token);
  if (generation !== arrivalGeneration) { await liveRoom.disconnect(); return; }
  await liveRoom.localParticipant.setMicrophoneEnabled(true);
  if (generation !== arrivalGeneration) { await liveRoom.disconnect(); return; }
  micEnabled = true;
  setSession("live");
  setWaiting("called");
  clearTranscript();
  reportEl.hidden = true;
  setMicLabel();
  setQuestion("Ascultați. Răspundeți cu voce tare, când membrul comisiei a terminat.", { waiting: true });
  statusEl.textContent = "În sală";
}

function moveAvatarToActiveSlot() {
  const avatar = document.querySelector("video.avatar-live");
  const slot = memberEl(activeId)?.querySelector(".avatar-slot");
  if (!avatar || !slot || avatar.parentElement === slot) return;
  const from = avatar.closest(".member");
  // Ieșire prin crossfade din scaunul vechi, mutare, intrare prin crossfade
  // în scaunul nou, peste posterul neutru al membrului activ.
  hideAvatar(from);
  window.setTimeout(() => {
    slot.replaceChildren(avatar);
    showAvatar(memberEl(activeId));
  }, CROSSFADE_MS);
}

// Graful audio: sursă -> întârziere AV-sync -> pan -> ieșire.
// Întârzierea se aplică DOAR când avatarul e vizibil; voice-only nu plătește
// latență suplimentară. Așa vocea nu pornește înaintea gurii animate.
function applyAudioGraph(audioEl, pan) {
  try {
    const AudioContext = window.AudioContext || window.webkitAudioContext;
    if (!AudioContext || audioGraphs.has(audioEl)) return;
    const ctx = new AudioContext();
    const source = ctx.createMediaElementSource(audioEl);
    const delay = ctx.createDelay(1.0);
    delay.delayTime.value = avatarPresent ? avSyncMs / 1000 : 0;
    const panner = ctx.createStereoPanner();
    panner.pan.value = pan;
    source.connect(delay).connect(panner).connect(ctx.destination);
    audioGraphs.set(audioEl, { ctx, delay, panner });
    ctx.resume?.();
  } catch {
    // Fără WebAudio, audio-ul rămâne funcțional, doar nesincronizat fin.
  }
}

function refreshAudioDelay() {
  const target = avatarPresent ? avSyncMs / 1000 : 0;
  audioGraphs.forEach(({ ctx, delay }) => {
    // Rampă scurtă, ca schimbarea întârzierii să nu pocnească în audio.
    delay.delayTime.setTargetAtTime(target, ctx.currentTime, 0.03);
  });
}

function updateAudioPan() {
  const pan = memberById(activeId).pan;
  audioGraphs.forEach(({ ctx, panner }) => {
    panner.pan.setTargetAtTime(pan, ctx.currentTime, 0.05);
  });
}


// ---------- Interviul condus de director ----------
//
// Directorul (backend, /api/interview/*) decide etapa, membrul și întrebarea.
// Vocal: fața membrului e live numai cât rostește replica; apoi comisia ascultă
// (animație locală), iar răspunsul e transcris. În scris: aceeași ordine,
// răspunsurile se tastează.

const MAX_FOLLOW_UPS = 2; // clarificări pe care un membru le poate cere la rând
const mic = new MicListener();

const interview = {
  id: null,
  mode: null,          // "voice" | "written"
  sheet: {},
  textCase: null,
  notes: "",
  prepOvertime: 0,
  transcript: [],      // doar în scris; vocal, transcriptul e anam.transcript
  turn: null,
  ending: false,
  asked: 0,
};
let arrivalGeneration = 0;

function resetInterview() {
  arrivalGeneration += 1;
  Object.assign(interview, {
    id: null, mode: null, sheet: {}, textCase: null, notes: "", prepOvertime: 0,
    transcript: [], turn: null, ending: false, asked: 0, noFaces: false, evaluation: null, trial: false,
  });
}

async function postJson(path, body, timeoutMs = 20000) {
  await ensureAccountSession();
  const response = await fetch(path, {
    method: "POST",
    signal: AbortSignal.timeout(timeoutMs),
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw Object.assign(new Error(data.error || `HTTP ${response.status}`), { pay: data.pay, account: data.account });
  return data;
}

// Sosirea: fișa de prezentare.
let arrivalPreparing = false;
async function beginArrival(mode) {
  if (arrivalPreparing) return;
  arrivalPreparing = true;
  try {
    await billingReady;
    await ensureAccountSession();
    await refreshBilling();
  } catch (error) {
    hallNotice("Nu s-a putut verifica sesiunea de autentificare. Încercați din nou.");
    return;
  } finally { arrivalPreparing = false; }
  if (activeView() !== "home") return;
  if (!mayEnter()) return;
  resetInterview();
  clearSavedReport();
  sheetForm.reset();
  interview.mode = mode;
  hallNoticeEl.hidden = true;
  if (!sheetFieldsEl.childElementCount) renderSheetFields();
  showStep("sheet");
  markView("sheet");
  sheetForm.querySelector("input, textarea")?.focus({ preventScroll: true });
}

function renderSheetFields() {
  const fields = config.presentation_sheet_fields?.length ? config.presentation_sheet_fields : [
    { id: "nume", label: "Nume și prenume" },
    { id: "studii", label: "Studii / facultate / an absolvire" },
    { id: "experienta", label: "Experiență profesională relevantă" },
    { id: "functie", label: "Funcția vizată (judecător / procuror) și de ce" },
  ];
  const short = new Set(["nume", "studii"]);
  sheetFieldsEl.innerHTML = fields.map((f) => `
    <label class="field">
      <span>${f.label}</span>
      ${short.has(f.id) ? `<input name="${f.id}" autocomplete="${f.id === "nume" ? "name" : "off"}" />`
        : `<textarea name="${f.id}" rows="2"></textarea>`}
    </label>`).join("");
}

// Biletul: textul la prima vedere și pregătirea scrisă cu cronometru.
let prepTimer = null;
async function drawTicket() {
  const generation = arrivalGeneration;
  interview.sheet = Object.fromEntries([...new FormData(sheetForm).entries()]
    .map(([k, v]) => [k, String(v).trim()]).filter(([, v]) => v));
  let data;
  try {
    data = await fetch("/api/unseen-text").then((r) => r.json());
  } catch {
    if (generation !== arrivalGeneration) return;
    hallNotice("Biletul nu a putut fi extras. Verificați conexiunea și încercați din nou.");
    return;
  }
  if (generation !== arrivalGeneration || currentEntry().view !== "sheet") return;
  if (!data?.text?.text) { hallNotice("Biletul nu a putut fi extras. Încercați din nou."); return; }
  interview.textCase = data.text;
  const kinds = { citat: "Citat", proverb: "Proverb", filosofic: "Text filosofic", social: "Text social" };
  $("#slipKind").textContent = `Bilet · ${kinds[data.text.kind] || data.text.kind}`;
  $("#slipTitle").textContent = data.text.title;
  $("#slipText").textContent = data.text.text;
  // La proverbe titlul repetă textul.
  const bare = (t) => t.toLowerCase().replace(/[^\p{L}]+/gu, "");
  $("#slipTitle").hidden = bare(data.text.text).startsWith(bare(data.text.title));
  prepNotesEl.value = "";
  prepNotesEl.disabled = false;
  readingPhotos = false;
  $("#prepPhoto").hidden = !config.notes_photo;
  $("#prepPhotoInput").disabled = false;
  $("#prepPhotoStatus").textContent = PHOTO_HINT;
  $("#prepDone").disabled = false;
  $("#prepNotice").hidden = true;
  $("#prepWritten").hidden = true;
  $("#prepDone").textContent = interview.mode === "voice"
    ? "Am terminat pregătirea — intru în coadă pentru sală"
    : "Am terminat pregătirea — intru în sală";
  showStep("prep");
  markView("prep");
  statusEl.textContent = "Pregătire în scris";
  window.scrollTo(0, 0); // biletul rămâne la vedere
  prepNotesEl.focus({ preventScroll: true });
  let remaining = data.prep_seconds || config.text_prep_seconds || 1800;
  const tick = () => {
    if (remaining >= 0) {
      prepClockEl.textContent = fmtClock(remaining);
      prepClockEl.classList.remove("over");
    } else {
      // Depășirea timpului oficial se marchează, fără mutare forțată.
      interview.prepOvertime = -remaining;
      prepClockEl.textContent = `+${fmtClock(-remaining)}`;
      prepClockEl.classList.add("over");
    }
  };
  tick();
  window.clearInterval(prepTimer);
  prepTimer = window.setInterval(() => {
    if (readingPhotos) return; // cât se citește poza, timpul stă
    remaining -= 1;
    tick();
  }, 1000);
}

// Notițele de pe hârtie: pozele sunt transcrise, iar textul ajunge în aceeași
// casetă, unde candidatul îl corectează înainte de intrare.
const PHOTO_HINT = $("#prepPhotoStatus").textContent;
let readingPhotos = false;

async function photoDataUrl(file) {
  const image = await createImageBitmap(file, { imageOrientation: "from-image" });
  const scale = Math.min(1, 2200 / Math.max(image.width, image.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(image.width * scale);
  canvas.height = Math.round(image.height * scale);
  canvas.getContext("2d").drawImage(image, 0, 0, canvas.width, canvas.height);
  image.close();
  return canvas.toDataURL("image/jpeg", .88);
}

async function readNotesPhotos(files) {
  if (!files.length || readingPhotos || prepNotesEl.disabled) return;
  const ticket = interview.textCase;
  const status = $("#prepPhotoStatus");
  const problems = [];
  let read = 0;
  readingPhotos = true;
  $("#prepPhotoInput").disabled = true;
  $("#prepDone").disabled = true;
  for (const [i, file] of files.entries()) {
    const which = files.length > 1 ? `Foaia ${i + 1} din ${files.length}` : "Poza";
    status.textContent = `${which} se citește… Cronometrul stă pe loc.`;
    try {
      const image = await photoDataUrl(file).catch(() => { throw new Error("Formatul pozei nu poate fi deschis. Folosiți JPG sau PNG."); });
      const { text } = await postJson("/api/notes-photo", { image_data_url: image }, 90000);
      if (interview.textCase !== ticket) return; // a început alt interviu
      const all = [prepNotesEl.value.trim(), text].filter(Boolean).join("\n\n");
      prepNotesEl.value = all.slice(0, prepNotesEl.maxLength);
      if (all.length > prepNotesEl.maxLength) problems.push("Analiza e prea lungă: sfârșitul nu a încăput.");
      read += 1;
    } catch (error) {
      if (interview.textCase !== ticket) return;
      problems.push(error.name === "TimeoutError" ? `${which}: citirea a durat prea mult. Încercați din nou.` : `${which}: ${error.message}`);
    }
  }
  readingPhotos = false;
  $("#prepPhotoInput").disabled = false;
  $("#prepDone").disabled = false;
  const unclear = prepNotesEl.value.includes("[neclar]") ? " Completați unde scrie [neclar]." : "";
  status.textContent = [read ? `Am adăugat textul din ${read === 1 ? "poză" : `${read} poze`}. Verificați-l înainte să intrați.${unclear}` : "", ...problems].filter(Boolean).join(" ");
  if (read) { prepNotesEl.focus({ preventScroll: true }); prepNotesEl.scrollTop = prepNotesEl.scrollHeight; }
}

async function finishPreparation() {
  if ($("#prepDone").disabled) return;
  const generation = arrivalGeneration;
  $("#prepDone").disabled = true;
  window.clearInterval(prepTimer);
  interview.notes = prepNotesEl.value.trim();
  prepNotesEl.disabled = true;
  $("#prepPhotoInput").disabled = true;
  $("#prepNotice").hidden = true;
  $("#prepWritten").hidden = true;
  if (interview.mode === "voice" && !config.mock) {
    // Abia acum se cere locul în sală (coada); pregătirea nu îl ocupă.
    statusEl.textContent = "Se verifică dacă sala e liberă…";
    liveButton.disabled = true;
    let ticket = null;
    let failed = false;
    try {
      ticket = await acquireGate();
    } catch (error) {
      failed = error.account ? "account" : true;
    }
    if (generation !== arrivalGeneration) return;
    liveButton.disabled = false;
    if (failed === "account") {
      backToPreparation("Autentificați-vă din nou ca să intrați în sală. Analiza dumneavoastră s-a păstrat cât timp pagina rămâne deschisă.");
      openAccount();
      return;
    }
    if (!ticket) {
      backToPreparation(failed ? "Sala nu este disponibilă momentan. Analiza dumneavoastră s-a păstrat; încercați din nou."
        : "Ați renunțat la coadă. Analiza dumneavoastră s-a păstrat.");
      return;
    }
    startGateHeartbeat();
  }
  setWaiting("called");
  await startInterview();
}

async function startInterview() {
  const generation = arrivalGeneration;
  let data;
  try {
    data = await postJson("/api/interview/start", {
      sheet: interview.sheet,
      text_id: interview.textCase?.id || "",
      written_analysis: interview.notes,
      prep_overtime_seconds: interview.prepOvertime,
      ticket_id: gateTicket,
    });
  } catch (error) {
    if (generation !== arrivalGeneration) return;
    await releaseGate();
    console.warn("Interviul nu a putut începe:", error.message);
    if (error.account) {
      backToPreparation("Autentificați-vă din nou ca să intrați în sală. Analiza dumneavoastră s-a păstrat cât timp pagina rămâne deschisă.");
      openAccount();
      return;
    }
    if (error.pay) {
      backToPreparation("Nu mai aveți simulări. Analiza dumneavoastră s-a păstrat cât timp pagina rămâne deschisă.");
      return;
    }
    backToPreparation("Legătura cu comisia nu a reușit. Analiza dumneavoastră s-a păstrat; încercați din nou.");
    return;
  }
  if (generation !== arrivalGeneration) return;
  interview.id = data.interview_id;
  interview.trial = Boolean(data.trial);
  anam.interviewId = interview.id;
  // La intrare, fișa și copiile analizei scrise ajung la comisie.
  anam.transcript = [];
  anam.setEthicsContext(null);
  anam.enterRoom({ sheet: interview.sheet, textCase: interview.textCase, writtenAnalysis: interview.notes });
  clearTranscript();
  reportEl.hidden = true;
  setSession(interview.mode === "voice" ? "live" : "mock");
  if (interview.mode === "voice" && !config.mock) {
    mic.start();
  }
  micEnabled = true;
  mic.setMuted(false);
  setMicLabel();
  statusEl.textContent = interview.mode === "voice" ? "În sală" : "Exercițiu în scris";
  await applyDecision(data.decision, { delay: 800 });
}

function answerProblem() {
  alertDesk("Răspunsul nu a ajuns la comisie. Verificați conexiunea și încercați din nou.");
  setCanSend(true);
}

const saidLines = () => anam.transcript.filter((l) => l.role !== "user").map((l) => l.content);

// Membrul își formulează singur întrebarea, din ce s-a spus până acum.
async function improvise(decision) {
  if (!decision.brief) return;
  try {
    const { text } = await postJson("/api/interview/improvise", {
      interview_id: interview.id, ticket_id: gateTicket, member_id: decision.member_id, context: anam.contextSummary({ full: true }),
    }, IMPROVISE_TIMEOUT_MS);
    decision.first_line = acceptLine(text, saidLines()) || decision.first_line;
  } catch (error) {
    console.info("Se folosește întrebarea de rezervă:", error.message);
  }
}

async function applyDecision(decision, { delay = 0 } = {}) {
  if (!decision || interview.ending) return;
  const { id } = interview;
  if (interview.mode === "written") {
    setCanSend(false);
    setQuestion(interview.asked ? "Comisia își notează răspunsul…" : "Comisia vă privește fișa…", { waiting: true });
  } else setQuestion("");
  if (interview.mode === "written") await improvise(decision);
  if (interview.ending || interview.id !== id) return;
  setActive(decision.member_id, decision.stage);
  anam.stage = decision.stage;
  if (!decision.done) {
    interview.asked += 1;
    questionNumber.textContent = `Întrebarea ${interview.asked}`;
  }
  // Textul extras rămâne la vedere cât durează partea a doua.
  passageEl.hidden = !(decision.stage === "text" && interview.textCase);
  if (!passageEl.hidden) {
    const text = String(interview.textCase.text).trim();
    passageEl.textContent = /^[„"«]/.test(text) ? text : `„${text}”`;
  }
  if (decision.ethics_case) anam.setEthicsContext(decision.ethics_case);
  if (decision.done) {
    deliberate(decision.first_line);
    return;
  }
  if (interview.mode === "voice") {
    await startVoiceTurn(decision);
    return;
  }
  interview.transcript.push({ role: "agent", message: decision.first_line, member_id: decision.member_id, stage: decision.stage });
  anam.transcript.push({ id: `w-a-${interview.asked}`, role: "persona", content: decision.first_line, member_id: decision.member_id });
  window.setTimeout(() => {
    if (interview.id !== id || interview.ending) return;
    setQuestion(decision.first_line);
    setCanSend(true);
    addLine(speakerLine(decision.member_id), decision.first_line, "active-speaker");
    announce(`${activeLabel.textContent}: ${decision.first_line}`);
    answerEl.focus({ preventScroll: true });
    // Pe telefon, întrebarea și câmpul trebuie să se vadă împreună.
    if (interview.asked > 1 && matchMedia("(max-width: 900px), (max-height: 500px)").matches) $(".question").scrollIntoView({ block: "start" });
  }, delay || 450);
}

// --- Vocal ---
// Fața live costă minute, deci e deschisă numai cât membrul rostește replica:
//   speakLine  -> fața se deschide, spune replica, se închide
//   hearAnswer -> comisia (animată local) ascultă; răspunsul se transcrie
//   react      -> la o pauză, comisia formulează reacția cât candidatul mai poate continua
//   takeAnswer -> același membru cere o clarificare sau directorul dă cuvântul mai departe

async function startVoiceTurn(decision) {
  const turn = {
    decision,
    member: decision.member_id,
    line: decision.first_line,
    answers: [],        // răspunsul la întrebare și la clarificări
    followUps: 0,
    writing: false,     // răspunsul curent se tastează
    speaking: false,
  };
  interview.turn = turn;
  if (interview.noFaces) setCaptions(true); // minutele s-au terminat: întrebările apar scrise
  else setCaptions(captionsWanted);
  await askAloud(turn);
}

const turnOver = (turn) => interview.turn !== turn || interview.ending;

async function askAloud(turn) {
  mockForm.hidden = true;
  setQuestion("");
  const spokenUntil = await speakLine(turn);
  if (!turnOver(turn)) await hearAnswer(turn, spokenUntil);
}

// Replica intră în stenogramă când se aude (sau când apare scrisă).
function recordLine(turn) {
  if (turn.recorded === turn.line) return;
  turn.recorded = turn.line;
  anam.transcript.push({ id: `a-${Date.now()}`, role: "persona", content: turn.line, member_id: turn.member, stage: anam.stage });
  addLine(speakerLine(turn.member), turn.line, "active-speaker");
  setQuestion(turn.line);
}

// Întoarce momentul în care membrul a tăcut.
async function speakLine(turn) {
  if (interview.noFaces) { showLine(turn, LIMIT_REACHED); return performance.now(); }
  deskHintEl.textContent = `${memberById(turn.member).name} ia cuvântul…`;
  turn.speaking = true;
  turn.faceClosed = false;
  const result = await anam.switchTo(turn.member, { ticketId: gateTicket, firstLine: turn.line, force: true });
  if (turnOver(turn) || result.superseded) return 0;
  if (!result.ok || result.fallback) {
    turn.speaking = false;
    const message = result.fallback ? "membrul nu are față live configurată" : result.error?.message || "eroare";
    showLine(turn, /usage limit|upgrade your plan|quota/i.test(message) ? LIMIT_REACHED : message);
    return performance.now();
  }
  const slot = memberEl(turn.member)?.querySelector(".avatar-slot");
  let heard;
  if (result.mock) {
    recordLine(turn);
    await new Promise((r) => window.setTimeout(r, 900));
    heard = { result: "spoken", last: performance.now() };
  } else {
    heard = await waitForLine(() => slot?.querySelector("audio") || slot?.querySelector("video"), turn.line.length, {
      stopped: () => turnOver(turn) || turn.faceClosed,
      onStart: () => { deskHintEl.textContent = ""; recordLine(turn); },
    });
  }
  turn.speaking = false;
  if (turnOver(turn)) return 0;
  anam.stop(); // de aici nu se mai consumă minute
  if (heard.result !== "spoken") {
    showLine(turn, heard.result === "silent" ? "membrul nu s-a auzit" : "sesiunea s-a închis");
    return performance.now();
  }
  return heard.last;
}

// Fără față pentru această replică: întrebarea apare scrisă, interviul merge mai departe.
const LIMIT_REACHED = "minutele pentru fețele live s-au terminat";
function showLine(turn, reason) {
  anam.stop();
  console.warn(`Fața nu a pornit pentru ${turn.member}: ${reason}`);
  setCaptions(true);
  setQuestion(turn.line);
  recordLine(turn);
  if (reason !== LIMIT_REACHED) alertDesk("Legătura cu membrul comisiei s-a întrerupt. Întrebarea apare în scris; răspundeți normal.");
  else if (!interview.noFaces) {
    interview.noFaces = true;
    alertDesk("Imaginea live nu este disponibilă acum. Întrebările apar în scris; răspundeți în continuare cu voce tare.");
  }
  announce(`${activeLabel.textContent}: ${turn.line}`);
}

async function hearAnswer(turn, from) {
  idleLoops.hush(false); // candidatul are cuvântul: comisia ascultă firesc
  const microphone = config.mock ? true : await mic.start();
  if (turnOver(turn)) return;
  if (!microphone) { answerInWriting(turn, "Microfonul nu este accesibil. Verificați permisiunile din browser; până atunci, răspundeți în scris."); return; }
  deskHintEl.textContent = interview.asked > 1 || turn.followUps ? "" : "Răspundeți cu voce tare, în ritmul dumneavoastră. Pauzele de gândire sunt în regulă.";
  let lost = false;
  const listener = config.mock ? mockListener : new AnswerListener({
    mic,
    getAccess: () => postJson("/api/interview/listen", { interview_id: interview.id, ticket_id: gateTicket }),
    onLost: () => { lost = true; },
  });
  if (config.mock) mockListener.said = "";
  else listener.start(from);
  turn.listener = listener;
  let reply = null; // { text, value }: reacția formulată pentru exact acest răspuns
  let tries = 0;
  const started = performance.now();
  const timer = window.setInterval(() => {
    if (turnOver(turn) || turn.writing) { window.clearInterval(timer); listener.stop(); return; }
    const text = listener.text;
    if (lost) {
      window.clearInterval(timer);
      answerInWriting(turn, "Nu vă mai auzim. Continuați răspunsul în scris.", text);
      return;
    }
    if (!text) return;
    // Zgomotul din cameră nu e vorbire: fără cuvinte noi, după câteva secunde se socotește liniște.
    const voice = config.mock ? listener.changedAt : Math.max(started, Math.min(mic.lastVoice, listener.changedAt + 5000));
    const silent = performance.now() - voice;
    if (silent < 650 || performance.now() - listener.changedAt < 300) return;
    idleLoops.hush(true); // fără gesturi noi chiar înainte de replică
    if (!reply || !sameWords(reply.text, text)) {
      const mine = reply = { text, value: undefined };
      if (tries < 12 && text.split(/\s+/).length >= 4) {
        tries += 1;
        react(turn, text).then((value) => { mine.value = value; });
      } else mine.value = null;
    }
    if (silent < (config.mock ? 300 : patience(text, reply.value))) return;
    window.clearInterval(timer);
    listener.stop();
    takeAnswer(turn, text, reply.value || null);
  }, 120);
}

const answerSoFar = (turn, text) => [...turn.answers, text].join(" ");

// Ce spune comisia la acest răspuns. Directorul nu avansează încă.
async function react(turn, text) {
  try {
    return await postJson("/api/interview/improvise", {
      interview_id: interview.id, ticket_id: gateTicket, member_id: turn.member, context: anam.contextSummary({ full: true }),
      answer: answerSoFar(turn, text), said: text, may_follow_up: turn.followUps < (interview.trial ? 1 : MAX_FOLLOW_UPS),
    }, IMPROVISE_TIMEOUT_MS);
  } catch (error) {
    console.info("Se folosește întrebarea directorului:", error.message);
    return null;
  }
}

async function takeAnswer(turn, text, reply) {
  if (turnOver(turn)) return;
  const handoff = performance.now();
  deskHintEl.textContent = "";
  anam.transcript.push({ id: `u-${Date.now()}`, role: "user", content: text, member_id: "", stage: anam.stage });
  addLine("Candidat", text, "candidate");
  const line = reply ? acceptLine(reply.text, saidLines()) : "";
  if (reply?.follow_up && line) {
    turn.answers.push(text);
    turn.followUps += 1;
    turn.line = line;
    await askAloud(turn);
    return;
  }
  let data;
  for (let attempt = 0; !data; attempt += 1) {
    try {
      data = await postJson("/api/interview/answer", { interview_id: interview.id, request_id: `${interview.id}-${interview.asked}`, text: answerSoFar(turn, text) });
    } catch (error) {
      if (turnOver(turn)) return;
      if (error.pay) {
        answerInWriting(turn, "Simularea nu mai este disponibilă în această filă. Reveniți la pagina principală.", text);
        return;
      }
      if (attempt >= 3) {
        anam.transcript.pop();
        answerInWriting(turn, "Răspunsul nu a ajuns la comisie. Verificați conexiunea și trimiteți-l din nou.", text);
        return;
      }
      await new Promise((r) => window.setTimeout(r, 2000));
    }
  }
  if (turnOver(turn)) return;
  const { decision } = data;
  const planned = reply?.decision;
  if (line && planned?.member_id === decision.member_id && planned.stage === decision.stage && planned.brief === decision.brief) decision.first_line = line;
  else await improvise(decision);
  if (turnOver(turn)) return;
  performance.measure("comisia.handoff", { start: handoff, end: performance.now() });
  await applyDecision(decision);
}

// Microfonul sau transcrierea nu merg: răspunsul acesta se tastează.
function answerInWriting(turn, message, text = "") {
  turn.writing = true;
  turn.listener?.stop();
  setCaptions(true);
  setCanSend(true);
  alertDesk(message);
  mockForm.hidden = false;
  answerEl.value = text;
  answerEl.focus({ preventScroll: true });
}

function onVoiceClosed(reason, details) {
  console.info("Fața s-a închis:", reason, details || "");
  if (interview.turn?.speaking) interview.turn.faceClosed = true;
}

function onVoiceError(error) {
  if (interview.mode === "voice" && interview.turn) return; // tratat în speakLine
  addLine("Sistem", `Față live: ${error.message || error}`);
}

// În modul de simulare, „microfonul” e window.__comisiaSay("…").
const mockListener = { said: "", changedAt: 0, get text() { return this.said; }, stop() {} };

// --- În scris (și turul vocal căzut pe scris) ---

mockForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const answer = answerEl.value.trim();
  if (!answer) { answerEl.focus(); return; }
  if (interview.mode === "written" && !canSend) return; // comisia încă formulează
  answerEl.value = "";
  const turn = interview.turn;
  if (interview.mode === "voice" && turn?.writing) {
    mockForm.hidden = true;
    turn.writing = false;
    setQuestion("Comisia își notează răspunsul…", { waiting: true });
    takeAnswer(turn, answer, await react(turn, answer));
    return;
  }
  deskHintEl.textContent = "";
  addLine("Candidat", answer, "candidate");
  setCanSend(false); // următoarea întrebare se formulează acum
  interview.transcript.push({ role: "user", message: answer, stage: anam.stage });
  anam.transcript.push({ id: `w-u-${interview.asked}`, role: "user", content: answer, member_id: "" });
  const id = interview.id;
  try {
    const data = await postJson("/api/interview/answer", { interview_id: id, request_id: `${id}-${interview.asked}`, text: answer });
    if (interview.id !== id) return;
    await applyDecision(data.decision);
  } catch (error) {
    if (interview.id !== id) return;
    // răspunsul nu s-a pierdut: se poate retrimite
    setQuestion(interview.transcript.findLast((l) => l.role === "agent")?.message);
    interview.transcript.pop();
    anam.transcript.pop();
    answerEl.value = answer;
    if (error.pay) {
      alertDesk("Simularea nu mai este disponibilă în această filă. Reveniți la pagina principală.");
      setCanSend(true);
    } else answerProblem();
  }
});

answerEl.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
    event.preventDefault();
    mockForm.requestSubmit();
  }
});

// --- Deliberare și fișa de evaluare ---

function reportTranscript() {
  return interview.mode === "voice"
    ? anam.transcript.filter((l) => String(l.content || "").trim())
      .map((l) => ({ role: l.role === "user" ? "user" : "agent", message: l.content, member_id: l.member_id || "", stage: l.stage || "" }))
    : interview.transcript;
}

// Evaluatorul AI citește tot interviul cât comisia deliberează. "" = nu a reușit.
async function evaluate(transcript) {
  const id = interview.id;
  for (let attempt = 0; attempt < 2; attempt += 1) {
    if (interview.id !== id) return "";
    try {
      return (await postJson("/api/report/evaluation", { interview_id: id, transcript }, 90000)).evaluation;
    } catch (error) {
      console.warn("Evaluatorul AI:", error.message);
    }
  }
  return "";
}

let deliberationTimer = null;
function deliberate(closingLine) {
  if (interview.ending) return;
  interview.ending = true;
  interview.turn = null;
  passageEl.hidden = true;
  mic.stop();
  anam.stop();
  releaseGate();
  setActive("presedinte", "deliberare");
  const line = closingLine || config.transitions?.deliberare || "Vă mulțumim. Vă rugăm să așteptați afară, pe hol; comisia deliberează.";
  setQuestion(line);
  addLine(speakerLine("presedinte"), line, "active-speaker");
  setSession("deliberating");
  statusEl.textContent = "Comisia deliberează";
  announce(`${line} Comisia deliberează.`);
  activeLabel.focus({ preventScroll: true });
  window.scrollTo(0, 0);
  const answered = reportTranscript();
  const end = closingLine ? Promise.resolve() : postJson("/api/interview/end", { interview_id: interview.id }).catch((error) => {
    console.info("Încheierea interviului:", error.message);
  });
  const id = interview.id;
  interview.evaluation = end.then(() => interview.id === id && answered.some((l) => l.role === "user") ? evaluate(answered) : "");
  let remaining = Number.isFinite(config.deliberation_seconds) ? config.deliberation_seconds : 120;
  const skip = $("#skipButton");
  skip.hidden = false;
  const tick = () => { deskHintEl.textContent = `Comisia deliberează. Fișa de evaluare apare în ${fmtClock(remaining)}.`; };
  tick();
  window.clearInterval(deliberationTimer);
  deliberationTimer = window.setInterval(() => {
    remaining -= 1;
    tick();
    if (remaining <= 0) finishDeliberation();
  }, 1000);
}

async function finishDeliberation(event) {
  const { id } = interview;
  window.clearInterval(deliberationTimer);
  deliberationTimer = null;
  $("#skipButton").hidden = true;
  $("#retryReport").hidden = true;
  deskHintEl.textContent = "Comisia încheie fișa de evaluare…";
  const transcript = reportTranscript();
  let evaluation = await interview.evaluation;
  if (!evaluation && event?.currentTarget?.id === "retryReport" && transcript.some((l) => l.role === "user")) {
    interview.evaluation = evaluate(transcript);
    evaluation = await interview.evaluation;
  }
  if (interview.id !== id) return; // a început deja altă simulare
  deskHintEl.textContent = "";
  const closing = config.transitions?.final || "Deliberarea s-a încheiat. Vă mulțumim pentru participare.";
  setQuestion(closing);
  setSession("ended");
  try {
    const data = await postJson("/api/report", {
      ticket_id: gateTicket,
      transcript,
      text_notes: interview.notes,
      evaluation,
      interview_id: interview.id,
      prep_overtime_seconds: interview.prepOvertime,
    });
    if (interview.id !== id) return; // a început deja altă simulare
    showReport(data.report);
    statusEl.textContent = "Fișa de evaluare e gata";
    if (!evaluation && config.notes_photo && transcript.some((l) => l.role === "user")) {
      const retry = document.createElement("button");
      retry.className = "btn";
      retry.type = "button";
      retry.id = "retryEvaluation";
      retry.textContent = "Reîncercați evaluarea AI";
      retry.addEventListener("click", async () => {
        retry.disabled = true;
        statusEl.textContent = "Se reîncearcă evaluarea AI…";
        interview.evaluation = evaluate(transcript);
        await finishDeliberation();
        retry.disabled = false;
      });
      reportEl.querySelector(".report-actions").prepend(retry);
    }
  } catch (error) {
    if (interview.id !== id) return;
    console.warn("Fișa de evaluare:", error.message);
    alertDesk("Fișa de evaluare nu a putut fi generată.");
    statusEl.textContent = "Fișa de evaluare nu a putut fi actualizată";
    $("#retryReport").hidden = false;
  }
  await releaseGate();
}

// ---------- Microfon, încheiere, întoarcere ----------

function setMicLabel() {
  muteButton.textContent = micEnabled ? "Microfon deschis" : "Microfon închis";
  muteButton.title = micEnabled ? "Închideți microfonul" : "Deschideți microfonul";
  muteButton.classList.toggle("off", !micEnabled);
  muteButton.setAttribute("aria-label", `${muteButton.textContent}. ${muteButton.title}`);
}

muteButton.addEventListener("click", async () => {
  micEnabled = !micEnabled;
  if (room) await room.localParticipant.setMicrophoneEnabled(micEnabled);
  else mic.setMuted(!micEnabled);
  setMicLabel();
});

// Comisia adevărată nu are subtitrare: textul întrebării apare doar la cerere.
let captionsWanted = false;
function setCaptions(shown) {
  document.body.classList.toggle("captions", shown);
  captionButton.setAttribute("aria-expanded", String(shown));
  captionButton.textContent = shown ? "Ascundeți textul întrebării" : "Arătați textul întrebării";
}
captionButton.addEventListener("click", () => {
  captionsWanted = !document.body.classList.contains("captions");
  setCaptions(captionsWanted);
});
$("#retryReport").addEventListener("click", finishDeliberation);

// Încheierea e definitivă: cere o a doua apăsare.
let endArmed = null;
function disarmEnd() {
  window.clearTimeout(endArmed);
  endArmed = null;
  endButton.textContent = "Încheiați interviul";
  endButton.classList.remove("armed");
}

async function leaveQueue() {
  queued = false;
  if (gateCancelResolve) gateCancelResolve();
  await releaseGate();
}

leaveQueueButton.addEventListener("click", leaveQueue);

endButton.addEventListener("click", async () => {
  if (queued) { await leaveQueue(); return; }
  if (interview.id) {
    if (!endArmed) {
      endButton.textContent = "Sigur încheiați?";
      endButton.classList.add("armed");
      endArmed = window.setTimeout(disarmEnd, 5000);
      return;
    }
    disarmEnd();
    deliberate();
    return;
  }
  if (room) await room.disconnect(); // calea LiveKit: Disconnected eliberează gate-ul
  else await releaseGate();
  room = null;
});

$("#skipButton").addEventListener("click", finishDeliberation);

function activeView() {
  if (document.body.dataset.phase === "report") return "report";
  if (document.body.dataset.phase === "room" || waitingHallEl.classList.contains("called")) return "room";
  if (!waitingTicketEl.hidden) return "queue";
  return { sheet: "sheet", prep: "prep" }[waitingHallEl.dataset.step] || "home";
}

function lossMessage(view, destination) {
  if (view === "report" && !reportSaved) return "Fișa nu a putut fi păstrată în această filă. Salvați-o înainte de a părăsi pagina.";
  if (view === "room") return "Interviul se va întrerupe, iar răspunsurile și fișa de evaluare pentru această încercare se pot pierde.";
  if (view === "queue") return destination === "prep" ? "Veți pierde locul din coadă. Analiza scrisă va rămâne disponibilă." : "Veți pierde locul din coadă și analiza pregătită.";
  if (view === "prep" && (prepNotesEl.value.trim() || readingPhotos)) return destination === "sheet" ? "Puteți modifica fișa. Dacă extrageți un nou bilet, analiza scrisă actuală se va pierde." : "Analiza scrisă nu va mai fi disponibilă dacă părăsiți această etapă.";
  if (view === "sheet" && [...new FormData(sheetForm).values()].some((value) => String(value).trim())) return "Datele completate în fișa de prezentare se vor pierde.";
  return "";
}

function confirmLeave(message) {
  if (!message) return Promise.resolve(true);
  const dialog = $("#leaveDialog");
  if (dialog.open) return Promise.resolve(false);
  $("#leaveMessage").textContent = message;
  dialog.returnValue = "stay";
  dialog.showModal();
  return new Promise((resolve) => dialog.addEventListener("close", () => resolve(dialog.returnValue === "leave"), { once: true }));
}

let lastMode = "written";
async function returnToHall(destination) {
  const preserved = { mode: interview.mode, sheet: interview.sheet, textCase: interview.textCase, prepOvertime: interview.prepOvertime };
  if (interview.mode) lastMode = interview.mode;
  interview.turn?.listener?.stop();
  resetInterview(); // invalidează și răspunsurile asincrone ale încercării vechi
  if (gateCancelResolve) gateCancelResolve();
  gateCancelResolve = null;
  window.clearInterval(deliberationTimer);
  deliberationTimer = null;
  window.clearInterval(prepTimer);
  readingPhotos = false;
  mic.stop();
  const oldRoom = room;
  room = null;
  const cleanup = Promise.allSettled([anam.stop(), releaseGate(), oldRoom?.disconnect()]);
  await Promise.race([cleanup, new Promise((resolve) => setTimeout(resolve, 3000))]);
  refreshBilling();
  captionsWanted = false;
  setCaptions(false);
  answerEl.value = "";
  clockEl.hidden = true;
  passageEl.hidden = true;
  setSession("idle");
  setWaiting("idle");
  reportEl.hidden = true;
  $("#retryReport").hidden = true;
  $("#skipButton").hidden = true;
  liveButton.disabled = false;
  setActive("presedinte", "prezentare");
  setQuestion("");
  clearTranscript();
  statusEl.textContent = readyStatus;
  if (destination === "sheet") {
    Object.assign(interview, preserved, { mode: preserved.mode || lastMode });
    if (!sheetFieldsEl.childElementCount) renderSheetFields();
    showStep("sheet");
  } else if (destination === "prep" && preserved.textCase) {
    Object.assign(interview, preserved, { mode: preserved.mode || lastMode });
    showStep("prep");
    prepNotesEl.disabled = false;
    $("#prepPhotoInput").disabled = false;
    $("#prepDone").disabled = false;
    $("#prepNotice").hidden = true;
    statusEl.textContent = "Pregătire în scris";
    prepNotesEl.focus({ preventScroll: true });
  } else {
    sheetForm.reset();
    prepNotesEl.value = "";
  }
  window.scrollTo(0, 0);
}

async function navigateHome() {
  const view = activeView();
  if (view === "home" && currentEntry().panel) {
    closePanels();
    if (!currentEntry().panel) renderPanel(null);
    window.scrollTo(0, 0);
    return;
  }
  if (!await confirmLeave(lossMessage(view, "home"))) return;
  if (view !== "home") await returnToHall("home");
  leaveLanding();
  goHome();
}

async function navigateBackToSheet() {
  if (!await confirmLeave(lossMessage("prep", "sheet"))) return;
  await returnToHall("sheet");
  if (currentEntry().backView === "sheet") history.back();
  else markView("sheet", { replace: true });
}

function restoreReport(saved) {
  interview.trial = saved.trial;
  setSession("ended");
  showReport(saved.report);
  statusEl.textContent = "Fișa de evaluare e gata";
}

async function onNavigate(target) {
  const view = activeView();
  let destination = target.view;
  if (view === destination) {
    renderPanel(target.panel);
    return true;
  }
  // Nu redeschidem automat o sesiune live sau un loc în coadă din istoric.
  if (destination === "room" || destination === "queue") destination = interview.textCase ? "prep" : "home";
  const saved = destination === "report" ? savedReport() : null;
  if ((destination === "prep" && !interview.textCase) || (destination === "report" && !saved)) destination = "home";
  if (!await confirmLeave(lossMessage(view, destination))) return false;
  await returnToHall(destination === "report" ? "home" : destination);
  if (destination !== target.view) markView(destination, { replace: true });
  if (saved) restoreReport(saved);
  renderPanel(target.panel);
  return true;
}

returnButton.addEventListener("click", navigateHome);
for (const link of document.querySelectorAll("[data-home]")) link.addEventListener("click", (event) => {
  if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button !== 0) return;
  event.preventDefault();
  navigateHome();
});
$(".skip").addEventListener("click", (event) => {
  event.preventDefault();
  $("#intro").focus();
  $("#intro").scrollIntoView();
});

// ---------- Pornire ----------

const simulate = new URLSearchParams(window.location.search).has("simulare");

function facesReady() {
  const faces = config.anam || {};
  return Boolean(faces.enabled) && !(faces.missing || []).length &&
    Object.values(faces.members || {}).some(Boolean);
}

liveButton.addEventListener("click", () => {
  if ((facesReady() && !config.mock) || (config.mock && simulate)) {
    beginArrival("voice");
    return;
  }
  if (!config.mock && !config.billing_enabled && !(config.missing_live || []).length) {
    // Calea veche, LiveKit, dacă e configurată.
    liveButton.disabled = true;
    leaveLanding();
    setWaiting("connecting");
    const generation = arrivalGeneration;
    connectLive().catch(async (error) => {
      if (arrivalGeneration !== generation) return;
      if (room) await room.disconnect();
      room = null;
      await releaseGate();
      liveButton.disabled = false;
      setWaiting("idle");
      setSession("idle");
      addLine("Sistem", error.name === "NotAllowedError"
        ? "Microfonul nu este accesibil. Verificați permisiunile sau alegeți exercițiul în scris."
        : "Legătura cu sala a eșuat. Încercați din nou sau alegeți exercițiul în scris.");
    });
    return;
  }
  hallNotice("Proba cu microfonul nu e configurată pe acest server. Puteți exersa în scris.");
});

mockButton.addEventListener("click", () => beginArrival("written"));
$("#sheetBack").addEventListener("click", navigateHome);
$("#prepBack").addEventListener("click", navigateBackToSheet);
$("#lastReport").addEventListener("click", () => { const saved = savedReport(); if (saved) restoreReport(saved); });
sheetForm.addEventListener("submit", (event) => { event.preventDefault(); drawTicket(); });
$("#prepDone").addEventListener("click", finishPreparation);
$("#prepPhotoInput").addEventListener("change", (event) => {
  const files = [...event.target.files];
  event.target.value = ""; // aceeași poză poate fi încercată din nou
  readNotesPhotos(files);
});
$("#prepWritten").addEventListener("click", () => { interview.mode = "written"; finishPreparation(); });

// Tab închis fără „Încheiați”: eliberăm locul imediat; heartbeat-ul e plasa
// de siguranță dacă beacon-ul nu ajunge.
window.addEventListener("beforeunload", (event) => {
  if (!lossMessage(activeView(), "home")) return;
  event.preventDefault();
  event.returnValue = "";
});
window.addEventListener("pagehide", () => {
  mic.stop();
  anam.stop();
  if (!gateTicket) return;
  const blob = new Blob([JSON.stringify({ ticket_id: gateTicket })], { type: "application/json" });
  navigator.sendBeacon("/api/session/release", blob);
});

const storedReport = savedReport();
$("#lastReport").hidden = !storedReport;
const initialEntry = initNavigation(Boolean(storedReport), onNavigate);
renderMembers();
window.addEventListener("comisia-account-changed", async (event) => {
  if (!event.detail.previous) return;
  clearSavedReport();
  if (activeView() !== "home") {
    await returnToHall("home");
    markView("home", { replace: true });
  }
});
const billingReady = setupBilling();
setSession("idle");
if (initialEntry.view === "report") billingReady.then(() => {
  const report = savedReport();
  if (currentEntry().view !== "report") return;
  if (report) restoreReport(report);
  else markView("home", { replace: true });
});
else renderPanel(initialEntry.panel);
billingReady.then(openInitialSection, openInitialSection);

function setAvailability(data) {
  const voice = Boolean(data) && ((facesReady() && !data.mock) || (data.mock && simulate) ||
    (!data.mock && !data.billing_enabled && !(data.missing_live || []).length));
  liveButton.hidden = !voice;
  // Proba scrisă rămâne doar ca rezervă, când serverul nu are interviul vocal.
  mockButton.hidden = voice;
  const steps = data ? [
    "Completați fișa de prezentare.",
    "Pregătiți în 30 de minute un text la prima vedere.",
    voice ? "Răspundeți cu voce tare celor cinci membri ai comisiei." : "Răspundeți în scris celor cinci membri ai comisiei.",
    "Primiți fișa de evaluare, cu punctaj orientativ.",
  ] : ["Simularea nu este disponibilă acum. Reîncărcați pagina peste câteva minute."];
  $("#format").replaceChildren(...steps.map((text) => Object.assign(document.createElement("li"), { textContent: text })));
  if (!data) mockButton.disabled = true;
  readyStatus = voice
    ? "Simulare independentă de INM. Doar interviul vocal necesită microfon."
    : "Simulare independentă de INM. Momentan, doar în scris.";
  $("#availability").textContent = readyStatus;
  if (activeView() === "home") statusEl.textContent = voice ? "Sala e pregătită" : "Exercițiu în scris";
}

fetch("/api/config")
  .then((response) => response.json())
  .then((data) => {
    config = data;
    if (Number.isFinite(config.av_sync_ms)) avSyncMs = config.av_sync_ms;
    window.__comisiaAnamEnabled = Boolean(config.anam?.enabled);
    fitSeats();
    setAvailability(config);
    if (config.mock && simulate) {
      // Test fără minute: fețe false care „rostesc” replica; candidatul
      // „vorbește” prin window.__comisiaSay("…").
      window.__comisiaSay = (text) => {
        if (!interview.turn || interview.turn.speaking) return false;
        Object.assign(mockListener, { said: text, changedAt: performance.now() });
        return true;
      };
    }
  })
  .catch(() => setAvailability(null));
