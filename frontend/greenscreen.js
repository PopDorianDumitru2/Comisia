// Scoate fundalul verde din video-ul live, pe placa grafică (WebGL), cadru cu cadru.

const VERTEX = `attribute vec2 p; varying vec2 uv;
void main() { uv = vec2(p.x, 1.0 - p.y); gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0); }`;

// Verdele se măsoară față de colțul de sus al cadrului, unde nu ajunge nimeni.
// La contur se scade verdele amestecat, altfel rămâne o dungă în jurul părului.
const FRAGMENT = `precision mediump float; varying vec2 uv; uniform sampler2D frame;
void main() {
  vec3 c = texture2D(frame, uv).rgb;
  vec3 key = (texture2D(frame, vec2(.1, .03)).rgb + texture2D(frame, vec2(.5, .03)).rgb + texture2D(frame, vec2(.9, .03)).rgb) / 3.0;
  float range = max(key.g - max(key.r, key.b), .15);
  float k = clamp((c.g - max(c.r, c.b)) / range, 0.0, 1.0);
  float alpha = clamp((1.0 - k - .45) / .5, 0.0, 1.0);
  vec3 f = clamp((c - key * k) / max(1.0 - k, .3), 0.0, 1.0);
  float edge = clamp((k - .01) / .06, 0.0, 1.0);
  // Verdele reflectat pe piele și pe haine, nu doar la contur.
  f.g = min(f.g, (f.r + f.b) * .5 + .008);
  f.b = mix(f.b, min(f.b, f.r * 1.05 + .016), edge);
  f.g = min(f.g, max(f.r, (f.r + f.b) * .5) + .004);
  // Marginea cadrului: sus e o linie de compresie, în lateral mâneca se topește.
  alpha *= smoothstep(.008, .016, uv.y) * smoothstep(0.0, .015, uv.x) * smoothstep(0.0, .015, 1.0 - uv.x);
  gl_FragColor = vec4(f * alpha, alpha);
}`;

const painters = new WeakMap(); // canvas -> funcția care desenează un cadru

function painter(canvas) {
  if (painters.has(canvas)) return painters.get(canvas);
  const gl = canvas.getContext("webgl", { alpha: true, premultipliedAlpha: true, preserveDrawingBuffer: true, antialias: false });
  if (!gl) return null;
  const program = gl.createProgram();
  for (const [type, source] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]]) {
    const shader = gl.createShader(type);
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return null;
  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([0, 0, 1, 0, 0, 1, 1, 1]), gl.STATIC_DRAW);
  gl.enableVertexAttribArray(0);
  gl.bindAttribLocation(program, 0, "p");
  gl.vertexAttribPointer(gl.getAttribLocation(program, "p"), 2, gl.FLOAT, false, 0, 0);
  gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
  for (const [name, value] of [[gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE], [gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR]]) {
    gl.texParameteri(gl.TEXTURE_2D, name, value);
  }
  const paint = (video) => {
    if (gl.isContextLost()) return false;
    // Anam începe la rezoluție mică și o crește după câteva secunde.
    if (canvas.width !== video.videoWidth || canvas.height !== video.videoHeight) {
      canvas.width = video.videoWidth;
      canvas.height = video.videoHeight;
      gl.viewport(0, 0, canvas.width, canvas.height);
    }
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, video);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    return true;
  };
  painters.set(canvas, paint);
  return paint;
}

// Unde e capul: creștetul și mijlocul lui, în fracțiuni de cadru.
export function headOf(alpha, width, height) {
  for (let y = 0; y < height; y += 1) {
    let count = 0;
    for (let x = 0; x < width; x += 1) if (alpha[(y * width + x) * 4 + 3] > 128) count += 1;
    if (count < 3) continue;
    let sum = 0;
    let total = 0;
    for (let row = y; row < Math.min(height, y + Math.round(height * .12)); row += 1) {
      for (let x = 0; x < width; x += 1) if (alpha[(row * width + x) * 4 + 3] > 128) { sum += x + .5; total += 1; }
    }
    return { top: y / height, x: sum / total / width };
  }
  return null;
}

function measure(canvas) {
  const small = document.createElement("canvas");
  small.width = 96;
  small.height = 144;
  const context = small.getContext("2d");
  context.drawImage(canvas, 0, 0, 96, 144);
  return headOf(context.getImageData(0, 0, 96, 144).data, 96, 144);
}

// Mișcarea care readuce omul în poza de la început (poza din animații).
export function wayBack(rest, now) {
  if (!rest || !now || now.top > .7) return "";
  const scale = Math.min(1.15, Math.max(.75, (1 - rest.top) / (1 - now.top)));
  const shift = (rest.x - .5) - (now.x - .5) * scale;
  return `translateX(${(shift * 100).toFixed(2)}%) scale(${scale.toFixed(4)})`;
}

// Desenează video-ul în canvas până la stop(). Întoarce null fără WebGL.
// target = unde stă capul în poza de pe scaun; fără el, se păstrează primul cadru.
export function startKey(video, canvas, target = null) {
  const paint = painter(canvas);
  if (!paint) return null;
  let running = true;
  let rest = null;
  canvas.style.transition = "none";
  canvas.style.transform = "";
  const frame = () => {
    if (!running) return;
    if (video.videoWidth && video.readyState >= 2 && paint(video) && !rest) {
      // Anam încadrează mai strâns decât poza: omul ar apărea mai mare și mai sus.
      const first = measure(canvas);
      rest = target || first;
      canvas.style.transform = wayBack(target, first);
    }
    if (video.requestVideoFrameCallback) video.requestVideoFrameCallback(frame);
    else requestAnimationFrame(frame);
  };
  frame();
  return {
    // Ultimul cadru rămâne pe canvas și după ce se închide fluxul.
    stop() { running = false; },
    settle() {
      running = false;
      canvas.style.transition = "transform .4s ease-in-out";
      canvas.style.transform = wayBack(rest, rest && measure(canvas));
    },
  };
}
