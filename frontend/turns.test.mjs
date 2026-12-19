// node frontend/turns.test.mjs  (replici reale din repetițiile cu agenții)
import assert from "node:assert";
import { replyKind } from "./turns.js";
assert.equal(replyKind("Mulțumesc."), "closing");
assert.equal(replyKind("Bine, vă mulțumesc."), "closing");
assert.equal(replyKind("Vă rog să continuați."), "nudge");
assert.equal(replyKind("Mulțumesc. Vă rog să continuați."), "nudge");
assert.equal(replyKind("Vă ascult."), "nudge");
assert.equal(replyKind("Ați menționat că ați lucrat trei ani ca asistent"), "cut");
assert.equal(replyKind("Ce ați făcut concret?", true), "cut");
assert.equal(replyKind("Ce ați făcut concret pentru acel bărbat?"), "followUp");
assert.equal(replyKind("Povestiți-mi despre o situație în care graba v-a costat."), "followUp");
assert.equal(replyKind("Mulțumesc. Dar ce ați simțit?"), "followUp");
console.log("turns.test.mjs OK");
