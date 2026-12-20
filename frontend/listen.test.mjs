// node frontend/listen.test.mjs
import assert from "node:assert";
import { AnswerListener, patience, sameWords } from "./listen.js";
const tick = (ms = 0) => new Promise((r) => setTimeout(r, ms));
const sockets = [];
class Fake {
  constructor(url, protocols) { Object.assign(this, { url, protocols, sent: [], readyState: 0 }); sockets.push(this); setTimeout(() => { this.readyState = 1; this.onopen(); }, 5); }
  send(x) { this.sent.push(x); }
  close() { this.readyState = 3; this.onclose({ code: 1000 }); }
  say(m) { this.onmessage({ data: JSON.stringify(m) }); }
}
const mic = { since: () => [new Uint8Array([1, 2])], onAudio: null };
let listener = new AnswerListener({ mic, SocketClass: Fake, getAccess: async () => ({ provider: "elevenlabs", token: "t", language: "ro" }) });
listener.start(0);
mic.onAudio(new Uint8Array([3, 4])); // înainte de legătură: nu se pierde
await tick(20);
assert.equal(sockets[0].sent.length, 2);
assert.equal(JSON.parse(sockets[0].sent[0]).audio_base_64, "AQI=");
sockets[0].say({ message_type: "partial_transcript", text: "Am anun" });
assert.equal(listener.text, "Am anun");
sockets[0].say({ message_type: "committed_transcript", text: "Am anunțat." });
sockets[0].say({ message_type: "partial_transcript", text: "Apoi" });
assert.equal(listener.text, "Am anunțat. Apoi");
sockets[0].close(); // legătura cade: continuă cu alta, fără să piardă textul
await tick(450);
assert.equal(sockets.length, 2);
sockets[1].say({ message_type: "partial_transcript", text: "am plecat" });
assert.equal(listener.text, "Am anunțat. Apoi am plecat");
listener.stop();
await tick(450);
assert.equal(sockets.length, 2);
listener = new AnswerListener({ mic, SocketClass: Fake, getAccess: async () => ({ provider: "deepgram", token: "jwt", model: "nova-3", language: "ro" }) });
listener.start(0);
await tick(20);
assert.deepEqual(sockets[2].protocols, ["bearer", "jwt"]);
sockets[2].say({ type: "Results", is_final: true, channel: { alternatives: [{ transcript: "Bună ziua." }] } });
sockets[2].say({ type: "Metadata" });
assert.equal(listener.text, "Bună ziua.");
listener.stop();
let lost = false;
listener = new AnswerListener({ mic, onLost: () => { lost = true; }, getAccess: async () => { throw new Error("503"); } });
await listener.start(0);
assert.ok(lost);
assert.ok(sameWords("Am anunțat, imediat.", "am anunțat imediat"));
const long = "Am anunțat imediat judecătoarea și am refăcut actul.";
assert.ok(patience("Bună ziua.", { finished: true }) > patience(long, { finished: false }));
assert.ok(patience(long, { finished: false }) > patience(long, { finished: true }));
console.log("listen.test.mjs OK");
