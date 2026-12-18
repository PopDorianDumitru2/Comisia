import { AnamSeatManager } from "./anam.js";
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

const membersEl = document.querySelector("#members");
const transcriptEl = document.querySelector("#transcript");
const statusEl = document.querySelector("#status");
const stageLabel = document.querySelector("#stageLabel");
const activeLabel = document.querySelector("#activeLabel");
const reportEl = document.querySelector("#report");
const mockButton = document.querySelector("#mockButton");
const liveButton = document.querySelector("#liveButton");
const muteButton = document.querySelector("#muteButton");
const endButton = document.querySelector("#endButton");
const mockForm = document.querySelector("#mockForm");
const answerEl = document.querySelector("#answer");
const waitingHallEl = document.querySelector("#waitingHall");
const waitingTitleEl = document.querySelector("#waitingTitle");
const waitingTextEl = document.querySelector("#waitingText");
const waitingTicketEl = document.querySelector("#waitingTicket");
const queuePositionEl = document.querySelector("#queuePosition");
const queueWaitEl = document.querySelector("#queueWait");

// Sala de așteptare: candidatul așteaptă să fie chemat; coada se vede pe
// bilet, iar la admitere ușa „se deschide” (scena se stinge spre sală).
function setWaiting(state, position = null, waitSeconds = null) {
  if (!waitingHallEl) return;
  if (state === "called") {
    waitingTitleEl.textContent = "Sunteți chemat în sală";
    waitingTextEl.textContent = "Poftiți. Comisia vă așteaptă.";
    waitingTicketEl.hidden = true;
    waitingHallEl.classList.remove("hidden");
    window.setTimeout(() => waitingHallEl.classList.add("called"), 60);
    window.setTimeout(() => waitingHallEl.classList.add("hidden"), 750);
    return;
  }
  waitingHallEl.classList.remove("called", "hidden");
  if (state === "queued") {
    waitingTitleEl.textContent = "Așteptați să fiți chemat";
    waitingTextEl.textContent = "Comisia e ocupată cu alt candidat. Sesiunea lui nu e întreruptă; veți fi chemat când se eliberează sala.";
    waitingTicketEl.hidden = false;
    queuePositionEl.textContent = position ?? "—";
    queueWaitEl.textContent = waitSeconds ? `· așteptare estimată ${formatWait(waitSeconds)}` : "";
  } else {
    waitingTitleEl.textContent = "Sala de așteptare";
    waitingTextEl.textContent = "Așteptați să fiți chemat. Comisia vă va invita în sală când vă vine rândul.";
    waitingTicketEl.hidden = true;
  }
}

let activeId = "presedinte";
let prewarmId = null;
let room = null;
let micEnabled = true;
// Session gate: un singur candidat live odată (limita Simli). Restul
// așteaptă în coadă; nu pornim niciodată peste o sesiune activă.
const clientId = (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random());
let gateTicket = null;
let gateHeartbeatTimer = null;
let gatePollTimer = null;
let queued = false;
let mockStep = 0;
let mockTranscript = [];

// Tranziție lină loop <-> avatar: crossfade scurt, aceeași poziție/framing,
// loopul rămâne sub avatar ca fallback dacă video-ul live cade.
const CROSSFADE_MS = 250;
// Întârziere audio la redare, ca vocea să nu pornească înaintea gurii
// animate. Vine din /api/config sau din evenimentul director (COMISIA_AV_SYNC_MS).
let avSyncMs = 150;
let avatarPresent = false;
const audioGraphs = new Map(); // element audio -> { ctx, delay, panner }

const MOCK_SCRIPT = [
  ["presedinte", "prezentare", "Prezentați-vă prin experiența dumneavoastră personală și profesională și spuneți-ne de ce doriți să deveniți magistrat."],
  ["psiholog", "prezentare", "Ce parte din motivația dumneavoastră ar rămâne dacă am scoate salariul, prestigiul și siguranța?"],
  ["procuror", "prezentare", "De ce judecător și nu procuror? Concret, nu definiții."],
  ["judecator-civil", "prezentare", "Ce defect personal ar putea să vă afecteze în sală și cum îl țineți sub control?"],
  ["presedinte", "text", "Trecem la textul la prima vedere. Care este teza și unde este punctul slab al argumentului?"],
  ["judecator-civil", "text", "Formulați contraargumentul cel mai puternic împotriva propriei concluzii."],
  ["profesor", "text", "Ce înseamnă această idee pentru omul care pierde procesul?"],
  ["judecator-civil", "etica", "O rudă vă cere un sfat despre un dosar aflat pe rolul instanței dumneavoastră. Ce faceți, concret?"],
  ["procuror", "etica", "Chiar dacă intenția e bună, ce aparență creați în exterior?"],
  ["presedinte", "etica", "Care este măsura procedurală pe care o luați, nu doar intenția morală?"],
];

