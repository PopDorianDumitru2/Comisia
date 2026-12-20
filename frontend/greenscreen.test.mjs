import assert from "node:assert/strict";
import { headOf, wayBack } from "./greenscreen.js";

const picture = (w, h, inside) => {
  const data = new Uint8ClampedArray(w * h * 4);
  for (let y = 0; y < h; y += 1) for (let x = 0; x < w; x += 1) if (inside(x, y)) data[(y * w + x) * 4 + 3] = 255;
  return data;
};
const head = headOf(picture(20, 40, (x, y) => y >= 10 && x >= 8 && x < 12), 20, 40);
assert.deepEqual(head, { top: .25, x: .5 });
assert.equal(headOf(picture(20, 40, () => false), 20, 40), null);

// Neschimbat: fără mișcare. Ridicat: se micșorează spre masă.
assert.equal(wayBack(head, head), "translateX(0.00%) scale(1.0000)");
assert.equal(wayBack({ top: .28, x: .5 }, { top: .2, x: .6 }), "translateX(-9.00%) scale(0.9000)");
assert.equal(wayBack(null, head), "");
console.log("greenscreen ok");
