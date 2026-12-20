// Pagină de verificare: animațiile de ascultare ale comisiei, la cerere. Fără AI.
import { IdleLoops } from "./loops.js";

const MEMBERS = [["psiholog", "Ana"], ["judecator-civil", "Mara"], ["presedinte", "Elena"], ["procuror", "Andrei"], ["profesor", "Victor"]];
const GESTURES = [["idle", "Ascultă"], ["nod", "Dă din cap"], ["notes", "Notează"], ["thinking", "Se gândește"]];
const $ = (selector) => document.querySelector(selector);

const loops = new IdleLoops();
$("#members").innerHTML = MEMBERS.map(([id]) => `
  <div class="member" data-member="${id}"><div class="idle"><video muted playsinline></video><video muted playsinline></video></div></div>`).join("");
$("#controls").innerHTML = MEMBERS.map(([id, name]) => `<section><h2>${name}</h2>${GESTURES
  .map(([gesture, label]) => `<button type="button" data-id="${id}" data-gesture="${gesture}">${label}</button>`).join("")}</section>`).join("");
for (const [id] of MEMBERS) loops.add(id, $(`[data-member="${id}"]`));
loops.start();

$("#auto").addEventListener("change", ({ target }) => {
  loops.hush(!target.checked);
  if (target.checked) for (const seat of loops.seats.values()) seat.repeat = null;
});
$("#repeat").addEventListener("change", ({ target }) => {
  if (!target.checked) for (const seat of loops.seats.values()) seat.repeat = null;
});
$("#controls").addEventListener("click", ({ target }) => {
  const button = target.closest("button");
  if (!button) return;
  $("#auto").checked = false; // ceilalți doar ascultă, ca să se vadă gestul ales
  loops.hush(true);
  loops.show(button.dataset.id, button.dataset.gesture, $("#repeat").checked);
});
setInterval(() => {
  for (const button of document.querySelectorAll("#controls button")) {
    button.classList.toggle("on", loops.seats.get(button.dataset.id).variant === button.dataset.gesture);
  }
}, 150);
