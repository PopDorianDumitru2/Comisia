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

const SDK_URL = "https://cdn.jsdelivr.net/npm/@anam-ai/js-sdk@latest/+esm";

export class FakeAnamClient {
  // Client fals pentru mock: nu atinge rețeaua, doar marchează slotul.
  constructor(memberId, seat) {
    this.memberId = memberId;
    this.seat = seat;
    this.stopped = false;
    this.listeners = new Map();
  }
  addListener(event, fn) { this.listeners.set(event, fn); }
  removeListener(event) { this.listeners.delete(event); }
  registerToolCallHandler() { return () => {}; }
  async streamToVideoElement() {
    const badge = document.createElement("div");
    badge.className = "mock-avatar";
    badge.textContent = `MOCK ANAM · ${this.memberId}`;
    this.seat.slot.replaceChildren(badge);
    this.seat.show();
  }
  async stopStreaming() {
    this.stopped = true;
    this.seat.hide(true);
  }
}

export class AnamSeatManager {
  constructor({
    getSeat,               // (memberId) -> { slot, show(), hide(remove) }
    fetchFn = (...args) => fetch(...args),
    clientFactory = null,  // injectabil pentru teste
    onTranscript = () => {},
    onFallback = () => {},
    onToolSwitch = () => {},
    onClosed = () => {},
    onError = () => {},
  }) {
    this.getSeat = getSeat;
    this.fetchFn = fetchFn;
    this.clientFactory = clientFactory;
    this.onTranscript = onTranscript;
    this.onFallback = onFallback;
    this.onToolSwitch = onToolSwitch;
    this.onClosed = onClosed;
    this.onError = onError;
    this.currentMember = null;
    this.client = null;
    this.attempt = 0;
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
    this.writtenAnalysis = String(writtenAnalysis || "").trim().slice(0, 4000);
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
      ? `ETAPA: speța de etică profesională (i se citește candidatului). Speța: ${caseObj.text} ` +
        "Lasă candidatul să analizeze oral, apoi întreabă despre problemă, persoane afectate, " +
        "valori în conflict, regulă aplicabilă, decizie și măsuri concrete. " +
        "Fără note/feedback în timpul interviului."
      : "";
  }

  contextSummary() {
    const asked = [];
    const claims = [];
    const seen = new Set();
    for (const line of this.transcript) {
      const text = String(line.content || "").trim();
      if (!text) continue;
      const key = text.toLowerCase();
      if (seen.has(key)) continue;
      seen.add(key);
      if (line.role === "user") claims.push(text);
      else asked.push(text);
    }
    // Înainte de intrarea în sală, fișa și analiza scrisă NU sunt la comisie.
    const sheet = this.enteredRoom ? this.sheetContext : "";
    const extra = this.enteredRoom ? this.extraContext : "";
    if (!asked.length && !claims.length && !extra && !sheet && !this.ethicsContext) return "";
    const parts = [];
    if (sheet) parts.push(sheet);
    if (extra) parts.push(extra);
    if (this.ethicsContext) parts.push(this.ethicsContext);
    if (asked.length) {
      parts.push("Întrebări deja puse (NU le repeta, nici reformulate):");
      asked.slice(-15).forEach((q, i) => parts.push(`${i + 1}. ${q}`));
    }
    if (claims.length) {
      parts.push("Afirmații ale candidatului (revino doar pentru contradicții/precizări, citându-l):");
      claims.slice(-10).forEach((c) => parts.push(`- ${c}`));
    }
    return parts.join("\n").slice(0, 4000);
  }

  async stop() {
    this.attempt += 1;
    const client = this.client;
    const member = this.currentMember;
    this.client = null;
    this.currentMember = null;
    if (client) {
      try { await client.stopStreaming(); } catch { /* deja închis */ }
    } else if (member) {
      this.getSeat(member)?.hide(true);
    }
  }

  async switchTo(memberId, { ticketId = null } = {}) {
    if (memberId === this.currentMember && this.client) return { ok: true, same: true };
    await this.stop();
    const attempt = ++this.attempt;
    let response;
    try {
      response = await this.fetchFn("/api/anam/session-token", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          member_id: memberId,
          ticket_id: ticketId,
          context_summary: this.contextSummary(),
        }),
      });
    } catch (error) {
      this.onError(error);
      return { ok: false, error };
    }
    const data = await response.json().catch(() => ({}));
    if (attempt !== this.attempt) return { ok: false, superseded: true };
    if (!response.ok) {
      const error = new Error(data.error || `Anam token HTTP ${response.status}`);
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
    try {
      const client = this.clientFactory
        ? await this.clientFactory(data, memberId, seat)
        : await this.#liveClient(data, memberId, seat);
      if (attempt !== this.attempt) {
        try { await client.stopStreaming(); } catch { /* ignorăm */ }
        return { ok: false, superseded: true };
      }
      this.client = client;
      this.currentMember = memberId;
      return { ok: true, mock: Boolean(data.mock) };
    } catch (error) {
      seat.hide(true);
      this.onError(error);
      return { ok: false, error };
    }
  }

  async #liveClient(data, memberId, seat) {
    if (data.mock) {
      const fake = new FakeAnamClient(memberId, seat);
      await fake.streamToVideoElement();
      return fake;
    }
    const { createClient, AnamEvent } = await import(SDK_URL);
    const video = document.createElement("video");
    video.id = `anam-video-${memberId}`;
    video.className = "avatar-live";
    video.autoplay = true;
    video.playsInline = true;
    seat.slot.replaceChildren(video);
    const client = createClient(data.sessionToken);
    client.addListener(AnamEvent.MESSAGE_STREAM_EVENT_RECEIVED, (evt) => {
      const last = this.transcript[this.transcript.length - 1];
      if (last && last.id === evt.id) last.content += evt.content;
      else this.transcript.push({ id: evt.id, role: evt.role, content: evt.content, member_id: evt.role === "user" ? "" : (this.currentMember || "") });
      this.onTranscript(evt);
    });
    client.addListener(AnamEvent.CONNECTION_CLOSED, (reason, details) => {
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
    await client.streamToVideoElement(video.id);
    // Crossfade doar după primul frame real, cu plasă de siguranță.
    let shown = false;
    const reveal = () => { if (!shown) { shown = true; seat.show(); } };
    if (typeof video.requestVideoFrameCallback === "function") video.requestVideoFrameCallback(reveal);
    else video.addEventListener("loadeddata", reveal, { once: true });
    window.setTimeout(reveal, 800);
    return client;
  }
}
