// Membrul care primește cuvântul își formulează singur întrebarea: agentul lui
// ElevenLabs citește discuția de până acum, într-o legătură scurtă, doar text.
// Orice nereușită sau întârziere -> întrebarea de rezervă a directorului.

export const IMPROVISE_TIMEOUT_MS = 6000;

// Replica trebuie să fie o singură intervenție scurtă, nu una deja spusă.
export function acceptLine(text, said = []) {
  const line = String(text || "").replace(/\[[^\]]*\]/g, " ").replace(/\s+/g, " ").trim().replace(/^vă ascult\.\s*/i, "").replace(/^[„"]|[”"]$/g, "");
  const plain = (s) => s.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();
  if (line.length < 20 || line.length > 420) return "";
  if (/directorul|instrucțiun|\{\{/i.test(line)) return "";
  if (said.some((s) => plain(s).includes(plain(line)))) return "";
  return line;
}

export function askAgent(url, { variables, timeoutMs, WebSocketClass = WebSocket }) {
  return new Promise((resolve) => {
    const socket = new WebSocketClass(url);
    let asked = false;
    const finish = (text) => {
      clearTimeout(timer);
      socket.onclose = null;
      try { socket.close(); } catch { /* deja închis */ }
      resolve(text);
    };
    const timer = setTimeout(() => finish(""), timeoutMs);
    socket.onerror = () => finish("");
    socket.onclose = () => finish("");
    socket.onopen = () => socket.send(JSON.stringify({
      type: "conversation_initiation_client_data",
      conversation_config_override: { conversation: { text_only: true } },
      dynamic_variables: variables,
    }));
    socket.onmessage = (event) => {
      const data = JSON.parse(event.data);
      if (data.type === "ping") socket.send(JSON.stringify({ type: "pong", event_id: data.ping_event.event_id }));
      if (data.type !== "agent_response") return;
      if (asked) { finish(data.agent_response_event.agent_response); return; }
      asked = true; // prima replică e doar semnalul că agentul e gata
      socket.send(JSON.stringify({ type: "user_message", text: "[COMISIA] Aveți cuvântul. Formulați acum întrebarea." }));
    };
  });
}
