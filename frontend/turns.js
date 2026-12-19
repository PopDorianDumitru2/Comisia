// Ce înseamnă o replică a membrului după ce candidatul a răspuns.
//   "closing"  - își încheie rândul („Mulțumesc.”)
//   "nudge"    - doar îl îndeamnă să continue; rândul rămâne al candidatului
//   "cut"      - candidatul l-a întrerupt; replica nu se pune la socoteală
//   "followUp" - o întrebare de continuare
export function replyKind(text, interrupted = false) {
  const line = String(text || "").replace(/\[[^\]]*\]/g, " ").trim();
  if (interrupted || !/[.?!…]["”]?$/.test(line)) return "cut";
  const words = line.split(/\s+/).length;
  if (!line.includes("?")) {
    if (words <= 9 && /mulțum(esc|im)/i.test(line) && !/continua/i.test(line)) return "closing";
    if (words <= 9 && /(continua|ascult|poftiți|gândiți|grăbiți|timp)/i.test(line)) return "nudge";
  }
  return "followUp";
}
