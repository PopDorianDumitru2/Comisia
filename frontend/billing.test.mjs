// node frontend/billing.test.mjs
import assert from "node:assert";
import { offer, sessionsLabel } from "./billing.js";
assert.equal(offer({ enabled: false }).entry, "free");
assert.equal(offer({ enabled: true, sessions: 0, trial: true }).entry, "trial");
assert.equal(offer({ enabled: true, sessions: 2, trial: true }).entry, "paid");
assert.equal(offer({ enabled: true, sessions: 0, trial: false }).entry, "pay");
assert.equal(sessionsLabel(1), "o simulare");
assert.equal(sessionsLabel(5), "5 simulări");
assert.equal(sessionsLabel(20), "20 de simulări");
console.log("billing.test.mjs OK");
