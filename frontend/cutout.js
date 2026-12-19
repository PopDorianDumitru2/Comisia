// Decupează membrul din fundalul feței live, cadru cu cadru: capul se mișcă în
// cadrul lui, deci o mască fixă ar lăsa să se vadă camera din spate sau ar tăia
// urechea. Rezultatul se desenează pe un canvas peste video (care rămâne sursa
// de sunet). Dacă detectorul nu pornește, rămâne masca fixă din CSS.

const VERSION = "1.5.0";
const CDN = `https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@${VERSION}`;
const MODEL = "assets/models/selfie_segmenter.tflite";

let loading = null;
let lastStamp = 0;
const stamp = () => (lastStamp = Math.max(lastStamp + 1, Math.round(performance.now())));

async function load() {
  const { FilesetResolver, ImageSegmenter } = await import(`${CDN}/vision_bundle.mjs`);
  const files = await FilesetResolver.forVisionTasks(`${CDN}/wasm`);
  const create = (delegate) => ImageSegmenter.createFromOptions(files, {
    baseOptions: { modelAssetPath: MODEL, delegate }, runningMode: "VIDEO", outputConfidenceMasks: true, outputCategoryMask: false,
  });
  const segmenter = await create("GPU").catch(() => create("CPU"));
  const blank = document.createElement("canvas"); // prima rulare e lentă: o facem acum
  blank.width = 384; blank.height = 256;
  blank.getContext("2d").fillRect(0, 0, 384, 256);
  segmenter.segmentForVideo(blank, stamp(), () => {});
  return segmenter;
}

export function prepareCutout() {
  loading ??= load().catch((error) => { console.info("Decuparea fețelor nu e disponibilă:", error.message); return null; });
  return loading;
}

// Încrederea 0..1 -> opacitate; marginea intră puțin în siluetă, ca să nu
// rămână un contur din fundalul vechi.
export const edge = (p) => { const t = Math.min(1, Math.max(0, (p - .45) / .45)); return t * t * (3 - 2 * t); };

// Steagul din biroul unui membru stă lipit de urechea lui și e luat drept om.
// Roșul, galbenul și albastrul lui sunt mult mai saturate decât pielea.
export const isFlag = (r, g, b) => (r > 90 && g < r * .34 && b < r * .38) || (r > 120 && g > 95 && b < g * .45) || (b > 60 && b > r * 1.7);

// Pornește decuparea unui <video>. onFirst: primul cadru decupat e gata.
export async function cutOut(video, onFirst = () => {}, { flagRightOf = 0, flagAbove = 1 } = {}) {
  const segmenter = await prepareCutout();
  if (!segmenter || !video.isConnected || !video.requestVideoFrameCallback) return null;
  const canvas = document.createElement("canvas");
  canvas.className = "avatar-live avatar-cut";
  const ctx = canvas.getContext("2d");
  const matte = document.createElement("canvas");
  const mctx = matte.getContext("2d");
  const probe = flagRightOf ? document.createElement("canvas").getContext("2d", { willReadFrequently: true }) : null;
  let alpha = null;
  let image = null;
  let first = true;
  let running = true;
  const frame = () => {
    if (!running || !video.isConnected) return;
    video.requestVideoFrameCallback(frame);
    if (!video.videoWidth) return;
    try {
      segmenter.segmentForVideo(video, stamp(), (result) => {
        const mask = result.confidenceMasks?.[0];
        if (!mask) return;
        const { width, height } = mask;
        const data = mask.getAsFloat32Array();
        if (!image || image.width !== width) {
          matte.width = width; matte.height = height;
          image = mctx.createImageData(width, height);
          alpha = null;
        }
        let colors = null;
        if (probe) {
          if (probe.canvas.width !== width) { probe.canvas.width = width; probe.canvas.height = height; }
          probe.drawImage(video, 0, 0, width, height);
          colors = probe.getImageData(0, 0, width, height).data;
        }
        // Steagul e mereu dincolo de ureche: de la marginea lui spre dreapta nu
        // mai e omul. Trei pixeli la rând, ca o umbră să nu treacă drept steag.
        for (let y = 0; colors && y < flagAbove * height; y += 1) {
          let run = 0;
          for (let x = Math.ceil(flagRightOf * width); x < width; x += 1) {
            const c = (y * width + x) * 4;
            run = isFlag(colors[c], colors[c + 1], colors[c + 2]) ? run + 1 : 0;
            if (run < 3) continue;
            data.fill(0, y * width + x - 3, (y + 1) * width);
            break;
          }
        }
        const fresh = !alpha;
        alpha ??= new Float32Array(data.length);
        for (let i = 0; i < data.length; i += 1) {
          alpha[i] = fresh ? data[i] : alpha[i] * .25 + data[i] * .75; // fără pâlpâire pe margine
          image.data[i * 4 + 3] = edge(alpha[i]) * 255;
        }
        mctx.putImageData(image, 0, 0);
        if (canvas.width !== video.videoWidth) { canvas.width = video.videoWidth; canvas.height = video.videoHeight; }
        ctx.globalCompositeOperation = "copy";
        ctx.drawImage(video, 0, 0);
        ctx.globalCompositeOperation = "destination-in";
        ctx.imageSmoothingQuality = "high";
        ctx.drawImage(matte, 0, 0, canvas.width, canvas.height);
      });
    } catch (error) {
      console.info("Decuparea s-a oprit:", error.message);
      stop();
      return;
    }
    if (first) {
      first = false;
      video.after(canvas);
      video.style.opacity = "0";
      video.parentElement.classList.add("cut");
      onFirst();
    }
  };
  const stop = () => {
    running = false;
    canvas.remove();
    video.style.opacity = "";
    video.parentElement?.classList.remove("cut");
  };
  video.requestVideoFrameCallback(frame);
  return { canvas, freeze: () => { running = false; }, stop };
}
