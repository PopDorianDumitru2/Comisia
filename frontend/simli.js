// Față Simli + agent ElevenLabs direct din browser (fără LiveKit).
//
// Serverul dă, pentru un tur de vorbire: sessionToken Simli (fața membrului)
// și signedUrl ElevenLabs (agentul membrului). Aici:
//   microfon -> PCM16 -> WebSocket ElevenLabs (user_audio_chunk)
//   vocea agentului (audio_base_64, PCM16) -> Simli.sendAudioData -> față + voce
// Vocea se aude DOAR prin elementul audio Simli (sincron cu buzele); nu o redăm
// separat. Interfața întoarsă e aceeași ca la clientul Anam: stopStreaming().

const SIMLI_SDK_URL = "https://cdn.jsdelivr.net/npm/simli-client@latest/+esm";
const SIMLI_RATE = 16000; // Simli cere PCM Int16 LE, 16 kHz, mono
const SIMLI_CHUNK_BYTES = 6000;

// ---------- utilitare PCM (pure, testate în simli.test.mjs) ----------

export function base64ToBytes(b64) {
  const binary = atob(b64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i);
  return bytes;
}

export function bytesToBase64(bytes) {
  let binary = "";
  const step = 0x8000;
  for (let i = 0; i < bytes.length; i += step) {
    binary += String.fromCharCode.apply(null, bytes.subarray(i, i + step));
  }
  return btoa(binary);
}

// "pcm_16000" -> 16000; alte formate (ex. ulaw_8000) nu sunt suportate.
export function pcmRate(format, fallback = SIMLI_RATE) {
  if (!format) return fallback;
  const match = /^pcm_(\d+)$/.exec(String(format));
  if (!match) throw new Error(`Format audio nesuportat pentru Simli: ${format} (setează PCM pe agent)`);
  return Number(match[1]);
}

export function floatToPcm16(samples) {
  const out = new Int16Array(samples.length);
  for (let i = 0; i < samples.length; i += 1) {
    const s = Math.max(-1, Math.min(1, samples[i]));
    out[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
  }
  return new Uint8Array(out.buffer);
}

// Reeșantionare liniară PCM16 LE mono. Același rate -> aceiași octeți.
export function resamplePcm16(bytes, fromRate, toRate) {
  if (fromRate === toRate) return bytes;
  const usable = bytes.length - (bytes.length % 2);
  const input = new Int16Array(bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + usable));
  const length = Math.max(1, Math.round((input.length * toRate) / fromRate));
  const output = new Int16Array(length);
  const ratio = fromRate / toRate;
  for (let i = 0; i < length; i += 1) {
    const pos = i * ratio;
    const left = Math.floor(pos);
    const right = Math.min(left + 1, input.length - 1);
    const frac = pos - left;
    output[i] = Math.round((input[Math.min(left, input.length - 1)] || 0) * (1 - frac) + (input[right] || 0) * frac);
  }
  return new Uint8Array(output.buffer);
}

export function chunkBytes(bytes, size = SIMLI_CHUNK_BYTES) {
  const chunks = [];
  for (let i = 0; i < bytes.length; i += size) chunks.push(bytes.subarray(i, Math.min(i + size, bytes.length)));
  return chunks;
}

// ---------- client live ----------

