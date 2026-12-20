// Fișa de evaluare post-interviu (după deliberare): nota, notele membrilor,
// criteriile 20/40/40 cu citate, stenograma. Arată ca un document, nu ca un
// tablou de bord. Folosit de sala principală (app.js) și de pagina de test Anam.
export function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;").replaceAll("'", "&#39;");
}

// Notele românești se scriu cu virgulă; valoarea de mașină rămâne în <data>.
function grade(value) {
  const n = Number(value);
  if (!Number.isFinite(n)) return "—";
  return `<data value="${n.toFixed(2)}">${n.toFixed(2).replace(".", ",")}</data>`;
}

function bar(score, max) {
  const pct = max ? Math.max(0, Math.min(100, (score / max) * 100)) : 0;
  return `<div class="report-bar" aria-hidden="true"><span style="width:${pct}%"></span></div>`;
}

// Aceeași observație apare des la mai multe citate: o scriem o dată, cu
// toate citatele dedesubt, în loc să repetăm blocuri identice.
function groupEvidence(evidence) {
  const groups = [];
  const byKey = new Map();
  for (const e of evidence) {
    const key = `${e.kind}|${e.note}`;
    if (!byKey.has(key)) {
      const group = { kind: e.kind, note: e.note, items: [] };
      byKey.set(key, group);
      groups.push(group);
    }
    byKey.get(key).items.push(e);
  }
  return groups;
}

function evidenceHtml(evidence) {
  if (!evidence?.length) return `<p class="fineprint">Niciun moment citabil în stenogramă pentru acest criteriu.</p>`;
  return `<ul class="evidence">${groupEvidence(evidence).map((g) => `
    <li class="evidence-${escapeHtml(g.kind)}">
      ${g.items.map((e) => `<blockquote>„${escapeHtml(e.quote)}”</blockquote>`).join("")}
      <p><span class="kind">${g.kind === "risk" ? "Risc" : "În favoare"}:</span> ${escapeHtml(g.note)}
      <span class="refs">${g.items.map((e) => e.turn_index != null
        ? `<a href="#transcript-${e.turn_index}" title="${escapeHtml(e.stage_label || e.stage || "")}">replica ${e.turn_index + 1}</a>`
        : escapeHtml(e.stage_label || e.stage || "")).join(", ")}</span></p>
    </li>`).join("")}</ul>`;
}

function transcriptHtml(transcript) {
  if (!transcript?.length) return `<p class="fineprint">Stenograma nu e disponibilă pentru această ședință.</p>`;
  let lastStage = null;
  return transcript.map((t) => {
    const marker = t.stage !== lastStage
      ? `<div class="stage-marker">${escapeHtml(t.stage_label || t.stage)}</div>` : "";
    lastStage = t.stage;
    const who = t.speaker === "candidate" ? "Candidat" : `${t.speaker_name} · ${t.speaker_role}`;
    return `${marker}<div class="line ${t.speaker === "candidate" ? "candidate" : "active-speaker"}" id="transcript-${t.index}">
      <b>${escapeHtml(who)}</b><p>${escapeHtml(t.text)}</p></div>`;
  }).join("");
}

function listHtml(title, items, empty) {
  const body = items?.length
    ? items.map((i) => `<li>${escapeHtml(i)}</li>`).join("")
    : `<li class="none">${empty}</li>`;
  return `<section><h4>${title}</h4><ul>${body}</ul></section>`;
}

