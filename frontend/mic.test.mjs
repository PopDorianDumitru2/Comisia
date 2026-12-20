// node frontend/mic.test.mjs
import assert from "node:assert";
import { SpeechLevel, lineSpoken } from "./mic.js";
const run = (level, rms, from, ms) => { for (let t = from; t < from + ms; t += 50) level.push(rms, t); return from + ms; };
const level = new SpeechLevel();
let t = run(level, .003, 0, 2000);
assert.equal(level.silentFor(t), Infinity);
level.push(.3, t); // un pocnet
assert.equal(level.silentFor(t), Infinity);
t = run(level, .08, t, 1000);
assert.ok(level.silentFor(t) < 100);
t = run(level, .003, t, 2000);
assert.ok(level.silentFor(t) > 1900);
t = run(level, .012, t, 60000); // ventilator pornit: pragul se adaptează
assert.ok(level.silentFor(t) > 1000);
assert.equal(lineSpoken({ length: 300, spokenMs: 8000, quietMs: 1000 }), false); // pauză între propoziții
assert.equal(lineSpoken({ length: 300, spokenMs: 19000, quietMs: 1000 }), true);
assert.equal(lineSpoken({ length: 300, spokenMs: 8000, quietMs: 4000 }), true);
console.log("mic.test.mjs OK");
