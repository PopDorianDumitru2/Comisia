import assert from "node:assert";
import { renderReport, escapeHtml } from "./report.js";

const el = { hidden: true, innerHTML: "", scrollIntoView() {} };
renderReport(el, {
  grade: 8.75, passed: true, passed_label: "Peste pragul de admitere (7)", total: 88,
  disclaimer: "Estimare euristică de antrenament. Nu este rezultatul oficial.",
  members: [{ name: "Ana Enache", role: "Psiholog", grade: 8.52 }],
  rationale: [{
    label: "Motivație", score: 16, max: 20, summary: "Concretă.",
    evidence: [{ kind: "strength", quote: "Am <b>experiență</b> concretă.", note: "Motivație concretă.",
                 stage_label: "Partea 1 — Prezentare și motivație", turn_index: 1 }],
  }],
  strengths: ["Structură"], risks: ["Clișee"], exercises: ["Exersează"],
  transcript: [
    { index: 0, speaker: "presedinte", speaker_name: "Elena Vasilescu", speaker_role: "Judecător",
      stage: "prezentare", stage_label: "Partea 1 — Prezentare și motivație", text: "Prezentați-vă." },
    { index: 1, speaker: "candidate", speaker_name: "Candidat", speaker_role: "Candidat",
      stage: "prezentare", stage_label: "Partea 1 — Prezentare și motivație", text: "Am experiență concretă." },
    { index: 2, speaker: "procuror", speaker_name: "Andrei Petrescu", speaker_role: "Procuror",
      stage: "etica", stage_label: "Partea 3 — Speță de etică profesională", text: "O rudă vă cere un sfat." },
  ],
});
assert.equal(el.hidden, false);
assert.match(el.innerHTML, /8\.75/);
assert.match(el.innerHTML, /Peste pragul de admitere \(7\)/);
assert.match(el.innerHTML, /Ana Enache/);
assert.match(el.innerHTML, /16\/20/);
assert.match(el.innerHTML, /Nu este rezultatul oficial/);
assert.match(el.innerHTML, /Partea 3 — Speță de etică profesională/); // marcaj de etapă
assert.match(el.innerHTML, /id="transcript-1"/);
assert.match(el.innerHTML, /href="#transcript-1"/);
assert.doesNotMatch(el.innerHTML, /<b>experiență<\/b>/); // citatele sunt escapate
assert.equal(escapeHtml("<a>"), "&lt;a&gt;");
console.log("report.test.mjs OK");
