// Teste pentru utilitarele PCM Simli și alegerea furnizorului în manager.
// Rulare: node --experimental-detect-module frontend/simli.test.mjs
import assert from "node:assert";
import {
  base64ToBytes, bytesToBase64, chunkBytes, floatToPcm16, pcmRate, resamplePcm16,
} from "./simli.js";
import { AnamSeatManager } from "./anam.js";

// base64 dus-întors
const raw = new Uint8Array([0, 1, 2, 250, 255, 128]);
assert.deepEqual([...base64ToBytes(bytesToBase64(raw))], [...raw]);

// Formatul agentului
assert.equal(pcmRate("pcm_16000"), 16000);
assert.equal(pcmRate("pcm_24000"), 24000);
assert.equal(pcmRate(undefined), 16000);
assert.throws(() => pcmRate("ulaw_8000"), /nesuportat/);

// float -> PCM16 LE, cu clamp
const pcm = new Int16Array(floatToPcm16(new Float32Array([0, 1, -1, 2, -2])).buffer);
assert.deepEqual([...pcm], [0, 32767, -32768, 32767, -32768]);

// Reeșantionare: același rate = neschimbat; 24k -> 16k = 2/3 din eșantioane
const same = new Uint8Array(8);
assert.equal(resamplePcm16(same, 16000, 16000), same);
const ramp = new Int16Array(300).map((_, i) => i * 10);
const down = new Int16Array(resamplePcm16(new Uint8Array(ramp.buffer), 24000, 16000).buffer);
assert.equal(down.length, 200);
assert.equal(down[0], 0);
assert.equal(down[1], 15); // interpolare liniară între 10 și 20
const up = new Int16Array(resamplePcm16(new Uint8Array(new Int16Array([0, 100]).buffer), 8000, 16000).buffer);
assert.deepEqual([...up], [0, 50, 100, 100]);

// Chunk-uri pentru Simli
const chunks = chunkBytes(new Uint8Array(13000));
assert.deepEqual(chunks.map((c) => c.length), [6000, 6000, 1000]);

// Managerul folosește ruta comună și eticheta furnizorului în mock
const urls = [];
const seat = { slot: { replaceChildren() {} }, show() {}, hide() {} };
const manager = new AnamSeatManager({
  getSeat: () => seat,
  fetchFn: async (url) => {
    urls.push(url);
    return { ok: true, json: async () => ({ mock: true, provider: "simli", sessionToken: "mock-simli-psiholog" }) };
  },
  clientFactory: async (data) => ({ provider: data.provider, async stopStreaming() {} }),
});
const result = await manager.switchTo("psiholog");
assert.equal(result.ok, true);
assert.equal(manager.client.provider, "simli");
assert.deepEqual(urls, ["/api/face/session"]);

console.log("simli.test.mjs: OK");
