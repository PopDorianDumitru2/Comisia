// Serverul formulează replica următoare din ce s-a spus (src/comisia_live/jurors.py).
// Orice nereușită sau întârziere -> întrebarea de rezervă a directorului.

export const IMPROVISE_TIMEOUT_MS = 13000;

// Replica trebuie să fie o singură intervenție scurtă, nu una deja spusă.
export function acceptLine(text, said = []) {
  const line = String(text || "").replace(/\[[^\]]*\]/g, " ").replace(/\s+/g, " ").trim().replace(/^vă ascult\.\s*/i, "").replace(/^[„"]|[”"]$/g, "");
  if (/[<_]|skip.?turn/i.test(line)) return ""; // comandă internă, nu o replică
  const plain = (s) => s.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();
  if (line.length < 20 || line.length > 420) return "";
  if (/directorul|instrucțiun|\{\{/i.test(line)) return "";
  if (said.some((s) => plain(s).includes(plain(line)))) return "";
  return line;
}