function memberById(id) {
  return MEMBERS.find((member) => member.id === id) || MEMBERS.find((m) => m.id === "presedinte");
}

// Loopuri de ascultare per membru: idle (aproape nemișcat, doar clipit),
// nodding (varianta inițială, loops/{asset}.mp4), notes (scrie notițe),
// thinking (privește în lături, își atinge bărbia). Rotație aleatorie
// ponderată la fiecare ciclu, cu idle dominant, ca membrii să nu dea din
// cap constant și nici sincron. Victor: assetul de loop e membru-tacut,
// deși felia de scaun e seat-profesor.jpg.
const LOOP_VARIANTS = [
  { suffix: "-idle", weight: 55 },
  { suffix: "", weight: 15 }, // nodding
  { suffix: "-notes", weight: 15 },
  { suffix: "-thinking", weight: 15 },
];
const LOOP_ASSET = { profesor: "membru-tacut" };

function loopSrc(member, suffix) {
  return `assets/loops/${LOOP_ASSET[member.asset] || member.asset}${suffix}.mp4`;
}

function pickLoopVariant(currentSuffix = null) {
  const total = LOOP_VARIANTS.reduce((sum, v) => sum + v.weight, 0);
  let roll = Math.random() * total;
  let picked = LOOP_VARIANTS[0];
  for (const variant of LOOP_VARIANTS) {
    roll -= variant.weight;
    if (roll <= 0) { picked = variant; break; }
  }
  // O variantă activă (nodding/notes/thinking) nu se repetă imediat;
  // idle poate urma după idle — tocmai asta e calmul căutat.
  if (picked.suffix !== "-idle" && picked.suffix === currentSuffix) {
    picked = LOOP_VARIANTS[0];
  }
  return picked.suffix;
}

// Două elemente <video> suprapuse per scaun, sub posterul neutru și sub
// slotul avatarului live: unul redă, celălalt preîncarcă următoarea
// variantă; la final de ciclu facem crossfade între ele. Fără atributul
// loop — ciclul e condus de evenimentul ended, ca să putem roti varianta.
// Desincronizare: variantă inițială aleatorie + offset aleatoriu în clip.
function startMemberLoop(memberElement, member) {
  const videos = [...memberElement.querySelectorAll("video.member-loop")];
  if (videos.length !== 2) return;
  if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
  let front = 0;
  let currentSuffix = pickLoopVariant();
  const play = (video, seekRandom = false) => {
    video.muted = true;
    if (seekRandom) {
      video.addEventListener("loadedmetadata", () => {
        if (Number.isFinite(video.duration) && video.duration > 0) {
          video.currentTime = Math.random() * video.duration * 0.8;
        }
      }, { once: true });
    }
    video.play?.().catch(() => { /* posterul rămâne vizibil dedesubt */ });
  };
  let nextSuffix = pickLoopVariant(currentSuffix);
  const preloadBack = () => {
    const back = videos[1 - front];
    back.dataset.suffix = nextSuffix;
    back.src = loopSrc(member, nextSuffix);
    back.load?.();
  };
  videos[front].dataset.suffix = currentSuffix;
  videos[front].src = loopSrc(member, currentSuffix);
  videos[front].classList.add("loop-front");
  play(videos[front], true);
  preloadBack();
  videos.forEach((video, index) => {
    video.addEventListener("ended", () => {
      if (index !== front) return;
      const back = videos[1 - front];
      const swap = () => {
        back.classList.add("loop-front");
        videos[front].classList.remove("loop-front");
        front = 1 - front;
        currentSuffix = nextSuffix;
        nextSuffix = pickLoopVariant(currentSuffix);
        play(back);
        preloadBack();
      };
      if (back.readyState >= 2) {
        swap();
      } else {
        back.addEventListener("canplay", swap, { once: true });
        // Plasă de siguranță: dacă următorul clip nu se încarcă, repornim
        // varianta curentă în loc să rămânem pe un cadru înghețat.
        window.setTimeout(() => {
          if (videos[front].ended && !back.classList.contains("loop-front")) {
            videos[front].currentTime = 0;
            play(videos[front]);
          }
        }, 1200);
      }
    });
    // Clip lipsă/corupt: cădem pe idle, apoi pe poster (fără buclă de erori).
    video.addEventListener("error", () => {
      if (video.dataset.suffix !== "-idle" && index === front) {
        currentSuffix = "-idle";
        video.dataset.suffix = "-idle";
        video.src = loopSrc(member, "-idle");
        play(video);
      }
    }, true);
  });
}

