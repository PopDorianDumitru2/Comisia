// Microfonul candidatului: nivelul (vorbește sau tace?) și sunetul, dat mai departe
// la transcriere (listen.js) numai cât e rândul lui. Nimic nu se păstrează.
import { floatToPcm16, resamplePcm16 } from "./simli.js";

export const RATE = 16000;
const KEEP_MS = 4000; // ultimele secunde: cine răspunde imediat nu pierde primul cuvânt

// Pragul urmează zgomotul camerei: coboară repede, urcă încet.
export class SpeechLevel {
  constructor() { this.floor = .004; this.lastVoice = -Infinity; this.streak = 0; }
  push(rms, now) {
    this.floor = rms < this.floor ? this.floor * .8 + rms * .2 : Math.min(.03, this.floor * 1.002 + 1e-6);
    this.streak = rms > Math.max(.008, this.floor * 3.5) ? this.streak + 1 : 0;
    if (this.streak >= 3) this.lastVoice = now; // un pocnet scurt nu e vorbire
  }
  silentFor(now) { return now - this.lastVoice; }
}

export class MicListener {
  constructor() { this.level = new SpeechLevel(); this.recent = []; this.onAudio = null; this.ready = Promise.resolve(false); }
  start() {
    if (!this.stream) this.ready = this.#open();
    return this.ready;
  }
  async #open() {
    const run = this.run = (this.run || 0) + 1;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
      if (run !== this.run) { stream.getTracks().forEach((t) => t.stop()); return false; } // oprit cât se cerea accesul
      this.stream = stream;
      this.setMuted(this.muted);
      let source;
      try { // browserul reeșantionează curat la 16 kHz
        this.ctx = new AudioContext({ sampleRate: RATE });
        source = this.ctx.createMediaStreamSource(stream);
      } catch { // Firefox: rata microfonului, convertită aici
        this.ctx?.close().catch(() => {});
        this.ctx = new AudioContext();
        source = this.ctx.createMediaStreamSource(stream);
      }
      this.processor = this.ctx.createScriptProcessor(this.ctx.sampleRate > 30000 ? 2048 : 1024, 1, 1);
      this.processor.onaudioprocess = ({ inputBuffer }) => {
        const samples = inputBuffer.getChannelData(0);
        const now = performance.now();
        this.level.push(Math.sqrt(samples.reduce((sum, v) => sum + v * v, 0) / samples.length), now);
        const bytes = resamplePcm16(floatToPcm16(samples), this.ctx.sampleRate, RATE);
        this.recent.push({ bytes, at: now });
        while (now - this.recent[0].at > KEEP_MS) this.recent.shift();
        this.onAudio?.(bytes);
      };
      source.connect(this.processor);
      this.processor.connect(this.ctx.destination); // altfel nu rulează; ieșirea e tăcere
      return true;
    } catch {
      if (run === this.run) this.stop();
      return false;
    }
  }
  since(time) { return this.recent.filter((c) => c.at > time).map((c) => c.bytes); }
  setMuted(muted) {
    this.muted = Boolean(muted);
    this.stream?.getAudioTracks().forEach((t) => { t.enabled = !this.muted; });
  }
  get lastVoice() { return this.level.lastVoice; }
  stop() {
    this.run = (this.run || 0) + 1;
    this.onAudio = null;
    this.recent = [];
    if (this.processor) this.processor.onaudioprocess = null;
    this.stream?.getTracks().forEach((t) => t.stop());
    this.ctx?.close().catch(() => {});
    this.stream = this.ctx = this.processor = null;
    this.level = new SpeechLevel();
  }
}

// A terminat membrul de rostit replica? Pauzele dintre propoziții nu sunt sfârșitul.
export function lineSpoken({ length, spokenMs, quietMs }) {
  const expected = (length / 15) * 1000; // cam 15 litere pe secundă
  return (quietMs > 900 && spokenMs > expected * .7) || quietMs > 3500 || spokenMs > expected * 2.5 + 8000;
}

// Așteaptă până se aude toată replica din elementul dat. "spoken" | "silent" | "stopped"
export function waitForLine(element, length, { stopped, onStart = () => {}, startMs = 12000 }) {
  return new Promise((resolve) => {
    const ctx = new AudioContext();
    const data = new Float32Array(1024);
    const opened = performance.now();
    let analyser = null;
    let source = null;
    let first = 0;
    let last = 0;
    const timer = setInterval(() => {
      const now = performance.now();
      const finish = (result) => { clearInterval(timer); ctx.close().catch(() => {}); resolve({ result, last }); };
      if (stopped()) { finish("stopped"); return; }
      const stream = element()?.srcObject;
      if (stream?.getAudioTracks?.().length && source !== stream) {
        source = stream;
        analyser = ctx.createAnalyser();
        analyser.fftSize = 1024;
        ctx.createMediaStreamSource(new MediaStream(stream.getAudioTracks())).connect(analyser);
      }
      if (analyser) {
        analyser.getFloatTimeDomainData(data);
        if (Math.sqrt(data.reduce((sum, v) => sum + v * v, 0) / data.length) > .004) {
          if (!first) { first = now; onStart(); }
          last = now;
        }
      }
      if (!first) { if (now - opened > startMs) finish("silent"); return; }
      if (lineSpoken({ length, spokenMs: last - first, quietMs: now - last })) finish("spoken");
    }, 50);
  });
}
