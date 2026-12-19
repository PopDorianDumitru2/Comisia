// node frontend/improvise.test.mjs
import assert from "node:assert";
import { acceptLine, askAgent } from "./improvise.js";
assert.equal(acceptLine("„Ce ați făcut atunci, concret?”"), "Ce ați făcut atunci, concret?");
assert.equal(acceptLine("Mulțumesc."), "");
assert.equal(acceptLine("Ce ați făcut atunci, concret?", ["Bună ziua. Ce ați făcut atunci concret"]), "");
class Fake {
  constructor() { setTimeout(() => this.onopen(), 0); }
  send(raw) {
    const m = JSON.parse(raw);
    const say = (t) => setTimeout(() => this.onmessage({ data: JSON.stringify({ type: "agent_response", agent_response_event: { agent_response: t } }) }), 0);
    if (m.type === "conversation_initiation_client_data") say("Vă ascult.");
    if (m.type === "user_message") say("Întrebarea mea?");
  }
  close() { this.onclose?.(); }
}
class Silent { send() {} close() {} }
assert.equal(await askAgent("x", { variables: {}, timeoutMs: 500, WebSocketClass: Fake }), "Întrebarea mea?");
assert.equal(await askAgent("x", { variables: {}, timeoutMs: 30, WebSocketClass: Silent }), "");
console.log("improvise.test.mjs OK");