export function renderReport(el, report) {
  if (!el || !report) return;
  const members = report.members?.length ? report.members
    : Object.entries(report.member_grades || {}).map(([id, g]) => ({ id, name: id, role: "", grade: g }));
  const criteria = report.rationale?.length ? report.rationale : [
    { label: "Motivație", score: report.motivation, max: 20, summary: "", evidence: [] },
    { label: "Aptitudini specifice", score: report.aptitude, max: 40, summary: "", evidence: [] },
    { label: "Etică profesională", score: report.ethics, max: 40, summary: "", evidence: [] },
  ];
  const complete = report.complete !== false;
  const covered = report.covered || {};
  const PART = { motivation: "prezentare", aptitude: "text", ethics: "etica" };
  const held = (c) => covered[PART[c.criterion]] !== false;
  const ta = covered.text === false ? null : report.text_analysis;
  const turns = report.transcript?.length || 0;
  el.hidden = false;
  el.innerHTML = `
    <header class="doc-head">
      <h2 id="reportTitle" tabindex="-1">Fișă de evaluare</h2>
      <p>${escapeHtml(report.disclaimer || "Estimare euristică de antrenament, nu rezultat oficial.")}</p>
    </header>

    ${!complete ? `<div class="verdict unfinished"><div>
      <p class="verdict-label">Interviu încheiat înainte de final</p>
      <p class="verdict-meta">Fără notă: comisia notează doar o probă dusă până la capăt. Mai jos sunt observațiile pentru părțile susținute.</p>
    </div></div>` : `<div class="verdict ${report.passed ? "passed" : "failed"}">
      <div class="verdict-grade">${grade(report.grade)}</div>
      <div>
        <p class="verdict-label">${escapeHtml(report.passed_label ||
          (report.passed ? "Peste pragul de admitere (7)" : "Sub pragul de admitere (7)"))}</p>
        <p class="verdict-meta">Media notelor celor ${members.length} membri · ${escapeHtml(report.total)} din 100 de puncte</p>
      </div>
    </div>

    <h3>Notele membrilor comisiei</h3>
    <table class="doc-table">
      <thead><tr><th scope="col">Membru</th><th scope="col" class="role">Calitatea</th><th scope="col">Nota</th></tr></thead>
      <tbody>${members.map((m) => `
        <tr><th scope="row">${escapeHtml(m.name)}${m.comment ? `<small>${escapeHtml(m.comment)}</small>` : ""}</th><td class="role">${escapeHtml(m.role)}</td><td>${grade(m.grade)}</td></tr>`).join("")}
      </tbody>
    </table>`}

    <h3>Criterii și motivarea punctajului</h3>
    ${criteria.map((c) => `
      <section class="criterion">
        <div class="criterion-head"><h4>${escapeHtml(c.label)}</h4><strong>${held(c) ? `${c.score}/${c.max}` : "Nesusținută"}</strong></div>
        ${held(c) ? `${bar(c.score, c.max)}
        ${c.summary ? `<p>${escapeHtml(c.summary)}</p>` : ""}
        ${evidenceHtml(c.evidence)}` : ""}
      </section>`).join("")}

    ${ta ? `<h3>Analiza textului la prima vedere</h3>
      <table class="doc-table">
        <tbody>
          <tr><th scope="row">Structură</th><td>${ta.structure}/10</td></tr>
          <tr><th scope="row">Gândire critică</th><td>${ta.critical_thinking}/10</td></tr>
          <tr><th scope="row">Legătura cu realitatea socială</th><td>${ta.social_reality}/10</td></tr>
          <tr><th scope="row">Total</th><td><strong>${ta.total}/${ta.max}</strong></td></tr>
        </tbody>
      </table>
      ${(ta.feedback || []).length ? `<div class="doc-lists">${listHtml("Observații", ta.feedback, "")}</div>` : ""}` : ""}

    <h3>Pentru următoarea încercare</h3>
    <div class="doc-lists">
      ${listHtml("Puncte tari", report.strengths, "Niciunul consemnat în stenogramă.")}
      ${listHtml("Riscuri", report.risks, "Niciunul consemnat.")}
      ${listHtml("Exerciții", report.exercises, "—")}
    </div>

    <details class="doc-transcript">
      <summary>Stenograma ședinței<span>${turns} ${turns === 1 ? "replică" : turns >= 20 ? "de replici" : "replici"}</span></summary>
      <div class="report-transcript">${transcriptHtml(report.transcript)}</div>
    </details>

    <p class="fineprint">Personaje fictive. Întrebări de antrenament construite pe structura și criteriile publice ale probei, nu subiecte reale. Evaluarea nu este diagnostic psihologic și nu garantează admiterea.</p>`;

  // Trimiterile „replica N” deschid stenograma înainte de salt.
  const details = el.querySelector?.(".doc-transcript");
  el.querySelectorAll?.('a[href^="#transcript-"]').forEach((a) => {
    a.addEventListener("click", (event) => {
      if (details) details.open = true;
      const target = el.querySelector?.(a.getAttribute("href"));
      if (!target) return;
      event.preventDefault();
      target.scrollIntoView({ block: "start" });
    });
  });
  el.querySelector?.("#reportTitle")?.focus?.({ preventScroll: true });
  const reducedMotion = globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  el.scrollIntoView?.({ behavior: reducedMotion ? "instant" : "smooth", block: "start" });
}
