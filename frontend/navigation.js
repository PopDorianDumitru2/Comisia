const PANEL_HASH = {
  motivation: "etape", reading: "etape-2", ethics: "etape-3", panel: "comisia",
  criteria: "evaluare", candidateGuide: "ghid", pricing: "preturi", account: "cont",
};
const VIEW_HASH = { home: "", sheet: "fisa", prep: "pregatire", queue: "asteptare", room: "sala", report: "raport" };

const panelAt = () => Object.keys(PANEL_HASH).find((panel) => `#${PANEL_HASH[panel]}` === location.hash) || null;
const urlFor = ({ view, panel }) => `${location.pathname}${location.search}${panel ? `#${PANEL_HASH[panel]}` : VIEW_HASH[view] ? `#${VIEW_HASH[view]}` : ""}`;

let entry;
let restoring = false;

export const currentEntry = () => entry;

export function initNavigation(hasReport, onNavigate) {
  entry = { comisia: true, index: 0, view: location.hash === "#raport" && hasReport ? "report" : "home", panel: panelAt(), panelDepth: 0 };
  history.replaceState(entry, "", urlFor(entry));
  window.addEventListener("popstate", async (event) => {
    const target = event.state?.comisia ? event.state : { comisia: true, index: 0, view: "home", panel: panelAt(), panelDepth: 0 };
    const previous = entry;
    if (restoring) { restoring = false; entry = target; return; }
    // Legăturile către stenogramă și alte ancore native rămân în pagina curentă.
    if (!event.state?.comisia && location.hash.startsWith("#transcript-")) return;
    entry = target;
    const accepted = await onNavigate(target, previous);
    if (!accepted) {
      entry = previous;
      const delta = previous.index - target.index;
      if (delta) { restoring = true; history.go(delta); }
      else history.replaceState(previous, "", urlFor(previous));
    }
  });
  return entry;
}

export function markView(view, { replace = false } = {}) {
  if (entry.view === view && !entry.panel) return;
  entry = { comisia: true, index: entry.index + (replace ? 0 : 1), view, backView: replace ? entry.backView : entry.view, panel: null, panelDepth: 0 };
  history[replace ? "replaceState" : "pushState"](entry, "", urlFor(entry));
}

export function markPanel(panel) {
  if (entry.panel === panel) return;
  entry = { comisia: true, index: entry.index + 1, view: "home", panel, panelDepth: entry.panelDepth + 1 };
  history.pushState(entry, "", urlFor(entry));
}

export function closePanels() {
  if (entry.panelDepth > 0) history.go(-entry.panelDepth);
  else markView("home", { replace: true });
}

export function backPanel() {
  if (entry.panelDepth > 1) history.back();
  else closePanels();
}

export function goHome() {
  if (entry.index > 0) history.go(-entry.index);
  else markView("home", { replace: true });
}