export async function startSimliSeat({ data, memberId, seat, microphone = true, onMessage, onToolSwitch, onClosed, onError }) {
  const { SimliClient, LogLevel } = await import(SIMLI_SDK_URL);

  const video = document.createElement("video");
  video.id = `simli-video-${memberId}`;
  video.className = "avatar-live";
  video.autoplay = true;
  video.playsInline = true;
  video.muted = true; // vocea vine prin elementul audio
  const audio = document.createElement("audio");
  audio.autoplay = true;
  seat.slot.replaceChildren(video, audio);

  let closed = false;
  let simliReady = false;
  const pending = []; // vocea sosită înainte ca fața să fie gata
  let outputRate = SIMLI_RATE;
  let inputRate = SIMLI_RATE;
  let micReady = false;
  let stream = null;
  let audioCtx = null;
  let processor = null;
  let responseSeq = 0;

  const simli = new SimliClient(data.sessionToken, video, audio, null, LogLevel?.ERROR ?? 0);
  const ws = new WebSocket(data.signedUrl);

  const sendToSimli = (bytes) => {
    for (const chunk of chunkBytes(bytes)) {
      if (simliReady) {
        try { simli.sendAudioData(chunk); } catch (error) { onError(error); }
      } else {
        pending.push(chunk);
      }
    }
  };

  const close = async (reason) => {
    if (closed) return;
    closed = true;
    try { processor?.disconnect(); } catch { /* ignorăm */ }
    stream?.getTracks().forEach((t) => t.stop());
    try { await audioCtx?.close(); } catch { /* ignorăm */ }
    try { if (ws.readyState <= 1) ws.close(); } catch { /* ignorăm */ }
    try { await simli.stop(); } catch { /* deja oprit */ }
    seat.hide(true);
    onClosed(reason);
  };

  ws.addEventListener("open", () => {
    const init = { type: "conversation_initiation_client_data" };
    if (data.dynamicVariables && Object.keys(data.dynamicVariables).length) {
      init.dynamic_variables = data.dynamicVariables;
    }
    ws.send(JSON.stringify(init));
  });
  ws.addEventListener("close", () => close("elevenlabs_closed"));
  ws.addEventListener("error", () => onError(new Error("Conexiunea cu agentul ElevenLabs a eșuat")));
  ws.addEventListener("message", (event) => {
    let msg;
    try { msg = JSON.parse(event.data); } catch { return; }
    switch (msg.type) {
      case "conversation_initiation_metadata": {
        const meta = msg.conversation_initiation_metadata_event || {};
        try {
          outputRate = pcmRate(meta.agent_output_audio_format);
          inputRate = pcmRate(meta.user_input_audio_format);
        } catch (error) {
          onError(error);
          close("unsupported_audio_format");
          return;
        }
        micReady = true;
        break;
      }
      case "audio": {
        const b64 = msg.audio_event?.audio_base_64;
        if (b64) sendToSimli(resamplePcm16(base64ToBytes(b64), outputRate, SIMLI_RATE));
        break;
      }
      case "interruption":
        pending.length = 0;
        try { simli.ClearBuffer(); } catch { /* ignorăm */ }
        break;
      case "ping":
        ws.send(JSON.stringify({ type: "pong", event_id: msg.ping_event?.event_id }));
        break;
      case "user_transcript": {
        const text = msg.user_transcription_event?.user_transcript;
        if (text) onMessage({ id: `u-${Date.now()}-${responseSeq += 1}`, role: "user", content: text });
        break;
      }
      case "agent_response": {
        const text = msg.agent_response_event?.agent_response;
        if (text) onMessage({ id: `a-${Date.now()}-${responseSeq += 1}`, role: "persona", content: text });
        break;
      }
      case "client_tool_call": {
        const call = msg.client_tool_call || {};
        if (call.tool_name === "switch_face" && call.parameters?.member_id) onToolSwitch(call.parameters.member_id);
        ws.send(JSON.stringify({ type: "client_tool_result", tool_call_id: call.tool_call_id, result: "ok", is_error: false }));
        break;
      }
      default:
        break;
    }
  });

  // Microfon -> agent, la rata cerută de agent (implicit 16 kHz).
  try {
    if (microphone) await startMic();
  } catch (error) {
    await close("mic_failed");
    throw error;
  }

  simli.on?.("error", (detail) => onError(new Error(`Simli: ${detail}`)));
  simli.on?.("stop", () => close("simli_stopped"));
  try {
    await simli.start(); // se rezolvă la primul frame afișat
  } catch (error) {
    await close("simli_start_failed");
    throw error;
  }
  if (closed) throw new Error("Sesiunea s-a închis înainte de primul frame");
  simliReady = true;
  for (const chunk of pending.splice(0)) {
    try { simli.sendAudioData(chunk); } catch (error) { onError(error); }
  }
  seat.show();

  return { stopStreaming: () => close("stopped") };

  async function startMic() {
    stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    try { audioCtx = new AudioContext({ sampleRate: SIMLI_RATE }); } catch { audioCtx = new AudioContext(); }
    const source = audioCtx.createMediaStreamSource(stream);
    processor = audioCtx.createScriptProcessor(2048, 1, 1);
    processor.onaudioprocess = (event) => {
      if (closed || !micReady || ws.readyState !== WebSocket.OPEN) return;
      const pcm = floatToPcm16(event.inputBuffer.getChannelData(0));
      const bytes = resamplePcm16(pcm, audioCtx.sampleRate, inputRate);
      ws.send(JSON.stringify({ user_audio_chunk: bytesToBase64(bytes) }));
    };
    source.connect(processor);
    processor.connect(audioCtx.destination); // necesar ca procesorul să ruleze; ieșirea e tăcere
  }
}
