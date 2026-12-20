// Mișcarea de ascultare a membrilor: aproape nemișcat, dă din cap, notează, se
// gândește. Ideea rotației ponderate vine din varianta inițială (Muse); clipurile
// sunt reașezate exact peste fotografie cu tools/fit_loops.py.
//
// Toate clipurile pleacă din poza din fotografie și se întorc la ea, deci orice
// schimbare se face la capăt de clip, când pozele coincid.

const VARIANTS = [["idle", 55], ["nod", 15], ["notes", 15], ["thinking", 15]];
const ASSET = { profesor: "membru-tacut" };
// Porțiunea din fotografie (lată de 2048) pe care o acoperă fiecare: golurile dintre
// oameni, nu cinci coloane egale. Aceleași cifre ca în tools/fit_loops.py.
const ZONES = { psiholog: [0, 412], "judecator-civil": [412, 794], presedinte: [794, 1184], procuror: [1184, 1596], profesor: [1596, 2048] };
const CLIPS = "2"; // crește la fiecare set nou: clipurile stau o oră în cache
const SPEED = .85; // puțin mai lent decât au fost filmate: oameni care ascultă, nu se grăbesc
const FADE_MS = 500; // la fel ca .idle video din CSS

export function pickVariant(previous, busy = new Set(), random = Math.random) {
  // Un gest nu se repetă imediat și nu îl fac doi membri deodată.
  const options = VARIANTS.filter(([name]) => name === "idle" || (name !== previous && !busy.has(name)));
  let roll = random() * options.reduce((sum, [, weight]) => sum + weight, 0);
  for (const [name, weight] of options) {
    roll -= weight;
    if (roll < 0) return name;
  }
  return "idle";
}

export class IdleLoops {
  constructor() {
    this.seats = new Map();
    this.running = false;
    this.quiet = false;
  }

  // Urmează o schimbare de vorbitor: cine e în mijlocul unui gest îl termină,
  // dar nimeni nu mai începe altul.
  hush(quiet = true) { this.quiet = quiet; }

  add(memberId, element) {
    const videos = [...element.querySelectorAll(".idle video")];
    const seat = { id: memberId, element, videos, front: null, variant: "idle", failed: new Set(), calm: false, covered: false, run: 0 };
    this.seats.set(memberId, seat);
    const [left, right] = ZONES[memberId];
    const column = 2048 / 5;
    const idle = element.querySelector(".idle");
    idle.style.left = `${(left / column - Object.keys(ZONES).indexOf(memberId)) * 100}%`;
    idle.style.width = `${(right - left) / column * 100}%`;
  }

  start() {
    if (this.running || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    this.running = true;
    for (const seat of this.seats.values()) if (!seat.covered) this.#play(seat, "idle", { desync: true });
  }

  stop() {
    this.running = false;
    for (const seat of this.seats.values()) this.#halt(seat);
  }

  // Membrul are cuvântul: rămâne liniștit, ca fața live să intre peste poza
  // neutră. Un gest în curs se încheie în ritmul lui: topit în altă poziție,
  // s-ar vedea două capete.
  setSpeaker(memberId) {
    this.quiet = false;
    for (const seat of this.seats.values()) {
      const speaks = seat.id === memberId;
      if (speaks === seat.calm) continue;
      seat.calm = speaks;
      if (speaks && this.running && !seat.covered && seat.variant !== "idle") this.#calmDown(seat);
    }
  }

  #calmDown(seat) {
    if (!seat.front || seat.front.paused) this.#play(seat, "idle");
  }

  // Gata când gestul în curs s-a încheiat, dar nu mai târziu de maxMs.
  async settled(memberId, maxMs = 2500) {
    const seat = this.seats.get(memberId);
    const until = performance.now() + maxMs;
    while (seat && seat.variant !== "idle" && performance.now() < until) await new Promise((r) => setTimeout(r, 50));
  }

  // Fața live acoperă scaunul: bucla de dedesubt nu mai consumă resurse.
  cover(memberId, delay = 0) {
    const seat = this.seats.get(memberId);
    if (!seat) return;
    seat.covered = true;
    window.setTimeout(() => {
      if (!seat.covered) return;
      const rest = () => { if (seat.covered) this.#halt(seat, { keepFrame: true }); };
      // Un gest se duce până la capăt: altfel mâinile ar îngheța în aer.
      const clip = seat.front;
      if (seat.variant !== "idle" && clip && !clip.paused && !clip.ended) clip.onended = rest;
      else rest();
    }, delay);
  }

  // Fața live urmează să se stingă: dedesubt pornește întâi „idle”.
  uncover(memberId) {
    const seat = this.seats.get(memberId);
    if (!seat || !seat.covered) return;
    seat.covered = false;
    if (this.running) this.#play(seat, "idle");
  }

  #halt(seat, { keepFrame = false } = {}) {
    seat.run += 1;
    seat.variant = "idle";
    for (const video of seat.videos) {
      video.pause();
      video.onended = null;
      if (!keepFrame) video.classList.remove("on", "top");
    }
    if (!keepFrame) {
      seat.front = null;
      seat.element.classList.remove("looping");
    }
  }

  // Pentru pagina animatii.html: un gest anume, acum; `repeat` îl reia până la altul.
  show(memberId, variant, repeat = false) {
    const seat = this.seats.get(memberId);
    seat.repeat = repeat ? variant : null;
    this.#play(seat, variant);
  }

  #next(seat) {
    if (seat.repeat) return seat.repeat;
    if (seat.calm || this.quiet) return "idle";
    const busy = new Set([...this.seats.values()].filter((s) => s !== seat && !s.covered).map((s) => s.variant));
    const name = pickVariant(seat.variant, busy);
    return seat.failed.has(name) ? "idle" : name;
  }

  #play(seat, variant, { desync = false } = {}) {
    const run = ++seat.run;
    const back = seat.videos.find((v) => v !== seat.front) || seat.videos[0];
    const front = seat.front;
    if (front) front.onended = null;
    seat.variant = variant; // rezervă gestul din momentul alegerii
    const src = `assets/loops/seat/${ASSET[seat.id] || seat.id}-${variant}.mp4?v=${CLIPS}`;
    back.classList.remove("on", "top");
    back.onended = null;
    back.onerror = () => {
      if (run !== seat.run) return;
      seat.failed.add(variant);
      if (variant !== "idle") this.#play(seat, "idle"); // altfel rămâne fotografia
    };
    const begin = () => {
      back.oncanplay = null;
      if (run !== seat.run) return;
      if (seat.calm && variant !== "idle") { this.#play(seat, "idle"); return; } // a primit cuvântul între timp
      back.playbackRate = SPEED;
      if (desync && back.duration) back.currentTime = Math.random() * back.duration * .7;
      back.play().then(() => {
        if (run !== seat.run) return;
        // Clipul nou apare deasupra celui vechi, care rămâne opac dedesubt.
        front?.classList.remove("top");
        back.classList.add("on", "top");
        seat.front = back;
        seat.element.classList.add("looping");
        window.setTimeout(() => {
          if (run !== seat.run || seat.front !== back) return;
          if (front) { front.classList.remove("on"); front.pause(); }
        }, FADE_MS + 50);
      }).catch(() => {});
      back.onended = () => { if (run === seat.run) this.#play(seat, this.#next(seat)); };
    };
    if (back.getAttribute("src") !== src) {
      back.oncanplay = begin;
      back.src = src;
      back.load();
    } else {
      back.currentTime = 0;
      begin();
    }
  }
}
