// Manager Anam: o sesiune per tur de vorbire, în scaunul membrului activ.
//
// Flux: directorul (sau pagina de test) cere switchTo(memberId); închidem
// sesiunea curentă, cerem session token de la serverul nostru (cheile rămân
// pe server), pornim clientul Anam în slotul membrului și facem crossfade
// peste posterul neutru. Membru fără avatar încă -> fallback pe loop.
//
// ATENȚIE (mismatch cunoscut): închiderea sesiunii Anam închide și conversația
// ElevenLabs din spate; sesiunea următoare pornește agentul următor de la
// zero. Contextul se poartă prin context_summary (dynamic variable), iar
// transferul intern dintre agenții ElevenLabs NU emite un eveniment documentat
// către browser: fața se schimbă doar când directorul/frontendul cere
// switchTo() sau când agentul apelează client tool-ul `switch_face`
// (trebuie adăugat în dashboardul ElevenLabs pe fiecare agent).

import { startSimliSeat } from "./simli.js";

const SDK_URL = "https://cdn.jsdelivr.net/npm/@anam-ai/js-sdk@4.31.0/+esm";
// Ruta comună pentru fețe: serverul alege furnizorul (COMISIA_FACE_PROVIDER).
const FACE_SESSION_URL = "/api/face/session";

// Fără niciun sunet la intrare, Anam închide sesiunea după ~20 s, în mijlocul unei
// replici lungi. Îi dăm un ton imperceptibil în locul microfonului.
let quietStream = null;
function quietInput() {
  if (!quietStream) {
    const ctx = new AudioContext();
    const tone = ctx.createOscillator();
    const level = ctx.createGain();
    const out = ctx.createMediaStreamDestination();
    level.gain.value = .0005;
    tone.connect(level).connect(out);
    tone.start();
    quietStream = out.stream;
  }
  return quietStream.clone();
}

export class FakeAnamClient {
  // Client fals pentru mock: nu atinge rețeaua, doar marchează slotul.
  // Dacă primește replica directorului, o „rostește” ca mesaj text complet,
  // ca fluxul interviului să poată fi parcurs fără minute consumate.
  constructor(memberId, seat, provider = "anam", { firstLine = "", onMessage = null } = {}) {
    this.memberId = memberId;
    this.provider = provider;
    this.seat = seat;
    this.stopped = false;
    this.listeners = new Map();
    this.firstLine = firstLine;
    this.onMessage = onMessage;
  }
  addListener(event, fn) { this.listeners.set(event, fn); }
  removeListener(event) { this.listeners.delete(event); }
  registerToolCallHandler() { return () => {}; }
  async streamToVideoElement() {
    const badge = document.createElement("div");
    badge.className = "mock-avatar";
    badge.textContent = `MOCK ${this.provider.toUpperCase()} · ${this.memberId}`;
    this.seat.slot.replaceChildren(badge);
    this.seat.show();
    if (this.firstLine && this.onMessage) {
      const id = `mock-${this.memberId}-${Date.now()}`;
      setTimeout(() => {
        if (!this.stopped) this.onMessage({ id, role: "persona", content: this.firstLine, endOfSpeech: true });
      }, 300);
    }
  }
  muteInputAudio() {}
  unmuteInputAudio() {}
  async stopStreaming() {
    this.stopped = true;
    this.seat.hide(true);
  }
}

export class AnamSeatManager {
  constructor({
    nameOf = (id) => id,   // numele membrului, pentru firul discuției
    getSeat,               // (memberId) -> { slot, show(), hide(remove) }
    fetchFn = (...args) => fetch(...args),
    clientFactory = null,  // injectabil pentru teste
    hearsCandidate = true, // false: fața doar rostește replica, aplicația ascultă candidatul
    onTranscript = () => {},
    onFallback = () => {},
    onToolSwitch = () => {},
    onClosed = () => {},
    onError = () => {},
  }) {
    this.getSeat = getSeat;
    this.nameOf = nameOf;
    this.stage = ""; // partea probei, dată de director; însoțește fiecare replică
    this.fetchFn = fetchFn;
    this.clientFactory = clientFactory;
    this.hearsCandidate = hearsCandidate;
    this.onTranscript = onTranscript;
    this.onFallback = onFallback;
    this.onToolSwitch = onToolSwitch;
    this.onClosed = onClosed;
    this.onError = onError;
    this.currentMember = null;
    this.client = null;
    this.attempt = 0;
    this.streamWork = Promise.resolve();
    this.transcript = []; // pentru context_summary la următorul tur
    this.extraContext = ""; // text la prima vedere + analiza scrisă (după intrare)
    this.sheetContext = ""; // fișa de prezentare, depusă la sosire
    this.ethicsContext = ""; // speța citită candidatului la etapa eticii
    // Ca în metodologia oficială: pregătirea scrisă (30 min) e în sala de
    // așteptare, înainte de intrare; copiile analizei scrise + fișa ajung la
    // comisie abia la intrarea în sală. Înainte de enterRoom(), contextul
    // comisiei NU conține fișa/analiza scrisă.
    this.enteredRoom = false;
    this.writtenAnalysis = "";
  }