function renderMembers() {
  // O singură scenă continuă (fotografia comisia-5.webp dedesubt); fiecare
  // membru e doar regiunea scaunului lui peste fotografie: felia identică
  // din poză ca poster neutru + slotul avatarului live aliniat pe scaun.
  membersEl.innerHTML = MEMBERS.map((member) => `
    <article class="member" data-member="${member.id}">
      <img class="poster" src="assets/seat-${member.asset}.jpg" alt="" aria-hidden="true" />
      <video class="member-loop" muted autoplay playsinline preload="auto" poster="assets/seat-${member.asset}.jpg" aria-hidden="true"></video>
      <video class="member-loop" muted playsinline preload="auto" aria-hidden="true"></video>
      <img class="neutral-poster" src="assets/seat-${member.asset}.jpg" alt="" aria-hidden="true" />
      <div class="avatar-slot" aria-hidden="true"></div>
      <div class="member-label"><strong><span class="fn">${member.name.split(" ")[0]} </span>${member.name.split(" ").slice(1).join(" ")}</strong><span>${member.role.replace("Judecător, președinta comisiei", "Judecător · președinte")}</span></div>
    </article>
  `).join("");
  MEMBERS.forEach((member) => {
    const el = membersEl.querySelector(`[data-member="${member.id}"]`);
    if (el) startMemberLoop(el, member);
  });
  setActive(activeId, "prezentare");
}

function setActive(id, stage = null, nextId = null) {
  activeId = id;
  prewarmId = nextId && nextId !== id ? nextId : null;
  const active = memberById(id);
  document.querySelectorAll(".member").forEach((el) => {
    const isActive = el.dataset.member === id;
    el.classList.toggle("active", isActive);
    // Pre-warm: următorul membru probabil se „așază” în poza neutră peste
    // loop, ca intrarea avatarului să nu fie un salt de postură.
    el.classList.toggle("prewarm", el.dataset.member === prewarmId);
  });
  activeLabel.textContent = `${active.name} · ${active.role}`;
  if (stage) stageLabel.textContent = `Etapa: ${stage}`;
}

function memberEl(id) {
  return document.querySelector(`[data-member="${id}"]`);
}

// Anam: o sesiune per tur, în scaunul membrului activ, peste posterul neutru.
// În mock clientul e fals (etichetat MOCK ANAM); live, tokenul vine de la
// server. Membru fără avatar încă -> rămâne pe loop.
const anam = new AnamSeatManager({
  getSeat: (id) => {
    const el = memberEl(id);
    if (!el) return null;
    return {
      slot: el.querySelector(".avatar-slot"),
      show: () => showAvatar(el),
      hide: (remove) => hideAvatar(el, remove),
    };
  },
  onFallback: (id) => addLine("Sistem", `${memberById(id).name} nu are încă față Anam; rămâne pe loop.`),
  onToolSwitch: (id) => { setActive(id); anam.switchTo(id, { ticketId: gateTicket }); },
  onError: (error) => addLine("Sistem", `Anam: ${error.message || error}`),
});

// Avatarul intră prin crossfade peste posterul neutru; loopul rămâne dedesubt.
function showAvatar(memberElement) {
  if (!memberElement) return;
  memberElement.classList.add("avatar-on");
  avatarPresent = true;
  refreshAudioDelay();
}

