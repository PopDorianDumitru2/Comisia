import { currentEntry, markPanel, closePanels, backPanel } from "./navigation.js";

// Ghidul, comisia și etapele folosesc același dialog.
const guide = document.querySelector("#guide");
const hall = document.querySelector("#waitingHall");
const menu = hall.querySelector(".menu");
const navigation = hall.querySelector("nav");
const sound = document.querySelector("#ambience");
let panelOpener;

function setMenu(open) {
  menu.setAttribute("aria-expanded", String(open));
  if (open) navigation.querySelector("button").focus();
}

menu.addEventListener("click", () => setMenu(menu.getAttribute("aria-expanded") !== "true"));
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && menu.getAttribute("aria-expanded") === "true") {
    setMenu(false);
    menu.focus();
  }
});
hall.addEventListener("click", (event) => {
  if (event.target.closest(".menu")) return;
  const trigger = event.target.closest("[data-panel]");
  if (menu.getAttribute("aria-expanded") === "true") {
    setMenu(false);
    if (trigger) menu.focus();
  }
  if (!trigger) return;
  if (!guide.open) panelOpener = trigger;
  markPanel(trigger.dataset.panel);
  renderPanel(trigger.dataset.panel);
});

export function renderPanel(id) {
  const panel = id && document.getElementById(id);
  if (!panel) {
    if (guide.open) { guide.close(); panelOpener?.focus(); }
    return;
  }
  for (const section of guide.querySelectorAll("section")) section.hidden = section !== panel;
  const heading = panel.querySelector("h2");
  heading.id = panel.id + "-title";
  heading.tabIndex = -1;
  guide.setAttribute("aria-labelledby", heading.id);
  if (!guide.open) guide.showModal();
  document.querySelector("#guideBack").hidden = !currentEntry().panelDepth || currentEntry().panelDepth < 2;
  heading.focus({ preventScroll: true });
  guide.scrollTop = 0;
}

function closeGuide() {
  closePanels();
  // Legăturile directe nu au intrarea pentru dialog în istoric.
  if (!currentEntry().panel) renderPanel(null);
}

document.querySelector("#guideClose").addEventListener("click", closeGuide);
document.querySelector("#guideBack").addEventListener("click", backPanel);
guide.addEventListener("cancel", (event) => { event.preventDefault(); closeGuide(); });
guide.addEventListener("click", (event) => {
  if (event.target !== guide) return;
  const rect = guide.getBoundingClientRect();
  if (event.clientX < rect.left || event.clientX > rect.right ||
      event.clientY < rect.top || event.clientY > rect.bottom) closeGuide();
});

// Două bătăi discrete, ușor diferite, ale unui ceas de perete.
// Sunetul este sintetizat local și nu pornește decât la cerere.
let clockAudio;
function setSound(enabled) {
  sound.setAttribute("aria-pressed", String(enabled));
  if (!enabled) {
    clockAudio?.close();
    clockAudio = null;
    return;
  }
  const ctx = new AudioContext();
  clockAudio = ctx;
  const rate = ctx.sampleRate;
  const buffer = ctx.createBuffer(1, 2 * rate, rate);
  const samples = buffer.getChannelData(0);
  for (let i = 0; i < samples.length; i++) {
    const t = (i % rate) / rate;
    const pitch = i < rate ? 740 : 590;
    const impact = Math.sin(t * pitch * 2 * Math.PI) + .55 * (Math.random() - .5);
    samples[i] = .11 * impact * Math.exp(-100 * t) + .018 * Math.sin(t * pitch * Math.PI) * Math.exp(-19 * t);
  }
  const source = ctx.createBufferSource();
  source.buffer = buffer;
  source.loop = true;
  source.connect(ctx.destination);
  source.start();
}
if (!window.AudioContext) sound.hidden = true;
sound.addEventListener("click", () => setSound(!clockAudio));
window.addEventListener("pagehide", () => setSound(false));

export function leaveLanding() {
  renderPanel(null);
  setMenu(false);
  setSound(false);
  window.scrollTo(0, 0);
}

// Exemplele se pot citi înainte de a începe proba. Alegerea unui exemplu
// nu modifică ordinea întrebărilor din interviu.
export function setupExamples(examiners) {
  const buttons = hall.querySelectorAll("[data-example]");
  function select(button) {
    const stage = button.dataset.example;
    const examiner = examiners[stage];
    for (const option of buttons) option.setAttribute("aria-pressed", String(option === button));
    document.querySelector("#waitingTitle").textContent =
      document.getElementById(stage).querySelector("blockquote").textContent;
    document.querySelector("#examiner").textContent = examiner.name;
    document.querySelector("#role").textContent =
      examiner.id === "presedinte" ? "Președinta comisiei" : examiner.role;
  }
  for (const button of buttons) button.addEventListener("click", () => select(button));
  select(buttons[0]);
}
