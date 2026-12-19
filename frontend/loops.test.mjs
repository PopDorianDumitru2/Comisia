// node frontend/loops.test.mjs
import assert from "node:assert";
import { pickVariant } from "./loops.js";
let last = "idle"; const count = {};
for (let i = 0; i < 4000; i += 1) {
  const next = pickVariant(last);
  assert.ok(next === "idle" || next !== last);
  count[next] = (count[next] || 0) + 1; last = next;
}
assert.ok(count.idle > 4000 * .45 && count.notes && count.nod && count.thinking);
for (let i = 0; i < 500; i += 1) assert.notEqual(pickVariant("idle", new Set(["notes"])), "notes");
console.log("loops.test.mjs OK");
