import { leaveLanding, setupExamples } from "./landing.js";
import { AnamSeatManager } from "./anam.js";
import { cutOut, prepareCutout } from "./cutout.js";
import { AVATAR_FIT } from "./avatar-fit.js";
import { MicListener } from "./mic.js";
import { replyKind } from "./turns.js";
import { IdleLoops } from "./loops.js";
import { IMPROVISE_TIMEOUT_MS, acceptLine, askAgent } from "./improvise.js";
import { renderReport } from "./report.js";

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
  showStep("prep");
  prepNotesEl.disabled = false;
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

// Câștigul de culoare al fiecărei fețe live, ca filtru SVG.
function fitColors() {
  const svg = `<svg width="0" height="0" style="position:absolute" aria-hidden="true">${Object.entries(AVATAR_FIT).map(([id, { color }]) =>
    `<filter id="tone-${id}" color-interpolation-filters="sRGB"><feComponentTransfer>${["R", "G", "B"].map((c, i) =>
      `<feFunc${c} type="linear" slope="${color[i]}"/>`).join("")}</feComponentTransfer></filter>`).join("")}</svg>`;
  document.body.insertAdjacentHTML("beforeend", svg);
}

// Fața Anam intră exact peste omul din fotografie, fără fundalul ei
// (tools/fit_avatars.py). Alți furnizori au alt cadru: rămân pe tot scaunul.
function fitSeats() {
  if (config.mock || config.face_provider !== "anam") return;
  for (const [id, fit] of Object.entries(AVATAR_FIT)) {
    const el = memberEl(id);
    const slot = el.querySelector(".avatar-slot");
    slot.classList.add("fitted");
    slot.style.cssText = `left:${fit.x * 100}%;top:${fit.y * 100}%;width:${fit.w * 100}%;aspect-ratio:${fit.ratio};` +
      `--mask:url("assets/masks/${id}.webp");--edges:url("assets/masks/${id}-margini.webp");--tone:url("#tone-${id}")`;
    el.querySelector(".plane").style.setProperty("--behind", `url("assets/masks/${id}-fundal.webp")`);
    el.querySelector(".plane").append(slot);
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
  fitColors();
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
  stenogramCountEl.textContent = lineCount ? `· ${lineCount} ${lineCount === 1 ? "replică" : "replici"}` : "";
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

function showReport(report) {
  renderReport(reportEl, report);
  const again = document.createElement("button");
  again.type = "button";
  again.className = "btn btn-again";
  again.textContent = "Reluați simularea";
  again.addEventListener("click", () => returnButton.click());
  reportEl.append(again);
}

// ---------- Fețele live (Anam / Simli + agenți ElevenLabs, din browser) ----------

const anam = new AnamSeatManager({
  nameOf: (id) => MEMBERS.find((m) => m.id === id)?.name || "Comisia",
  getSeat: (id) => {
    const el = memberEl(id);
    if (!el) return null;
    return {
      slot: el.querySelector(".avatar-slot"),
      show: () => revealAvatar(el),
      hide: (remove) => hideAvatar(el, remove),
      freeze: () => freezeAvatar(el),
    };
  },
  onTranscript: (evt, memberId) => onVoiceMessage(evt, memberId),
  onFallback: (id) => console.info(`${memberById(id).name} nu are față live configurată.`),
  onClosed: (reason) => onVoiceClosed(reason),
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

// Avatarul intră prin crossfade peste posterul neutru; loopul rămâne dedesubt.
function showAvatar(memberElement) {
  if (!memberElement) return;
  memberElement.classList.add("avatar-on");
  idleLoops.cover(memberElement.dataset.member, CROSSFADE_MS + 50);
  avatarPresent = true;
  refreshAudioDelay();
}

// La ieșire, avatarul se stinge peste posterul neutru, apoi poza neutră
// se topește înapoi în loop (clasa prewarm/active controlează posterul).
function hideAvatar(memberElement, removeAfter = false) {
  if (!memberElement) return;
  memberElement.classList.remove("avatar-on");
  idleLoops.uncover(memberElement.dataset.member);
  if (!document.querySelector(".member.avatar-on")) {
    avatarPresent = false;
    refreshAudioDelay();
  }
  if (removeAfter) {
    const slot = memberElement.querySelector(".avatar-slot");
    const old = [...(slot?.childNodes || [])];
    window.setTimeout(() => {
      // Doar ce era acolo: între timp poate a intrat din nou un avatar.
      old.forEach((node) => node.remove());
      if (slot && !slot.childElementCount) slot.classList.remove("cut");
    }, CROSSFADE_MS + 50);
  }
}

// Fața potrivită pe scaun apare după primul cadru decupat; dacă decuparea
// întârzie, apare cu masca fixă și se înlocuiește din mers.
const cutouts = new Map();
const FLAG_BEHIND = { profesor: { flagRightOf: .58, flagAbove: .49 } };
function revealAvatar(memberElement) {
  const slot = memberElement.querySelector(".avatar-slot");
  const video = slot?.querySelector("video");
  if (!video || !slot.classList.contains("fitted")) { showAvatar(memberElement); return; }
  let shown = false;
  const show = () => { if (!shown && video.isConnected && video.videoWidth) { shown = true; showAvatar(memberElement); } };
  window.setTimeout(show, 700);
  cutOut(video, show, FLAG_BEHIND[memberElement.dataset.member]).then((cut) => {
    if (cut && video.isConnected) cutouts.set(memberElement, cut);
    else if (!cut) show();
  });
}

// Înainte de oprirea sesiunii: ultimul cadru al avatarului rămâne pe loc
// (canvas), ca ieșirea să fie o topire înapoi în bucla comisiei, nu un
// ecran negru când fluxul video se închide.
function freezeAvatar(memberElement) {
  const video = memberElement?.querySelector(".avatar-slot video");
  const cut = cutouts.get(memberElement);
  if (cut) { // canvasul decupat ține deja ultimul cadru
    cut.freeze();
    cutouts.delete(memberElement);
    return;
  }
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
  return minutes <= 1 ? "aprox. 1 minut" : `aprox. ${minutes} minute`;
}

async function gatePost(path, body) {
  const response = await fetch(path, {
    method: "POST",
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
      const { ok, data } = await gatePost("/api/session/acquire", { client_id: clientId });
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
  const { ok, data } = await gatePost("/api/session/acquire", { client_id: clientId });
  if (!ok || !data.ticket_id) throw new Error("Sala nu este disponibilă");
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
    const schedule = () => { gatePollTimer = window.setTimeout(() => poll().catch((e) => { releaseGate(); reject(e); }), 5000); };
    const poll = async () => {
      if (!queued || !gateTicket) return resolve(null);
      const { ok, data: status } = await gatePost("/api/session/heartbeat", { ticket_id: gateTicket });
      if (!queued) return resolve(null);
      if (!ok) {
        // Bilet expirat cât așteptam: cerem altul, la coada cozii.
        const again = await gatePost("/api/session/acquire", { client_id: clientId });
        if (!again.ok || !again.data.ticket_id) throw new Error("Sala nu este disponibilă");
        if (!queued) {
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
  // Intrarea în sală: abia acum locul în gate (coada pentru sală), apoi
  // tokenul. Pregătirea din sala de așteptare nu ocupă locul. În mock, nimic.
  const config = await fetch("/api/config").then((r) => r.json()).catch(() => ({}));
  let ticket = null;
  if (!config.mock) {
    statusEl.textContent = "Se verifică dacă sala e liberă…";
    ticket = await acquireGate();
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
  room = new Room({ adaptiveStream: true, dynacast: true });

  room.on(RoomEvent.TrackSubscribed, (track, publication, participant) => {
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
    if (topic !== "comisia") return;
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
    statusEl.textContent = "Ședința s-a încheiat";
    setSession("ended");
    liveButton.disabled = false;
    releaseGate();
  });

  await room.connect(data.url, data.token);
  await room.localParticipant.setMicrophoneEnabled(true);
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
// Vocal: fiecare tur = o sesiune nouă a membrului ales, care spune replica
// directorului ({{first_line}}) și ascultă răspunsul. Când membrul a primit
// răspunsul și a încheiat (o replică fără întrebare, sau după o singură
// întrebare de clarificare), răspunsul ajunge la director și cuvântul trece
// la următorul membru. În scris: aceeași ordine, răspunsurile se tastează.

const MESSAGE_SETTLE_MS = 1800; // fără endOfSpeech: mesaj încheiat după această pauză
const STILL_SPEAKING_MS = 1600; // candidatul e considerat tăcut abia după atâta liniște
const NO_REPLY_MS = 5000;       // membrul nu mai răspunde după răspunsul candidatului
const MAX_FOLLOW_UPS = 2;       // clarificări pe care un membru le poate cere într-un tur
const THINKING_MS = 25000;      // candidatul abia a început: îl așteptăm, nu trecem mai departe
const CLOSING_MS = 2500;        // pauză în care candidatul își poate continua ultimul răspuns
const SPEECH_START_MS = 12000;  // legătură pornită, dar membrul nu spune nimic
const HANDOVER_GRACE_MS = 800;  // ultima silabă se aude înainte de schimbarea feței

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

function resetInterview() {
  Object.assign(interview, {
    id: null, mode: null, sheet: {}, textCase: null, notes: "", prepOvertime: 0,
    transcript: [], turn: null, ending: false, asked: 0,
  });
}

async function postJson(path, body, timeoutMs = 20000) {
  const response = await fetch(path, {
    method: "POST",
    signal: AbortSignal.timeout(timeoutMs),
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
  return data;
}

// Sosirea: fișa de prezentare.
function beginArrival(mode) {
  resetInterview();
  interview.mode = mode;
  hallNoticeEl.hidden = true;
  if (!sheetFieldsEl.childElementCount) renderSheetFields();
  showStep("sheet");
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
  interview.sheet = Object.fromEntries([...new FormData(sheetForm).entries()]
    .map(([k, v]) => [k, String(v).trim()]).filter(([, v]) => v));
  let data;
  try {
    data = await fetch("/api/unseen-text").then((r) => r.json());
  } catch {
    hallNotice("Biletul nu a putut fi extras. Verificați conexiunea și încercați din nou.");
    return;
  }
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
  $("#prepDone").disabled = false;
  $("#prepNotice").hidden = true;
  $("#prepWritten").hidden = true;
  $("#prepDone").textContent = interview.mode === "voice"
    ? "Am terminat pregătirea — intru în coadă pentru sală"
    : "Am terminat pregătirea — intru în sală";
  showStep("prep");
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
  prepTimer = window.setInterval(() => { remaining -= 1; tick(); }, 1000);
}

async function finishPreparation() {
  if ($("#prepDone").disabled) return;
  $("#prepDone").disabled = true;
  window.clearInterval(prepTimer);
  interview.notes = prepNotesEl.value.trim();
  prepNotesEl.disabled = true;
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
    } catch {
      failed = true;
    }
    liveButton.disabled = false;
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
  let data;
  try {
    data = await postJson("/api/interview/start", {
      sheet: interview.sheet,
      text_id: interview.textCase?.id || "",
      written_analysis: interview.notes,
      prep_overtime_seconds: interview.prepOvertime,
    });
  } catch (error) {
    await releaseGate();
    console.warn("Interviul nu a putut începe:", error.message);
    backToPreparation("Legătura cu comisia nu a reușit. Analiza dumneavoastră s-a păstrat; încercați din nou.");
    return;
  }
  interview.id = data.interview_id;
  // La intrare, fișa și copiile analizei scrise ajung la comisie.
  anam.transcript = [];
  anam.setEthicsContext(null);
  anam.enterRoom({ sheet: interview.sheet, textCase: interview.textCase, writtenAnalysis: interview.notes });
  clearTranscript();
  reportEl.hidden = true;
  setSession(interview.mode === "voice" ? "live" : "mock");
  if (interview.mode === "voice" && !config.mock) {
    mic.start();
    prepareCutout();
  }
  micEnabled = true;
  setMicLabel();
  statusEl.textContent = interview.mode === "voice" ? "În sală" : "Exercițiu în scris";
  await applyDecision(data.decision, { delay: 800 });
}

function answerProblem() {
  alertDesk("Răspunsul nu a ajuns la comisie. Verificați conexiunea și încercați din nou.");
  setCanSend(true);
}

// Membrul își formulează singur întrebarea, din ce s-a spus până acum.
async function improvise(decision, answer = "") {
  if (!answer && !decision.brief) return;
  const started = performance.now();
  const context = anam.contextSummary();
  try {
    const { url, decision: preview } = await postJson("/api/interview/improvise", {
      interview_id: interview.id, member_id: decision.member_id, answer, ticket_id: gateTicket,
    }, IMPROVISE_TIMEOUT_MS);
    if (!url) return;
    if (preview) decision = preview;
    const text = await askAgent(url, {
      timeoutMs: Math.max(1000, IMPROVISE_TIMEOUT_MS - (performance.now() - started)),
      variables: {
        context_summary: context,
        member_name: memberById(decision.member_id).name,
        first_line: "Vă ascult.",
        director_instruction: `PREGĂTIRE: formulezi acum replica ta de deschidere. ${decision.brief}`,
      },
    });
    const said = anam.transcript.filter((l) => l.role !== "user").map((l) => l.content);
    decision.first_line = acceptLine(text, said) || decision.first_line;
    return decision;
  } catch (error) {
    console.info("Se folosește întrebarea de rezervă:", error.message);
  }
}

async function applyDecision(decision, { delay = 0, finishSpeaking = null, handoffStart = null } = {}) {
  if (!decision || interview.ending) return;
  const { id } = interview;
  if (interview.mode === "written") {
    setCanSend(false);
    setQuestion(interview.asked ? "Comisia își notează răspunsul…" : "Comisia vă privește fișa…", { waiting: true });
  } else setQuestion("");
  if (interview.mode === "written") await improvise(decision);
  else {
    // Use a finished draft only if the candidate's final answer still matches.
    const turn = interview.turn;
    const draft = turn?.draft;
    if (draft && turn.draftAnswer === turn.answers.join(" ") && draft.member_id === decision.member_id &&
        draft.stage === decision.stage && draft.brief === decision.brief) decision.first_line = draft.first_line;
  }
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
    if (finishSpeaking) await finishSpeaking;
    if (interview.id === id && !interview.ending) deliberate(decision.first_line);
    return;
  }
  if (interview.mode === "voice") {
    await startVoiceTurn(decision, finishSpeaking, handoffStart);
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

async function startVoiceTurn(decision, finishSpeaking, handoffStart) {
  const turn = {
    decision,
    member: decision.member_id,
    answers: [],
    completed: new Set(),
    settleTimers: new Map(),
    noReplyTimer: null,
    starting: true,
    advancing: false,
    heard: 0,           // câte fragmente de răspuns avea la ultima întrebare
    followUps: 0,       // întrebări de clarificare puse după un răspuns
    closing: false,     // clarificarea a primit răspuns: turul se încheie
    writtenFallback: false,
    heardMember: false, // s-a auzit ceva în sesiunea curentă
    asked: false,       // întrebarea a fost rostită
    resumes: 0,
    handoffStart,
  };
  interview.turn = turn;
  setCaptions(captionsWanted);
  mockForm.hidden = true;
  setQuestion("");
  deskHintEl.textContent = `${memberById(turn.member).name} ia cuvântul…`;
  const result = await anam.switchTo(turn.member, {
    ticketId: gateTicket,
    firstLine: decision.first_line,
    instruction: decision.director_instruction,
    force: true,
    finishSpeaking,
  });
  if (interview.turn !== turn) return;
  turn.starting = false;
  if (result.superseded) return;
  if (!result.ok || result.fallback) {
    const reason = result.fallback ? "membrul nu are față live configurată"
      : result.error?.name === "NotAllowedError" ? "microfonul nu este accesibil; verificați permisiunile"
        : (result.error?.message || "eroare");
    voiceFallbackToWritten(turn, reason);
    return;
  }
  anam.setMicMuted(!micEnabled);
  watchForSpeech(turn);
  deskHintEl.textContent = interview.asked > 1 ? "" : "Răspundeți cu voce tare, în ritmul dumneavoastră. Pauzele de gândire sunt în regulă.";
}

// Legătura e pornită, dar membrul tace: întrebarea apare scrisă.
function watchForSpeech(turn) {
  window.clearTimeout(turn.speechTimer);
  turn.speechTimer = window.setTimeout(() => {
    if (interview.turn !== turn || turn.heardMember || turn.answers.length || turn.advancing || turn.writtenFallback) return;
    voiceFallbackToWritten(turn, "membrul nu răspunde");
  }, SPEECH_START_MS);
}

// Sesiunea s-a închis în timpul răspunsului: același membru ascultă mai departe.
async function resumeVoiceTurn(turn) {
  turn.resumes += 1;
  turn.starting = true;
  turn.heardMember = false;
  const result = await anam.switchTo(turn.member, {
    ticketId: gateTicket,
    firstLine: "Vă ascult, continuați.",
    instruction: "Legătura s-a întrerupt în timpul răspunsului. Nu repeta întrebarea; ascultă continuarea.",
    force: true,
  });
  if (interview.turn !== turn || result.superseded) return;
  turn.starting = false;
  if (!result.ok || result.fallback) { voiceFallbackToWritten(turn, "sesiunea s-a închis"); return; }
  anam.setMicMuted(!micEnabled);
  watchForSpeech(turn);
}

function onVoiceMessage(evt, memberId) {
  const turn = interview.turn;
  if (!turn || interview.mode !== "voice" || interview.ending || memberId !== turn.member) return;
  const message = [...anam.transcript].reverse().find((m) => m.id === evt.id);
  if (!message) return;
  if (evt.role !== "user") {
    if (evt.interrupted) message.interrupted = true;
    if (turn.completed.has(evt.id)) return;
    if (turn.closing || turn.advancing) {
      // O replică în plus nu se mai aude, deci nici nu se consemnează.
      anam.transcript = anam.transcript.filter((l) => l !== message);
      return;
    }
    if (!turn.heardMember && turn.handoffStart !== null) {
      performance.measure("comisia.handoff.first-transcript", { start: turn.handoffStart, end: performance.now() });
      turn.handoffStart = null;
    }
    turn.heardMember = true;
    setQuestion(message.content);
    window.clearTimeout(turn.noReplyTimer); // membrul vorbește: nu îi luăm rândul
  } else if (turn.closing) {
    window.clearTimeout(turn.noReplyTimer); // candidatul încă vorbește
  }
  if (turn.completed.has(evt.id)) return;
  window.clearTimeout(turn.settleTimers.get(evt.id));
  if (evt.endOfSpeech === true) completeVoiceMessage(turn, message);
  else turn.settleTimers.set(evt.id, window.setTimeout(() => completeVoiceMessage(turn, message), MESSAGE_SETTLE_MS));
}

function completeVoiceMessage(turn, message) {
  if (interview.turn !== turn || turn.completed.has(message.id) || turn.advancing) return;
  turn.completed.add(message.id);
  const text = String(message.content || "").trim();
  if (!text) return;
  if (message.role === "user") {
    turn.answers.push(text);
    if (!barelyStarted(turn) && !turn.writtenFallback && !config.mock) {
      const answer = turn.answers.join(" ");
      turn.draftAnswer = answer;
      turn.draft = null;
      improvise(turn.decision, answer).then((draft) => {
        if (turn.draftAnswer === answer) turn.draft = draft;
      });
    }
    addLine("Candidat", text, "candidate");
    window.clearTimeout(turn.noReplyTimer);
    if (turn.followUps >= MAX_FOLLOW_UPS && !barelyStarted(turn)) {
      // A răspuns și la clarificare: membrul tace de aici, ca să nu pornească
      // o întrebare la care candidatul nu ar mai apuca să răspundă.
      turn.closing = true;
      memberEl(turn.member)?.querySelectorAll("video, audio").forEach((el) => { el.muted = true; });
    }
    turn.noReplyTimer = window.setTimeout(() => advanceTurn(turn), turn.closing ? CLOSING_MS : barelyStarted(turn) ? THINKING_MS : NO_REPLY_MS);
    return;
  }
  turn.asked = true;
  addLine(speakerLine(turn.member), text, "active-speaker");
  window.clearTimeout(turn.noReplyTimer);
  // Membrul a încheiat: a primit răspunsul și nu mai întreabă. Cuvântul
  // trece mai departe; altfel așteptăm răspunsul la clarificare.
  if (!turn.answers.length) return;
  const kind = replyKind(text, message.interrupted);
  if (kind === "closing") advanceTurn(turn, true);
  else if (kind === "followUp") {
    turn.followUps += 1;
    turn.heard = turn.answers.length;
  } else {
    // Întrerupt sau doar un îndemn: dacă urmează tăcere, interviul merge mai departe.
    const wait = kind === "cut" && message.interrupted && !barelyStarted(turn) ? NO_REPLY_MS : THINKING_MS;
    turn.noReplyTimer = window.setTimeout(() => advanceTurn(turn), wait);
  }
}

// „Bună ziua”, „să mă gândesc”: încă nu e un răspuns.
function barelyStarted(turn) {
  // se numără doar ce a spus de la ultima întrebare a membrului
  return turn.answers.slice(turn.heard).join(" ").split(/\s+/).length < (turn.followUps ? 8 : 12);
}

const mic = new MicListener();
async function advanceTurn(turn, audibleClosing = false) {
  if (interview.turn !== turn || turn.advancing || interview.ending) return;
  // Niciodată peste candidat: transcrierea vine abia după ce tace, deci
  // singurul semn că încă vorbește e nivelul microfonului.
  window.clearTimeout(turn.noReplyTimer);
  if (!turn.writtenFallback && micEnabled && mic.silentFor() < STILL_SPEAKING_MS) {
    turn.noReplyTimer = window.setTimeout(() => advanceTurn(turn, audibleClosing), 300);
    return;
  }
  turn.advancing = true;
  const handoffStart = performance.now();
  // Membrul și-a încheiat rândul: nu se mai aude cât comisia formulează.
  const hush = () => memberEl(turn.member)?.querySelectorAll("video, audio").forEach((el) => { el.muted = true; });
  if (turn.closing) hush();
  turn.settleTimers.forEach((t) => window.clearTimeout(t));
  deskHintEl.textContent = "";
  const tail = audibleClosing ? new Promise((r) => window.setTimeout(r, HANDOVER_GRACE_MS)) : null;
  anam.setMicMuted(true);
  // „Mulțumesc” se aude până la capăt; ce ar mai spune după, nu.
  const hushTimer = window.setTimeout(() => { if (interview.turn === turn) hush(); }, 1800);
  let data;
  try {
    data = await postJson("/api/interview/answer", { interview_id: interview.id, text: turn.answers.join(" ") });
  } catch {
    window.clearTimeout(hushTimer);
    if (interview.turn !== turn || interview.ending) return;
    answerProblem();
    turn.advancing = false;
    turn.retries = (turn.retries || 0) + 1;
    if (turn.writtenFallback) {
      answerEl.value = turn.answers.pop() || "";
      anam.transcript.pop();
      mockForm.hidden = false;
    } else {
      anam.setMicMuted(!micEnabled);
      if (turn.retries <= 5) turn.noReplyTimer = window.setTimeout(() => advanceTurn(turn), 3000);
    }
    return;
  }
  window.clearTimeout(hushTimer);
  if (interview.turn === turn && !interview.ending) {
    await applyDecision(data.decision, { finishSpeaking: tail, handoffStart });
  }
}

// Fără față/voce pentru acest tur: întrebarea apare scrisă, răspunsul se
// tastează, iar interviul continuă (următorul tur reîncearcă vocal).
function voiceFallbackToWritten(turn, reason) {
  turn.writtenFallback = true;
  window.clearTimeout(turn.speechTimer);
  setCaptions(true);
  anam.stop();
  setCanSend(true);
  const line = turn.decision.first_line;
  setQuestion(line);
  if (!turn.asked) { // altfel e deja în stenogramă
    anam.transcript.push({ id: `fb-a-${Date.now()}`, role: "persona", content: line, member_id: turn.member, stage: anam.stage });
    addLine(speakerLine(turn.member), line, "active-speaker");
  }
  console.warn(`Vocea nu a pornit pentru ${turn.member}: ${reason}`);
  alertDesk(reason.startsWith("microfonul")
    ? "Microfonul nu este accesibil. Verificați permisiunile din browser; până atunci, răspundeți în scris."
    : "Legătura audio s-a întrerupt. Răspundeți în scris la această întrebare.");
  announce(`${activeLabel.textContent}: ${line}`);
  mockForm.hidden = false;
  answerEl.focus({ preventScroll: true });
}

function onVoiceClosed() {
  const turn = interview.turn;
  // Închiderile cerute de noi (schimbarea membrului) nu contează.
  if (!turn || interview.mode !== "voice" || interview.ending || turn.starting || turn.advancing || turn.writtenFallback) return;
  if (anam.client) return; // a închis o sesiune veche, cea curentă rulează
  if (turn.answers.length) advanceTurn(turn);
  else if (turn.asked && turn.resumes < 3) resumeVoiceTurn(turn);
  else voiceFallbackToWritten(turn, "sesiunea s-a închis");
}

function onVoiceError(error) {
  if (interview.mode === "voice" && interview.turn?.starting) return; // tratat în startVoiceTurn
  addLine("Sistem", `Față live: ${error.message || error}`);
}

// --- În scris (și turul vocal căzut pe scris) ---

mockForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const answer = answerEl.value.trim();
  if (!answer) { answerEl.focus(); return; }
  if (interview.mode === "written" && !canSend) return; // comisia încă formulează
  answerEl.value = "";
  addLine("Candidat", answer, "candidate");
  const turn = interview.turn;
  if (interview.mode === "voice" && turn?.writtenFallback) {
    anam.transcript.push({ id: `fb-u-${Date.now()}`, role: "user", content: answer, member_id: "", stage: anam.stage });
    mockForm.hidden = true;
    turn.answers.push(answer);
    advanceTurn(turn);
    return;
  }
  deskHintEl.textContent = "";
  setCanSend(false); // următoarea întrebare se formulează acum
  interview.transcript.push({ role: "user", message: answer, stage: anam.stage });
  anam.transcript.push({ id: `w-u-${interview.asked}`, role: "user", content: answer, member_id: "" });
  try {
    const data = await postJson("/api/interview/answer", { interview_id: interview.id, text: answer });
    await applyDecision(data.decision);
  } catch (error) {
    // răspunsul nu s-a pierdut: se poate retrimite
    setQuestion(interview.transcript.findLast((l) => l.role === "agent")?.message);
    interview.transcript.pop();
    anam.transcript.pop();
    answerEl.value = answer;
    answerProblem();
  }
});

answerEl.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
    event.preventDefault();
    mockForm.requestSubmit();
  }
});

// --- Deliberare și fișa de evaluare ---

let deliberationTimer = null;
function deliberate(closingLine) {
  if (interview.ending) return;
  interview.ending = true;
  interview.turn = null;
  passageEl.hidden = true;
  mic.stop();
  anam.stop();
  setActive("presedinte", "deliberare");
  const line = closingLine || config.transitions?.deliberare || "Vă mulțumim. Vă rugăm să așteptați afară, pe hol; comisia deliberează.";
  setQuestion(line);
  addLine(speakerLine("presedinte"), line, "active-speaker");
  setSession("deliberating");
  statusEl.textContent = "Comisia deliberează";
  announce(`${line} Comisia deliberează.`);
  activeLabel.focus({ preventScroll: true });
  window.scrollTo(0, 0);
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

async function finishDeliberation() {
  const { id } = interview;
  window.clearInterval(deliberationTimer);
  deliberationTimer = null;
  $("#skipButton").hidden = true;
  $("#retryReport").hidden = true;
  deskHintEl.textContent = "";
  const transcript = interview.mode === "voice"
    ? anam.transcript.filter((l) => String(l.content || "").trim())
      .map((l) => ({ role: l.role === "user" ? "user" : "agent", message: l.content, member_id: l.member_id || "", stage: l.stage || "" }))
    : interview.transcript;
  const closing = config.transitions?.final || "Deliberarea s-a încheiat. Vă mulțumim pentru participare.";
  setQuestion(closing);
  setSession("ended");
  try {
    const data = await postJson("/api/report", {
      ticket_id: gateTicket,
      transcript,
      text_notes: interview.notes,
      prep_overtime_seconds: interview.prepOvertime,
    });
    if (interview.id !== id) return; // a început deja altă simulare
    showReport(data.report);
    statusEl.textContent = "Fișa de evaluare e gata";
  } catch (error) {
    if (interview.id !== id) return;
    console.warn("Fișa de evaluare:", error.message);
    alertDesk("Fișa de evaluare nu a putut fi generată.");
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
  else anam.setMicMuted(!micEnabled);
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

returnButton.addEventListener("click", async () => {
  window.clearInterval(deliberationTimer);
  window.clearInterval(prepTimer);
  mic.stop();
  await anam.stop();
  await releaseGate();
  resetInterview();
  captionsWanted = false;
  setCaptions(false);
  answerEl.value = "";
  clockEl.hidden = true;
  passageEl.hidden = true;
  setSession("idle");
  setWaiting("idle");
  reportEl.hidden = true;
  setActive("presedinte", "prezentare");
  setQuestion("");
  clearTranscript();
  statusEl.textContent = readyStatus;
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
  if (!config.mock && !(config.missing_live || []).length) {
    // Calea veche, LiveKit, dacă e configurată.
    liveButton.disabled = true;
    leaveLanding();
    setWaiting("connecting");
    connectLive().catch(async (error) => {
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
$("#sheetBack").addEventListener("click", () => setWaiting("idle"));
sheetForm.addEventListener("submit", (event) => { event.preventDefault(); drawTicket(); });
$("#prepDone").addEventListener("click", finishPreparation);
$("#prepWritten").addEventListener("click", () => { interview.mode = "written"; finishPreparation(); });

// Tab închis fără „Încheiați”: eliberăm locul imediat; heartbeat-ul e plasa
// de siguranță dacă beacon-ul nu ajunge.
window.addEventListener("beforeunload", () => {
  if (!gateTicket) return;
  const blob = new Blob([JSON.stringify({ ticket_id: gateTicket })], { type: "application/json" });
  navigator.sendBeacon("/api/session/release", blob);
});

renderMembers();
setupExamples({
  motivation: memberById("presedinte"),
  reading: memberById("profesor"),
  ethics: memberById("judecator-civil"),
});
setSession("idle");

function setAvailability(data) {
  const voice = Boolean(data) && ((facesReady() && !data.mock) || (data.mock && simulate) ||
    (!data.mock && !(data.missing_live || []).length));
  liveButton.hidden = !voice;
  const format = $("#format");
  format.textContent = voice
    ? "Depuneți fișa, pregătiți textul la prima vedere, apoi răspundeți comisiei cu voce tare. La\u00a0final, primiți o evaluare orientativă."
    : `Cei cinci membri ai comisiei virtuale vă pun întrebări și continuă de la răspunsurile dumneavoastră. La\u00a0final, primiți o evaluare orientativă.`;
  if (!data) {
    format.textContent = "Simularea nu este disponibilă acum. Reîncărcați pagina peste câteva minute.";
    mockButton.disabled = true;
  }
  readyStatus = voice
    ? "Simulare independentă de INM. Doar interviul vocal necesită microfon."
    : "Simulare independentă de INM. Momentan, doar în scris.";
  $("#availability").textContent = readyStatus;
  statusEl.textContent = voice ? "Sala e pregătită" : "Exercițiu în scris";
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
        const turn = interview.turn;
        if (!turn) return false;
        const member = turn.member;
        anam.receive({ id: `sim-u-${Date.now()}`, role: "user", content: text, endOfSpeech: true }, member);
        // ca agenții reali: membrul încheie cu o replică fără întrebare
        window.setTimeout(() => anam.receive({ id: `sim-a-${Date.now()}`, role: "persona", content: "Mulțumesc.", endOfSpeech: true }, member), 300);
        return true;
      };
    }
  })
  .catch(() => setAvailability(null));