// La ieșire, avatarul se stinge peste posterul neutru, apoi poza neutră
// se topește înapoi în loop (clasa prewarm/active controlează posterul).
function hideAvatar(memberElement, removeAfter = false) {
  if (!memberElement) return;
  memberElement.classList.remove("avatar-on");
  if (!document.querySelector(".member.avatar-on")) {
    avatarPresent = false;
    refreshAudioDelay();
  }
  if (removeAfter) {
    window.setTimeout(() => {
      memberElement.querySelectorAll("video.avatar-live").forEach((el) => el.remove());
    }, CROSSFADE_MS);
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

function addLine(speaker, text, kind = "") {
  const line = document.createElement("div");
  line.className = `line ${kind}`;
  line.innerHTML = `<b></b><p></p>`;
  line.querySelector("b").textContent = speaker;
  line.querySelector("p").textContent = text;
  transcriptEl.appendChild(line);
  transcriptEl.scrollTop = transcriptEl.scrollHeight;
}

function showReport(report) { renderReport(reportEl, report); }

function startMock() {
  setWaiting("called");
  mockStep = 0;
  mockTranscript = [];
  transcriptEl.innerHTML = "";
  reportEl.hidden = true;
  statusEl.textContent = "Demo mock activ";
  const [id, stage, question] = MOCK_SCRIPT[mockStep];
  setActive(id, stage, MOCK_SCRIPT[mockStep + 1]?.[0]);
  anam.switchTo(id);
  const member = memberById(id);
  mockTranscript.push({ role: "agent", message: question, member_id: id });
  addLine(`${member.name} · ${member.role}`, question, "active-speaker");
  answerEl.focus();
}

mockButton.addEventListener("click", startMock);

mockForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const answer = answerEl.value.trim();
  if (!answer) return;
  mockTranscript.push({ role: "user", message: answer });
  addLine("Candidat", answer, "candidate");
  answerEl.value = "";
  mockStep += 1;
  if (mockStep >= MOCK_SCRIPT.length) {
    anam.stop();
    setActive("presedinte", "final");
    addLine("Elena Vasilescu · Judecător, președinta comisiei", "Interviul s-a încheiat. Vă mulțumim.", "active-speaker");
    fetch("/api/report", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ transcript: mockTranscript }),
    }).then((r) => r.json()).then((data) => {
      if (data.report) showReport(data.report);
    }).catch(() => addLine("Sistem", "Raportul backend nu a răspuns; pornește token serverul."));
    statusEl.textContent = "Demo mock încheiat";
    return;
  }
  const [id, stage, question] = MOCK_SCRIPT[mockStep];
  setActive(id, stage, MOCK_SCRIPT[mockStep + 1]?.[0]);
  anam.switchTo(id);
  const member = memberById(id);
  mockTranscript.push({ role: "agent", message: question, member_id: id });
  window.setTimeout(() => addLine(`${member.name} · ${member.role}`, question, "active-speaker"), 450);
});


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
  return { ok: response.ok, data: await response.json().catch(() => ({})) };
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
    const { ok } = await gatePost("/api/session/heartbeat", { ticket_id: gateTicket });
    if (!ok) {
      // Locul a expirat (heartbeat pierdut). Nu forțăm intrarea peste
      // altcineva; candidatul cere din nou un loc.
      stopGateTimers();
      gateTicket = null;
      statusEl.textContent = "Locul a expirat. Apasă din nou „Conectează live”.";
      liveButton.disabled = false;
    }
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
  const { data } = await gatePost("/api/session/acquire", { client_id: clientId });
  gateTicket = data.ticket_id;
  if (data.admitted) { setWaiting("called"); return gateTicket; }
  queued = true;
  liveButton.disabled = true;
  endButton.disabled = false;
  endButton.textContent = "Renunță la coadă";
  const showQueue = (status) => {
    setWaiting("queued", status.position, status.estimated_wait_seconds);
    statusEl.textContent =
      `Comisia e ocupată. Ești pe locul ${status.position} în coadă, ` +
      `așteptare estimată ${formatWait(status.estimated_wait_seconds)}.`;
  };
  showQueue(data);
  addLine("Sistem", "Comisia e ocupată cu alt candidat. Aștepți în coadă, sesiunea lui nu e întreruptă.");
  return new Promise((resolve) => {
    const poll = async () => {
      if (!queued || !gateTicket) return resolve(null);
      const { ok, data: status } = await gatePost("/api/session/heartbeat", { ticket_id: gateTicket });
      if (!ok) {
        // Bilet expirat cât așteptam: cerem altul, la coada cozii.
        const again = await gatePost("/api/session/acquire", { client_id: clientId });
        gateTicket = again.data.ticket_id;
        if (again.data.admitted) {
          queued = false;
          endButton.textContent = "Încheie";
          return resolve(gateTicket);
        }
        showQueue(again.data);
      } else if (status.admitted) {
        queued = false;
        endButton.textContent = "Încheie";
        setWaiting("called");
        statusEl.textContent = "E rândul tău. Te conectez…";
        return resolve(gateTicket);
      } else {
        showQueue(status);
      }
      gatePollTimer = window.setTimeout(poll, 5000);
    };
    gatePollTimer = window.setTimeout(poll, 5000);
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
    statusEl.textContent = "Verific dacă comisia e liberă…";
    ticket = await acquireGate();
    if (!ticket) {
      statusEl.textContent = "Ai renunțat la coadă.";
      liveButton.disabled = false;
      endButton.disabled = true;
      endButton.textContent = "Încheie";
      return;
    }
    startGateHeartbeat();
  }
  statusEl.textContent = "Cer token LiveKit…";
  const response = await fetch(ticket ? `/api/token?ticket_id=${encodeURIComponent(ticket)}` : "/api/token");
  const data = await response.json();
  if (!response.ok || data.mock) {
    if (ticket && !data.mock) await releaseGate();
    liveButton.disabled = false;
    statusEl.textContent = data.message || data.error || "Live indisponibil";
    addLine("Sistem", `Nu pot porni live: ${(data.missing || []).join(", ") || data.message || data.error || "configurație incompletă"}`);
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
    statusEl.textContent = "Deconectat";
    muteButton.disabled = true;
    endButton.disabled = true;
    liveButton.disabled = false;
    releaseGate();
  });

  await room.connect(data.url, data.token);
  await room.localParticipant.setMicrophoneEnabled(true);
  micEnabled = true;
  muteButton.disabled = false;
  endButton.disabled = false;
  muteButton.textContent = "Microfon: pornit";
  statusEl.textContent = `Live în camera ${data.room}`;
  addLine("Sistem", "Ești în sală. Comisia va începe interviul.");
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

