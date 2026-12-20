// Răspunsul candidatului: microfon -> serviciu de transcriere, direct din browser.
// Fața membrului e deja închisă; aici se strânge doar textul.
import { bytesToBase64 } from "./simli.js";
import { RATE } from "./mic.js";

const SERVICES = {
  elevenlabs: {
    open: ({ token, language }, Socket) => new Socket(`wss://api.elevenlabs.io/v1/speech-to-text/realtime?${new URLSearchParams({
      model_id: "scribe_v3_live", token, audio_format: `pcm_${RATE}`, language_code: language, commit_strategy: "vad",
    })}`),
    frame: (bytes) => JSON.stringify({ message_type: "input_audio_chunk", audio_base_64: bytesToBase64(bytes), sample_rate: RATE }),
    read: (m) => m.message_type === "partial_transcript" ? { text: m.text }
      : m.message_type === "committed_transcript" ? { text: m.text, final: true } : null,
  },
  deepgram: {
    // fără smart_format: ar scrie „mi-a” ca „1000”
    open: ({ token, model, language }, Socket) => new Socket(`wss://api.deepgram.com/v1/listen?${new URLSearchParams({
      model, language, encoding: "linear16", sample_rate: RATE, interim_results: "true", punctuate: "true", endpointing: "400",
    })}`, ["bearer", token]),
    frame: (bytes) => bytes,
    read: (m) => m.type === "Results" ? { text: m.channel?.alternatives?.[0]?.transcript, final: m.is_final } : null,
  },
};

export class AnswerListener {
  constructor({ mic, getAccess, onLost = () => {}, SocketClass = globalThis.WebSocket }) {
    Object.assign(this, { mic, getAccess, onLost, SocketClass });
    this.done = [];       // fragmente încheiate
    this.partial = "";
    this.waiting = [];    // sunet strâns cât se face legătura
    this.changedAt = 0;
  }

  get text() { return [...this.done, this.partial].join(" ").replace(/\s+/g, " ").trim(); }

  // from: de când contează sunetul (sfârșitul replicii membrului)
  async start(from) {
    this.waiting = this.mic.since(from);
    this.mic.onAudio = (bytes) => this.#send(bytes);
    for (let attempt = 0; attempt < 3 && !this.stopped; attempt += 1) {
      const began = performance.now();
      try {
        await this.#connect(await this.getAccess());
        return; // oprit de noi
      } catch (error) {
        console.warn("Transcrierea:", error.message);
        if (this.partial) { this.done.push(this.partial); this.partial = ""; }
        if (performance.now() - began > 20000) attempt = -1; // a mers o vreme: nu e o defecțiune
        else await new Promise((r) => setTimeout(r, 400));
      }
    }
    if (!this.stopped) { this.stop(); this.onLost(); }
  }

  #connect(access) {
    if (this.stopped) return Promise.resolve();
    const service = SERVICES[access.provider];
    if (!service) return Promise.reject(new Error("serviciu necunoscut"));
    return new Promise((resolve, reject) => {
      const socket = this.socket = service.open(access, this.SocketClass);
      this.service = service;
      const timer = setTimeout(() => { try { socket.close(); } catch { /* închis */ } reject(new Error("fără răspuns")); }, 8000);
      socket.onopen = () => {
        clearTimeout(timer);
        this.waiting.splice(0).forEach((bytes) => socket.send(service.frame(bytes)));
      };
      socket.onmessage = ({ data }) => {
        let part = null;
        try { part = service.read(JSON.parse(data)); } catch { /* nu e text */ }
        if (!part || typeof part.text !== "string" || this.stopped) return;
        const before = this.text;
        if (part.final) { if (part.text.trim()) this.done.push(part.text.trim()); this.partial = ""; } else this.partial = part.text;
        if (this.text !== before) this.changedAt = performance.now();
      };
      socket.onclose = ({ code }) => { clearTimeout(timer); if (this.stopped) resolve(); else reject(new Error(`legătura s-a închis (${code})`)); };
    });
  }

  #send(bytes) {
    if (this.socket?.readyState === 1) this.socket.send(this.service.frame(bytes));
    else { this.waiting.push(bytes); if (this.waiting.length > 400) this.waiting.shift(); }
  }

  stop() {
    this.stopped = true;
    this.mic.onAudio = null;
    try { this.socket?.close(); } catch { /* deja închis */ }
  }
}

const words = (text) => text.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();
export const sameWords = (a, b) => words(a) === words(b);

// Cât trebuie să tacă candidatul ca rândul să treacă mai departe.
//   reply: undefined = încă se formulează, null = nu a reușit
export function patience(text, reply) {
  const count = words(text).split(" ").length;
  if (count < 4) return 14000;              // „Bună ziua.”, „Da.”: îl așteptăm
  if (reply === undefined) return 9000;
  if (reply === null) return count < 12 ? 7000 : 4500;
  return reply.finished ? 1700 : 8000;      // frază oprită la mijloc: se gândește
}
