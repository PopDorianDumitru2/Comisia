// Teste pentru AnamSeatManager cu client fals. Rulare: node frontend/anam.test.mjs
import assert from "node:assert";
import { AnamSeatManager } from "./anam.js";

function seat() {
  return { slot: {}, shown: false, show() { this.shown = true; }, hide() { this.shown = false; } };
}

const seats = { psiholog: seat(), procuror: seat(), presedinte: seat() };
const calls = [];
const clients = [];
const manager = new AnamSeatManager({
  getSeat: (id) => seats[id],
  fetchFn: async (url, opts) => {
    const body = JSON.parse(opts.body);
    calls.push(body);
    if (body.member_id === "presedinte") {
      return { ok: true, json: async () => ({ fallback: true, reason: "no_avatar" }) };
    }
    return { ok: true, json: async () => ({ mock: true, sessionToken: `mock-${body.member_id}` }) };
  },
  clientFactory: async (data, memberId, s) => {
    const client = {
      memberId,
      stopped: false,
      async stopStreaming() { this.stopped = true; s.hide(true); },
    };
    s.show();
    clients.push(client);
    return client;
  },
});

// Tur 1: psiholog pornește
let result = await manager.switchTo("psiholog");
assert.equal(result.ok, true);
assert.equal(manager.currentMember, "psiholog");
assert.equal(seats.psiholog.shown, true);

// Același membru: fără sesiune nouă
result = await manager.switchTo("psiholog");
assert.equal(result.same, true);
assert.equal(calls.length, 1);

// Tur 2: procuror — sesiunea veche se închide, fața se schimbă
manager.transcript.push({ id: "1", role: "persona", content: "De ce magistrat?" });
result = await manager.switchTo("procuror");
assert.equal(result.ok, true);
assert.equal(clients[0].stopped, true);
assert.equal(manager.currentMember, "procuror");
assert.match(calls[1].context_summary, /De ce magistrat/);

// Membru fără avatar: fallback pe loop, fără client
result = await manager.switchTo("presedinte");
assert.equal(result.fallback, true);
assert.equal(manager.currentMember, null);
assert.equal(clients[1].stopped, true);

// Text la prima vedere, ca în proba reală: înainte de intrarea în sală
// analiza scrisă NU e în contextul comisiei; la intrare, copiile ei ajung
// la comisie și intră în context_summary.
const prepManager = new AnamSeatManager({ getSeat: (id) => seats[id], fetchFn: async () => ({ ok: true, json: async () => ({}) }) });
prepManager.setPresentationSheet({ nume: "Ana Pop" });
prepManager.setUnseenTextContext({ kind: "proverb", text: "Graba strică treaba." }, "Teza: celeritate vs calitate.");
assert.doesNotMatch(prepManager.contextSummary(), /celeritate vs calitate/);
assert.doesNotMatch(prepManager.contextSummary(), /Ana Pop/);
prepManager.enterRoom({});
const summary = prepManager.contextSummary();
assert.match(summary, /Graba strică treaba/);
assert.match(summary, /ANALIZA SCRISĂ/);
assert.match(summary, /celeritate vs calitate/);
assert.match(summary, /Ana Pop/);
assert.match(summary, /prezinte oral analiza/);
prepManager.setUnseenTextContext(null);
assert.doesNotMatch(prepManager.contextSummary(), /Graba/);

prepManager.setPresentationSheet(Object.fromEntries(Array.from({ length: 5 }, (_, i) => [i, "x".repeat(500)])));
prepManager.setUnseenTextContext({ text: "Graba strică treaba." }, "O analiză amplă. ".repeat(200));
prepManager.stage = "text";
assert.match(prepManager.contextSummary(), /Graba strică treaba/);
assert.ok(prepManager.contextSummary().length <= 4000);
assert.doesNotMatch(prepManager.contextSummary(), /ULTIMUL RÂND/);
prepManager.setUnseenTextContext({ text: "Graba strică treaba." }, "O analiză amplă. ".repeat(400) + "ULTIMUL RÂND");
assert.match(prepManager.contextSummary({ full: true }), /ULTIMUL RÂND/);
prepManager.stage = "etica";
prepManager.setEthicsContext({ text: "Un coleg cere informații confidențiale." });
assert.match(prepManager.contextSummary(), /Un coleg cere informații/);

// Authorization starts during the outgoing audio tail, but streams never overlap.
let finishTail, finishStop;
const tail = new Promise((resolve) => { finishTail = resolve; });
await manager.switchTo("psiholog");
const count = clients.length;
clients.at(-1).stopStreaming = () => new Promise((resolve) => { finishStop = resolve; });
const incoming = manager.switchTo("procuror", { finishSpeaking: tail });
assert.equal(calls.at(-1).member_id, "procuror");
assert.equal(clients.length, count);
assert.equal(finishStop, undefined);
finishTail();
await new Promise(setImmediate);
assert.equal(clients.length, count);
finishStop();
assert.equal((await incoming).ok, true);
assert.equal(clients.length, count + 1);

await manager.stop();
console.log("anam.test.mjs: OK (switch, same-member, context, fallback, unseen-text)");
