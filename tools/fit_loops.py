"""Așază clipurile de ascultare ale membrilor exact peste fotografia comisiei.

Clipurile (720x1280, 24 fps) pornesc și se termină în decupajul de 648x1152 din
comisia-5.webp dat de WINDOWS. Din fiecare rămâne doar omul, cu brațele lui:
restul cadrului (perete, masă, vecini) e luat din fotografie, deci nimic nu se
vede dublat la margini. ZONES sunt golurile reale dintre oameni, nu cinci
coloane egale: brațele trec peste coloane. Aceleași cifre sunt în
frontend/loops.js (ZONES).

  pip install opencv-python-headless numpy      (și ffmpeg în PATH)
  python tools/fit_loops.py <dosar clipuri> frontend/public/assets

Intrare: {membru}-{idle,nod,notes,thinking}.mp4
Ieșire:  loops/seat/ cu aceleași nume
"""
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

VARIANTS = ["idle", "nod", "notes", "thinking"]
WINDOWS = {"psiholog": 0, "judecator-civil": 291, "presedinte": 700, "procuror": 1110, "membru-tacut": 1400}
ZONES = {"psiholog": (0, 412), "judecator-civil": (412, 794), "presedinte": (794, 1184), "procuror": (1184, 1596), "membru-tacut": (1596, 2048)}
H = 1152
MOVED = 22  # diferență față de fotografie (0-255) care înseamnă om în mișcare
FEATHER = 10


def read(path):
    cap, frames = cv2.VideoCapture(str(path)), []
    fps = cap.get(cv2.CAP_PROP_FPS) or 24
    while True:
        ok, frame = cap.read()
        if not ok:
            return frames, fps
        frames.append(frame)


def person_mask(clips, base):
    """Tot ce atinge omul în oricare clip: cea mai mare zonă care se schimbă."""
    soft = cv2.GaussianBlur(base, (0, 0), 1.5).astype(np.float32)
    moved = np.zeros(base.shape[:2], np.uint8)
    for frames in clips.values():
        for f in frames[::2]:
            diff = np.abs(cv2.GaussianBlur(f, (0, 0), 1.5).astype(np.float32) - soft).max(axis=2)
            moved |= (diff > MOVED).astype(np.uint8)
    moved = cv2.morphologyEx(moved, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    joined = cv2.morphologyEx(moved, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (31, 31)))
    _, labels, stats, _ = cv2.connectedComponentsWithStats(joined)
    person = (labels == 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))).astype(np.uint8)
    outline, _ = cv2.findContours(person, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    cv2.drawContours(person, outline, -1, 1, cv2.FILLED)  # fără goluri în interior
    person = cv2.dilate(person, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * FEATHER + 5,) * 2))
    return cv2.GaussianBlur(person.astype(np.float32), (0, 0), FEATHER / 2)


def main(source, assets):
    source, assets = Path(source), Path(assets)
    photo = cv2.imread(str(assets / "comisia-5.webp"))
    out_dir = assets / "loops" / "seat"
    out_dir.mkdir(parents=True, exist_ok=True)
    for member, window in WINDOWS.items():
        left, right = ZONES[member]
        base = photo[:, left:right]
        clips, fps = {}, 24
        for name in VARIANTS:
            frames, fps = read(source / f"{member}-{name}.mp4")
            clips[name] = [cv2.resize(f, (648, H), interpolation=cv2.INTER_AREA)[:, left - window:right - window] for f in frames]
        alpha = person_mask(clips, base)
        xs = np.arange(right - left, dtype=np.float32)
        edge = np.ones_like(xs)  # marginea zonei: se topește în fotografie
        if left > 0:
            edge = np.minimum(edge, xs / FEATHER)
        if right < photo.shape[1]:
            edge = np.minimum(edge, xs[::-1] / FEATHER)
        alpha = (alpha * edge)[..., None]
        for name, frames in clips.items():
            offset = np.median((base.astype(np.float32) - frames[0])[alpha[..., 0] > .99], axis=0)
            encoder = subprocess.Popen(
                ["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{right - left}x{H}", "-r", str(fps), "-i", "-",
                 "-an", "-vf", "scale=out_color_matrix=bt709", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                 "-c:v", "libx264", "-preset", "slow", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                 str(out_dir / f"{member}-{name}.mp4")], stdin=subprocess.PIPE)
            for f in frames:
                encoder.stdin.write(np.clip(base + (f + offset - base) * alpha, 0, 255).astype(np.uint8).tobytes())
            encoder.stdin.close()
            if encoder.wait():
                raise SystemExit("ffmpeg a eșuat")
            print(f"{member}-{name}: culoare {np.round(offset, 1)}, om {100 * float(alpha.mean()):.0f}% din zonă, {len(frames) / fps:.1f}s")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(*sys.argv[1:3])