  // Rezumat structurat anti-repetare, purtat ca dynamic variable
  // {{context_summary}} în promptul agentului următor (fiecare sesiune Anam
  // = conversație ElevenLabs nouă, fără memorie comună). Separăm explicit
  // întrebările deja puse de afirmațiile candidatului, ca agentul să știe
  // ce teme sunt acoperite și la ce cuvinte exacte poate reveni.
  // Etapa text la prima vedere: pregătită în scris în sala de așteptare
  // (30 de minute oficial), susținută oral după intrare. La intrare copiile
  // analizei scrise ajung la comisie (metodologia oficială), deci analiza
  // scrisă (notițe tastate + OCR din poză) intră în context_summary abia
  // după enterRoom(); înainte de intrare contextul nu o conține.
  setUnseenTextContext(textCase, writtenAnalysis = "") {
    if (!textCase) { this.extraContext = ""; this.writtenAnalysis = ""; return; }
    this.writtenAnalysis = String(writtenAnalysis || "").trim().slice(0, 8000);
    const lines = [
      "ETAPA: analiza textului la prima vedere (pregătită în scris înainte de intrarea în sală, susținută oral).",
      `Textul extras (${textCase.kind || "text"}): „${textCase.text}”`,
    ];
    if (this.enteredRoom && this.writtenAnalysis) {
      lines.push("ANALIZA SCRISĂ A CANDIDATULUI (copii predate comisiei la intrarea în sală):\n" + this.writtenAnalysis);
    }
    lines.push(
      "Instrucțiune: cere candidatului să-și prezinte oral analiza (teză, argumente, " +
        "contraargument, concluzie), ascultă fără să-l întrerupi la început, apoi pune " +
        "întrebări de follow-up din text, din analiza lui scrisă și din prezentarea orală. " +
        "Evaluează structura, gândirea critică și legătura cu realitatea socială.",
    );
    this.extraContext = lines.join("\n");
    this._textCase = textCase;
  }

  // Intrarea în sală (admis din coadă): abia acum fișa + copiile analizei
  // scrise ajung la comisie, ca în proba reală.
  enterRoom({ sheet = null, textCase = null, writtenAnalysis = "" } = {}) {
    this.enteredRoom = true;
    if (sheet) this.setPresentationSheet(sheet);
    if (textCase) this.setUnseenTextContext(textCase, writtenAnalysis);
    else if (this._textCase) this.setUnseenTextContext(this._textCase, writtenAnalysis || this.writtenAnalysis);
  }

  setPresentationSheet(sheet) {
    const lines = Object.entries(sheet || {}).filter(([, v]) => String(v || "").trim())
      .map(([k, v]) => `- ${k}: ${String(v).trim().slice(0, 500)}`);
    this.sheetContext = lines.length
      ? "FIȘA DE PREZENTARE A CANDIDATULUI (poți întreba din ea, verifică coerența):\n" + lines.join("\n")
      : "";
  }

  setEthicsContext(caseObj) {
    this.ethicsContext = caseObj
      ? `ETAPA: speța de etică profesională. Speța a fost deja citită candidatului de președintă; nu o reciti: ${caseObj.text} ` +
        "Întreabă despre problemă, persoane afectate, " +
        "valori în conflict, regulă aplicabilă, decizie și măsuri concrete. " +
        "Fără note/feedback în timpul interviului."
      : "";
  }

