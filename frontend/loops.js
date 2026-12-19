// Mișcarea de ascultare a membrilor: aproape nemișcat, dă din cap, notează, se
// gândește. Ideea rotației ponderate vine din varianta inițială (Muse); clipurile
// sunt reașezate exact peste fotografie cu tools/fit_loops.py.
//
// Toate clipurile pleacă din poza din fotografie și se întorc la ea, deci orice
// schimbare se face la capăt de clip, când pozele coincid.

const VARIANTS = [["idle", 55], ["nod", 15], ["notes", 15], ["thinking", 15]];
const ASSET = { profesor: "membru-tacut" };
// Clipul lui de aprobare are fundalul la altă scară; până la unul nou, lipsește.
const UNAVAILABLE = { procuror: ["nod"] };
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
  }

  add(memberId, element) {
    const videos = [...element.querySelectorAll(".idle video")];
    const seat = { id: memberId, element, videos, front: null, variant: "idle", failed: new Set(UNAVAILABLE[memberId]), calm: false, covered: false, run: 0 };
    this.seats.set(memberId, seat);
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
  // neutră. Un gest în curs își încetinește ieșirea direct în „idle”.
  setSpeaker(memberId) {
    for (const seat of this.seats.values()) {
      const speaks = seat.id === memberId;
      if (speaks === seat.calm) continue;
      seat.calm = speaks;
      if (speaks && this.running && !seat.covered && seat.variant !== "idle") this.#play(seat, "idle");
    }
  }

  // Fața live acoperă scaunul: bucla de dedesubt nu mai consumă resurse.
  cover(memberId, delay = 0) {
    const seat = this.seats.get(memberId);
    if (!seat) return;
    seat.covered = true;
    window.setTimeout(() => { if (seat.covered) this.#halt(seat, { keepFrame: true }); }, delay);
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

  #next(seat) {
    if (seat.calm) return "idle";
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
    const src = `assets/loops/seat/${ASSET[seat.id] || seat.id}-${variant}.mp4`;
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
