"""Așază clipurile de ascultare ale membrilor exact peste fotografia comisiei.

Clipurile generate vin cu încadrări diferite (unele mărite, unele lățite).
Scriptul găsește poziția fiecăruia în comisia-5.webp, îl reproiectează în
coloana scaunului (410x1152, aceeași felie ca seat-*.jpg), îi potrivește
culoarea și îi topește marginile în fotografie. Un clip care nu se termină în
poza din care a plecat e redat dus-întors.

  pip install opencv-python-headless numpy      (și ffmpeg în PATH)
  python tools/fit_loops.py frontend/public/assets

Intrare: loops/{membru}{,-idle,-notes,-thinking}.mp4
Ieșire:  loops/seat/{membru}-{nod,idle,notes,thinking}.mp4
"""
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

SEATS = ["psiholog", "judecator-civil", "presedinte", "procuror", "membru-tacut"]
VARIANTS = {"nod": "", "idle": "-idle", "notes": "-notes", "thinking": "-thinking"}
W, H = 410, 1152
FEATHER = 36
# Excepții: "skip" = clipul nu poate fi așezat (fundalul e la altă scară decât
# omul: stema alunecă în cadru, paharul se dublează); "feather" = margine mai
# îngustă, când clipul e tăiat strâns și omul se mișcă peste margine (altfel
# rămâne o urmă a capului din fotografie).
OPTIONS = {
    "procuror-nod": {"skip": True},  # vezi și UNAVAILABLE din frontend/loops.js
    "membru-tacut-notes": {"feather": 8},
}
PINGPONG_ABOVE = 3.0  # diferența medie prim cadru / ultim cadru (0-255)


def read(path):
    cap, frames = cv2.VideoCapture(str(path)), []
    fps = cap.get(cv2.CAP_PROP_FPS) or 24
    while True:
        ok, frame = cap.read()
        if not ok:
            return frames, fps
        frames.append(frame)


def fit(frame, photo_features, sift):
    """Scală și deplasare pe fiecare axă: cadru -> fotografie."""
    kp, dp = photo_features
    h, w = frame.shape[:2]
    best = (0, None, None)
    for squeeze in (1, .8, .65, .5):  # clipurile lățite se potrivesc abia strânse
        gray = cv2.cvtColor(cv2.resize(frame, (int(w * squeeze), h)), cv2.COLOR_BGR2GRAY)
        k, d = sift.detectAndCompute(gray, None)
        good = [a for a, b in cv2.BFMatcher().knnMatch(d, dp, k=2) if a.distance < .75 * b.distance]
        if len(good) < 8:
            continue
        src = np.float32([k[m.queryIdx].pt for m in good]) / [squeeze, 1]
        dst = np.float32([kp[m.trainIdx].pt for m in good])
        _, inliers = cv2.estimateAffine2D(src, dst, ransacReprojThreshold=4, maxIters=8000)
        keep = inliers.ravel().astype(bool)
        if keep.sum() > best[0]:
            best = (int(keep.sum()), np.polyfit(src[keep, 0], dst[keep, 0], 1), np.polyfit(src[keep, 1], dst[keep, 1], 1))
    if best[0] < 60:
        raise SystemExit(f"potrivire nesigură ({best[0]} puncte)")
    return best


def main(assets):
    assets = Path(assets)
    photo = cv2.imread(str(assets / "comisia-5.webp"))
    sift = cv2.SIFT_create(12000, contrastThreshold=.01)
    features = sift.detectAndCompute(cv2.cvtColor(photo, cv2.COLOR_BGR2GRAY), None)
    out_dir = assets / "loops" / "seat"
    out_dir.mkdir(parents=True, exist_ok=True)
    for index, member in enumerate(SEATS):
        x0 = index * photo.shape[1] / len(SEATS)
        base = cv2.warpAffine(photo, np.float32([[1, 0, -x0], [0, 1, 0]]), (W, H), borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
        for name, suffix in VARIANTS.items():
            options = OPTIONS.get(f"{member}-{name}", {})
            if options.get("skip"):
                continue
            source = assets / "loops" / f"{member}{suffix}.mp4"
            if not source.exists():
                print("lipsește", source)
                continue
            frames, fps = read(source)
            feather = options.get("feather", FEATHER)
            points, ax, ay = fit(frames[0], features, sift)
            h, w = frames[0].shape[:2]
            matrix = np.float32([[ax[0], 0, ax[1] - x0], [0, ay[0], ay[1]]])
            left, right = ax[1] - x0, ax[1] - x0 + w * ax[0]
            top, bottom = ay[1], ay[1] + h * ay[0]
            xs, ys = np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32)

            def ramp(v, lo, hi, size):
                # margine topită doar unde clipul se termină înăuntrul scaunului
                a = np.ones_like(v)
                if lo > -8:
                    a = np.minimum(a, np.clip((v - lo - 3) / feather, 0, 1))
                if hi < size + 8:
                    a = np.minimum(a, np.clip((hi - 3 - v) / feather, 0, 1))
                return a
            alpha = np.minimum.outer(ramp(ys, top, bottom, H), ramp(xs, left, right, W))[..., None]
            alpha = alpha * alpha * (3 - 2 * alpha)

            def warp(f):
                return cv2.warpAffine(f, matrix, (W, H), flags=cv2.INTER_AREA if ax[0] < 1 else cv2.INTER_CUBIC,
                                      borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
            first = warp(frames[0])
            solid = alpha[..., 0] > .99
            offset = np.median(base[solid] - first[solid], axis=0)
            drift = float(np.abs(frames[0].astype(int) - frames[-1].astype(int)).mean())
            rendered = [np.clip(base + (warp(f) + offset - base) * alpha, 0, 255).astype(np.uint8) for f in frames]
            if drift > PINGPONG_ABOVE:
                rendered += rendered[-2:0:-1]
            encoder = subprocess.Popen(
                ["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
                 "-an", "-vf", "scale=out_color_matrix=bt709", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                 "-c:v", "libx264", "-preset", "slow", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                 str(out_dir / f"{member}-{name}.mp4")], stdin=subprocess.PIPE)
            for f in rendered:
                encoder.stdin.write(f.tobytes())
            encoder.stdin.close()
            if encoder.wait():
                raise SystemExit("ffmpeg a eșuat")
            print(f"{member}-{name}: {points} puncte, culoare {np.round(offset, 1)}, diferență cap-coadă {drift:.1f}, {len(rendered)/fps:.1f}s")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1])