  // full: pentru formularea întrebării, analiza scrisă încape întreagă; fețele
  // live primesc varianta scurtă.
  contextSummary({ full = false } = {}) {
    // Discuția în ordine, cu nume: membrii se pot lega unii de alții.
    const lines = this.transcript
      .map((line) => [line.role === "user" ? "Candidatul" : this.nameOf(line.member_id), String(line.content || "").replace(/\s+/g, " ").trim()])
      .filter(([, text]) => text && !/^mulțumesc\.?$/i.test(text))
      .map(([who, text]) => `${who}: ${text.length > 420 ? `${text.slice(0, 420)}…` : text}`);
    // Înainte de intrarea în sală, fișa și analiza scrisă NU sunt la comisie.
    const sheet = this.enteredRoom ? this.sheetContext : "";
    const extra = this.enteredRoom ? this.extraContext : "";
    const material = this.stage === "etica" ? [this.ethicsContext, sheet]
      : this.stage === "text" ? [extra, sheet] : [sheet, extra];
    const head = material.filter(Boolean).join("\n").slice(0, full && this.stage === "text" ? 11000 : 2200);
    if (!lines.length) return head;
    const title = "Discuția de până acum, în ordine (nu repeta întrebările deja puse, nici reformulate):";
    let room = Math.max(4000, head.length + 1800) - head.length - title.length - 2;
    const recent = [];
    for (const line of lines.reverse()) { // cele mai noi replici au prioritate
      if (line.length + 1 > room) break;
      recent.unshift(line);
      room -= line.length + 1;
    }
    return [head, title, ...recent].filter(Boolean).join("\n");
  }

  // Un fragment de mesaj (stream Anam) sau un mesaj complet (Simli, mock):
  // se adaugă la transcript, lipit de mesajul cu același id.
  receive(evt, memberId = this.currentMember) {
    if (!this.hearsCandidate) { this.onTranscript(evt, memberId); return; } // stenograma o ține aplicația
    // Închiderea unei replici întrerupte vine după vorbele candidatului.
    const line = this.transcript.findLast((l) => l.id === evt.id);
    if (line) line.content += evt.content;
    else this.transcript.push({ id: evt.id, role: evt.role, content: evt.content, member_id: evt.role === "user" ? "" : (memberId || ""), stage: this.stage || "" });
    this.onTranscript(evt, memberId);
  }

  setMicMuted(muted) {
    const client = this.client;
    if (!client) return;
    try {
      if (muted) client.muteInputAudio?.();
      else client.unmuteInputAudio?.();
    } catch { /* clientul nu suportă */ }
  }

  async stop() {
    this.attempt += 1;
    await this.#stopStream();
  }