liveButton.addEventListener("click", () => {
  liveButton.disabled = true;
  connectLive().catch(async (error) => {
    await releaseGate();
    liveButton.disabled = false;
    console.error(error);
    statusEl.textContent = "Eroare la conectare";
    addLine("Sistem", error.message || "Eroare necunoscută la conectarea LiveKit.");
  });
});

muteButton.addEventListener("click", async () => {
  if (!room) return;
  micEnabled = !micEnabled;
  await room.localParticipant.setMicrophoneEnabled(micEnabled);
  muteButton.textContent = micEnabled ? "Microfon: pornit" : "Microfon: oprit";
});

endButton.addEventListener("click", async () => {
  if (queued) {
    queued = false;
    if (gateCancelResolve) gateCancelResolve();
    await releaseGate();
    return;
  }
  await anam.stop();
  if (room) await room.disconnect(); // Disconnected eliberează gate-ul
  else await releaseGate();
  room = null;
});

// Tab închis fără „Încheie”: eliberăm locul imediat; heartbeat-ul e plasa
// de siguranță dacă beacon-ul nu ajunge.
window.addEventListener("beforeunload", () => {
  if (!gateTicket) return;
  const blob = new Blob([JSON.stringify({ ticket_id: gateTicket })], { type: "application/json" });
  navigator.sendBeacon("/api/session/release", blob);
});

renderMembers();
fetch("/api/config")
  .then((response) => response.json())
  .then((config) => {
    if (Number.isFinite(config.av_sync_ms)) avSyncMs = config.av_sync_ms;
    window.__comisiaAnamEnabled = Boolean(config.anam?.enabled);
    statusEl.textContent = config.mock ? "Mod mock pregătit" : "Live pregătit";
  })
  .catch(() => {
    statusEl.textContent = "Frontend static; pornește token serverul pentru live";
  });
