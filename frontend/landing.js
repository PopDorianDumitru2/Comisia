import { currentEntry, markPanel, closePanels, backPanel } from "./navigation.js";

// Etapele, comisia, ghidul și prețurile sunt secțiuni ale primei pagini;
// dialogul rămâne doar pentru cont.
const guide = document.querySelector("#guide");
const hall = document.querySelector("#waitingHall");
const menu = hall.querySelector(".menu");
const navigation = hall.querySelector("nav");
// Legăturile directe (/#preturi) se citesc înainte ca istoricul să rescrie adresa.
const initialSection = location.hash.slice(1);
let panelOpener;

function setMenu(open) {
  menu.setAttribute("aria-expanded", String(open));
  if (open) navigation.querySelector("a, button").focus();
}

menu.addEventListener("click", () => setMenu(menu.getAttribute("aria-expanded") !== "true"));
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && menu.getAttribute("aria-expanded") === "true") {
    setMenu(false);
    menu.focus();
  }
});

export function showSection(id) {
  const section = document.getElementById(id);
  if (!section || section.hidden) return;
  if (guide.open) {
    guide.close();
    closePanels();
  }
  setMenu(false);
  const smooth = !matchMedia("(prefers-reduced-motion: reduce)").matches;
  section.scrollIntoView({ behavior: smooth ? "smooth" : "auto", block: "start" });
  const heading = section.querySelector("h2");
  heading.tabIndex = -1;
  heading.focus({ preventScroll: true });
}

document.addEventListener("click", (event) => {
  const link = event.target.closest("[data-section]");
  if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button !== 0) return;
  event.preventDefault();
  showSection(link.dataset.section);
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
  if (!panel || !guide.contains(panel)) {
    if (guide.open) { guide.close(); panelOpener?.focus({ preventScroll: true }); }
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

export function leaveLanding() {
  renderPanel(null);
  setMenu(false);
  window.scrollTo(0, 0);
}

// După ce pagina și prețurile s-au încărcat, o legătură directă duce la secțiunea ei.
export function openInitialSection() {
  if (initialSection && document.getElementById(initialSection)?.closest("#home")) {
    requestAnimationFrame(() => showSection(initialSection));
  }
}
