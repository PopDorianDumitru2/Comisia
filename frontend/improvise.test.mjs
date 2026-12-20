// node frontend/improvise.test.mjs
import assert from "node:assert";
import { acceptLine } from "./improvise.js";
assert.equal(acceptLine("„Ce ați făcut atunci, concret?”"), "Ce ați făcut atunci, concret?");
assert.equal(acceptLine("Mulțumesc."), "");
assert.equal(acceptLine("<skip_turn> Ce ați făcut atunci, concret?"), "");
assert.equal(acceptLine("Ce ați făcut atunci, concret?", ["Bună ziua. Ce ați făcut atunci concret"]), "");
console.log("improvise.test.mjs OK");
