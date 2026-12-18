// Ecranul de raport post-interviu (după deliberare): scor, transcript, de ce.
// Folosit de sala principală (app.js) și de pagina de test Anam.
export function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;").replaceAll("'", "&#39;");
}

function bar(score, max) {
  const pct = max ? Math.max(0, Math.min(100, (score / max) * 100)) : 0;
  return `<div class="report-bar"><span style="width:${pct}%"></span></div>`;
}

function evidenceHtml(evidence) {
  if (!evidence?.length) return `<p class="fineprint">Fără momente citabile în transcript pentru criteriul ăsta.</p>`;
  return `<ul class="evidence">${evidence.map((e) => `
    <li class="evidence-${escapeHtml(e.kind)}">
      <blockquote>„${escapeHtml(e.quote)}”</blockquote>
      <p>${e.kind === "risk" ? "Risc. " : "Punct tare. "}${escapeHtml(e.note)}
      <span class="fineprint">(${escapeHtml(e.stage_label || e.stage || "")}${e.turn_index != null ? ` · <a href="#transcript-${e.turn_index}">vezi în transcript</a>` : ""})</span></p>
    </li>`).join("")}</ul>`;
}

function transcriptHtml(transcript) {
  if (!transcript?.length) return `<p class="fineprint">Transcript indisponibil pentru sesiunea asta.</p>`;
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

export function renderReport(el, report) {
  if (!el || !report) return;
  const members = report.members?.length ? report.members
    : Object.entries(report.member_grades || {}).map(([id, grade]) => ({ id, name: id, role: "", grade }));
  const criteria = report.rationale?.length ? report.rationale : [
    { label: "Motivație", score: report.motivation, max: 20, summary: "", evidence: [] },
    { label: "Aptitudini specifice", score: report.aptitude, max: 40, summary: "", evidence: [] },
    { label: "Etică profesională", score: report.ethics, max: 40, summary: "", evidence: [] },
  ];
  el.hidden = false;
  el.innerHTML = `
    <h2>Raport după deliberare</h2>
    <p class="report-disclaimer">${escapeHtml(report.disclaimer ||
      "Estimare euristică de antrenament, nu rezultat oficial.")}</p>
    <div class="report-grade ${report.passed ? "passed" : "failed"}">
      <strong>${Number(report.grade).toFixed(2)}</strong>
      <span>${escapeHtml(report.passed_label ||
        (report.passed ? "Peste pragul de admitere (7)" : "Sub pragul de admitere (7)"))}</span>
      <span class="fineprint">media notelor celor 5 membri · total ${report.total}/100</span>
    </div>
    <h3>Notele membrilor</h3>
    <div class="member-grades">${members.map((m) => `
      <div class="score"><span>${escapeHtml(m.name)}<br><small>${escapeHtml(m.role)}</small></span>
      <strong>${Number(m.grade).toFixed(2)}</strong></div>`).join("")}</div>
    <h3>Scor pe criterii (20/40/40) — și de ce</h3>
    ${criteria.map((c) => `
      <section class="criterion">
        <div class="criterion-head"><span>${escapeHtml(c.label)}</span><strong>${c.score}/${c.max}</strong></div>
        ${bar(c.score, c.max)}
        ${c.summary ? `<p>${escapeHtml(c.summary)}</p>` : ""}
        ${evidenceHtml(c.evidence)}
      </section>`).join("")}
    ${report.text_analysis ? `<h3>Analiza textului la prima vedere</h3>
      <p>Structură ${report.text_analysis.structure}/10 · gândire critică ${report.text_analysis.critical_thinking}/10 ·
      realitate socială ${report.text_analysis.social_reality}/10 · total ${report.text_analysis.total}/${report.text_analysis.max}</p>
      <ul>${(report.text_analysis.feedback || []).map((f) => `<li>${escapeHtml(f)}</li>`).join("")}</ul>` : ""}
    <h3>Puncte tari</h3><ul>${(report.strengths || []).map((i) => `<li>${escapeHtml(i)}</li>`).join("") || "<li>—</li>"}</ul>
    <h3>Riscuri</h3><ul>${(report.risks || []).map((i) => `<li>${escapeHtml(i)}</li>`).join("") || "<li>—</li>"}</ul>
    <h3>Exerciții</h3><ul>${(report.exercises || []).map((i) => `<li>${escapeHtml(i)}</li>`).join("") || "<li>—</li>"}</ul>
    <h3>Transcriptul conversației</h3>
    <div class="report-transcript">${transcriptHtml(report.transcript)}</div>`;
  el.scrollIntoView?.({ behavior: "smooth", block: "start" });
}