  async #stopStream() {
    const client = this.client;
    const member = this.currentMember;
    this.client = null;
    this.currentMember = null;
    if (client) {
      // ultimul cadru rămâne pe scaun cât se stinge avatarul (vezi app.js)
      if (member) this.getSeat(member)?.freeze?.();
      // Clientul real nu anunță închiderea cerută de noi: stingem scaunul aici.
      if (member) this.getSeat(member)?.hide(true);
      this.streamWork = Promise.resolve().then(() => client.stopStreaming()).catch(() => {});
    } else if (member) {
      this.getSeat(member)?.hide(true);
    }
    await this.streamWork;
  }

  // force: sesiune nouă și pentru același membru (o întrebare nouă de la
  // director nu poate fi injectată într-o conversație ElevenLabs deja pornită).
  async switchTo(memberId, { ticketId = null, firstLine = "", instruction = "", force = false, finishSpeaking = null } = {}) {
    if (memberId === this.currentMember && this.client && !force) return { ok: true, same: true };
    // O oprire cerută cât așteptăm anulează și această pornire.
    const attempt = ++this.attempt;
    // Let the outgoing audio finish while the server authorizes the incoming face.
    // An intervening stop/switch owns the seat and cancels this handoff.
    const stopping = (async () => {
      if (finishSpeaking) await finishSpeaking;
      if (attempt === this.attempt) await this.#stopStream();
    })();
    let response;
    try {
      [response] = await Promise.all([this.fetchFn(FACE_SESSION_URL, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        signal: AbortSignal.timeout(20000),
        body: JSON.stringify({
          member_id: memberId,
          ticket_id: ticketId,
          interview_id: this.interviewId || "",
          context_summary: this.contextSummary(),
          first_line: firstLine,
          director_instruction: instruction,
        }),
      }), stopping]);
    } catch (error) {
      if (attempt !== this.attempt) return { ok: false, superseded: true };
      this.onError(error);
      return { ok: false, error };
    }
    const data = await response.json().catch(() => ({}));
    if (attempt !== this.attempt) return { ok: false, superseded: true };
    if (!response.ok) {
      const error = new Error(data.error || `Față live: HTTP ${response.status}`);
      this.onError(error);
      return { ok: false, error };
    }
    if (data.fallback) {
      // Fără față încă: membrul rămâne pe loopul de reacție.
      this.onFallback(memberId, data.reason);
      return { ok: true, fallback: true };
    }

    const seat = this.getSeat(memberId);
    if (!seat) return { ok: false, error: new Error(`fără scaun pentru ${memberId}`) };
    const connect = async () => {
      if (attempt !== this.attempt) return { ok: false, superseded: true };
      try {
        const client = this.clientFactory
          ? await this.clientFactory(data, memberId, seat)
          : await this.#liveClient(data, memberId, seat, attempt);
        if (attempt !== this.attempt) {
          seat.hide(true);
          try { await client.stopStreaming(); } catch { /* ignorăm */ }
          return { ok: false, superseded: true };
        }
        this.client = client;
        this.currentMember = memberId;
        return { ok: true, mock: Boolean(data.mock) };
      } catch (error) {
        if (attempt !== this.attempt) return { ok: false, superseded: true };
        seat.hide(true);
        this.onError(error);
        return { ok: false, error };
      }
    };
    const connected = this.streamWork.then(connect);
    this.streamWork = connected.then(() => {});
    return connected;
  }

  async #liveClient(data, memberId, seat, attempt) {
    const receive = (evt) => { if (attempt === this.attempt) this.receive(evt, memberId); };
    if (data.mock) {
      const fake = new FakeAnamClient(memberId, seat, data.provider || "anam", {
        firstLine: data.first_line || "",
        onMessage: receive,
      });
      await fake.streamToVideoElement();
      return fake;
    }
    if (data.provider === "simli") return this.#simliClient(data, memberId, seat, receive, attempt);
    const { createClient, AnamEvent } = await import(SDK_URL);
    const video = document.createElement("video");
    video.id = `anam-video-${memberId}`;
    video.className = "avatar-live";
    video.autoplay = true;
    video.playsInline = true;
    seat.slot.replaceChildren(video);
    const client = createClient(data.sessionToken);
    client.addListener(AnamEvent.MESSAGE_STREAM_EVENT_RECEIVED, receive);
    client.addListener(AnamEvent.CONNECTION_CLOSED, (reason, details) => {
      if (attempt !== this.attempt) return;
      if (this.client === client) {
        this.client = null;
        this.currentMember = null;
        seat.hide(true);
      }
      this.onClosed(reason, details);
    });
    // Dacă agenții ElevenLabs primesc client tool-ul switch_face în dashboard,
    // transferul de voce poate cere și schimbarea feței. Fără tool, frontendul
    // trebuie să ceară switchTo() din evenimentul director.
    if (typeof client.registerToolCallHandler === "function") {
      client.registerToolCallHandler("switch_face", {
        onStart: async ({ arguments: args }) => {
          const next = args?.member_id;
          if (next) this.onToolSwitch(next);
          return "ok";
        },
        onFail: async () => {},
      });
    }
    if (this.hearsCandidate) await client.streamToVideoElement(video.id);
    else await client.streamToVideoElement(video.id, quietInput());
    // Crossfade doar după primul cadru real: altfel scaunul rămâne gol.
    let shown = false;
    const reveal = () => {
      if (shown || !video.isConnected || !video.videoWidth) return;
      shown = true;
      seat.show();
    };
    video.requestVideoFrameCallback?.(reveal);
    video.addEventListener("loadeddata", reveal);
    reveal();
    return client;
  }

  async #simliClient(data, memberId, seat, receive, attempt) {
    let client = null;
    client = await startSimliSeat({
      data,
      memberId,
      seat,
      microphone: this.hearsCandidate,
      onMessage: receive,
      onToolSwitch: (next) => this.onToolSwitch(next),
      onClosed: (reason) => {
        if (attempt !== this.attempt) return;
        if (client && this.client === client) {
          this.client = null;
          this.currentMember = null;
        }
        this.onClosed(reason);
      },
      onError: (error) => this.onError(error),
    });
    return client;
  }
}
