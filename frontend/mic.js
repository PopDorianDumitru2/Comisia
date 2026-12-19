// Ascultă doar nivelul microfonului, ca aplicația să știe dacă încă vorbește
// candidatul: transcrierea vine abia după ce tace. Nimic nu se înregistrează.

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
  constructor() { this.level = new SpeechLevel(); }
  async start() {
    if (this.stream) return;
    const run = this.run = (this.run || 0) + 1;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
      if (run !== this.run) { stream.getTracks().forEach((t) => t.stop()); return; } // oprit cât se cerea accesul
      this.stream = stream;
      this.ctx = new AudioContext();
      const analyser = this.ctx.createAnalyser();
      analyser.fftSize = 1024;
      this.ctx.createMediaStreamSource(this.stream).connect(analyser);
      const data = new Float32Array(analyser.fftSize);
      this.timer = setInterval(() => {
        analyser.getFloatTimeDomainData(data);
        this.level.push(Math.sqrt(data.reduce((sum, v) => sum + v * v, 0) / data.length), performance.now());
      }, 50);
    } catch { if (run === this.run) this.stop(); } // fără acces: rămân doar pauzele fixe
  }
  silentFor() { return this.level.silentFor(performance.now()); }
  stop() {
    this.run = (this.run || 0) + 1;
    clearInterval(this.timer);
    this.stream?.getTracks().forEach((t) => t.stop());
    this.ctx?.close().catch(() => {});
    this.stream = this.ctx = null;
    this.level = new SpeechLevel();
  }
}
