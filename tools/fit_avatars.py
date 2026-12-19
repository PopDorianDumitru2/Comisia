"""Așază fețele live (Anam) pe scaunele din fotografia comisiei.

Pentru fiecare membru: cadrul avatarului (landscape) e potrivit după trăsăturile
feței peste același om din comisia-5.webp, iar fundalul lui e tăiat cu o mască
moale, ca în spate să rămână sala. Scrie măștile și frontend/avatar-fit.js.

  pip install opencv-python-headless numpy mediapipe
  python tools/fit_avatars.py <dosar cu {membru}.webp> frontend <dosar modele> [previzualizare.png]
"""
import json
import sys
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import BaseOptions, vision

SEATS = ["psiholog", "judecator-civil", "presedinte", "procuror", "profesor"]
CHAIR_TOP = 568  # marginea de sus a spătarelor, în fotografie
RIGID = [33, 133, 362, 263, 168, 6, 4, 2, 10, 152, 234, 454, 127, 356, 61, 291]


def main(avatars, frontend, models, preview=None):
    avatars, frontend, models = Path(avatars), Path(frontend), Path(models)
    photo = cv2.imread(str(frontend / "public/assets/comisia-5.webp"))
    marks = vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
        base_options=BaseOptions(model_asset_buffer=(models / "face_landmarker.task").read_bytes()), min_face_detection_confidence=.2))
    segment = vision.ImageSegmenter.create_from_options(vision.ImageSegmenterOptions(
        base_options=BaseOptions(model_asset_buffer=(models / "selfie_multiclass_256x256.tflite").read_bytes()), output_confidence_masks=True))

    def image(bgr):
        return mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB).copy())

    def face(bgr, up=1.0):
        big = cv2.resize(bgr, None, fx=up, fy=up, interpolation=cv2.INTER_CUBIC)
        found = marks.detect(image(big)).face_landmarks
        if not found:
            raise SystemExit("față negăsită")
        return np.float32([[p.x * bgr.shape[1], p.y * bgr.shape[0]] for p in found[0]])

    seat_w, seat_h = photo.shape[1] / 5, photo.shape[0]
    fits, shown = {}, photo.astype(np.float32).copy()
    out = frontend / "public/assets/masks"
    out.mkdir(parents=True, exist_ok=True)
    for i, member in enumerate(SEATS):
        frame = cv2.imread(str(avatars / f"{member}.webp"))
        h, w = frame.shape[:2]
        x0 = int(i * seat_w)
        crop = photo[400:820, x0:x0 + int(seat_w)]
        a = face(frame)
        b = face(crop, 2.5) + [x0, 400]
        pa, pb = a[RIGID], b[RIGID]
        ca, cb = pa.mean(0), pb.mean(0)
        scale = float(((pa - ca) * (pb - cb)).sum() / ((pa - ca) ** 2).sum())
        tx, ty = cb - scale * ca
        # mască: omul fără fundal, stinsă spre piept, unde rămâne haina din fotografie
        conf = segment.segment(image(frame)).confidence_masks
        person = cv2.resize(1 - conf[0].numpy_view().squeeze(), (w, h), interpolation=cv2.INTER_CUBIC)
        person = cv2.GaussianBlur(np.clip((person - .35) / .5, 0, 1), (0, 0), 5)
        chin, brow = a[152][1], a[10][1]
        face_h = chin - brow
        ys = np.arange(h)[:, None]
        down = np.clip((chin + .95 * face_h - ys) / (.65 * face_h), 0, 1)
        bottom = np.clip((h - 4 - ys) / 60, 0, 1)
        # capul tăiat sus în cadru: restul părului vine din fotografie
        if person[4].max() > .5:
            bottom = np.minimum(bottom, np.clip((ys - 4) / 90, 0, 1))
        fw = a[454][0] - a[234][0]
        xs = np.arange(w)[None, :]
        cx = (a[454][0] + a[234][0]) / 2
        sides = np.clip((1.45 * fw - np.abs(xs - cx)) / (.45 * fw), 0, 1)
        alpha = person * np.minimum(np.minimum(down, bottom), sides)
        alpha = alpha * alpha * (3 - 2 * alpha)
        # peretele și scaunul din spatele capului: capul live se mai mișcă, iar
        # cel din fotografie nu trebuie să se vadă pe lângă el
        tile_x0 = max(0, x0 - 60)
        tile = photo[300:1000, tile_x0:x0 + int(seat_w) + 60]
        body = 1 - segment.segment(image(tile)).confidence_masks[0].numpy_view().squeeze()
        body = cv2.resize(body, (tile.shape[1], tile.shape[0]))
        jaw, top, mid = b[152][1] - 300, b[10][1] - 300, b[:, 0].mean() - tile_x0
        half = (b[454][0] - b[234][0]) * 1.15
        yy, xx = np.mgrid[:tile.shape[0], :tile.shape[1]]
        # sub gură, doar gâtul: umerii rămân cei din fotografie
        mouth = b[13][1] - 300
        reach = np.where(yy < mouth, half, half * .55)
        head = ((body > .2) & (yy < jaw + 6) & (np.abs(xx - mid) < reach)).astype(np.uint8)
        head = cv2.dilate(head, np.ones((29, 29), np.uint8))
        # Sus, fundalul e vertical (lemn, stâlp, jaluzele): îl oglindim în jos din
        # ce e deasupra capului. La nivelul scaunului, îl oglindim din lateral.
        rows, cols = head.shape
        above, beside = tile.copy(), tile.copy()
        for x in np.flatnonzero(head.any(0)):
            first = int(np.argmax(head[:, x]))
            ys_ = np.arange(first, rows)
            above[ys_, x] = tile[np.clip(2 * first - ys_ - 1, 0, rows - 1), x]
        for y in np.flatnonzero(head.any(1)):
            inside = np.flatnonzero(head[y])
            l, r = inside[0], inside[-1]
            m = int(np.clip(mid, l, r))
            # doar câțiva pixeli de lângă cap, repetați: spătar sau perete, nu și
            # ce se află mai departe (steagul, ghiveciul)
            beside[y, l:m] = tile[y, max(0, l - 8):max(1, l)].mean(0)
            beside[y, m:r + 1] = tile[y, min(cols - 1, r + 1):r + 9].mean(0)
        beside = cv2.blur(beside, (9, 5)) if not head.any() else np.where(head[..., None] > 0, cv2.blur(beside, (9, 5)), tile)
        low = np.clip((np.arange(rows) - (CHAIR_TOP - 300) + 5) / 10, 0, 1)[:, None, None]
        filled = (above * (1 - low) + beside * low).astype(np.uint8)
        soft = cv2.GaussianBlur(cv2.dilate(head, np.ones((5, 5), np.uint8)).astype(np.float32), (0, 0), 3)
        soft = soft * np.clip((jaw + 4 - yy) / 24, 0, 1)
        if person[4].max() > .5:  # creștetul vine din fotografie: nu îl acoperim
            soft[:] = 0
        plate = np.zeros((int(seat_h), int(seat_w), 4), np.uint8)
        left = x0 - tile_x0
        cut = np.dstack([filled, (soft * 255).astype(np.uint8)])[:, left:left + int(seat_w)]
        plate[300:1000, :cut.shape[1]] = cut
        cv2.imwrite(str(out / f"{member}-fundal.webp"), plate, [cv2.IMWRITE_WEBP_QUALITY, 88])
        fade = np.broadcast_to(np.minimum(np.minimum(down, bottom), sides), (h, w))
        fade = fade * fade * (3 - 2 * fade)
        cv2.imwrite(str(out / f"{member}-margini.webp"), np.dstack([np.full((h, w, 3), 255, np.uint8), (fade * 255).astype(np.uint8)]), [cv2.IMWRITE_WEBP_QUALITY, 80])
        M = np.float32([[scale, 0, tx], [0, scale, ty]])
        size = (photo.shape[1], photo.shape[0])
        warped = cv2.warpAffine(frame, M, size, flags=cv2.INTER_AREA).astype(np.float32)
        wa = cv2.warpAffine(alpha.astype(np.float32), M, size, flags=cv2.INTER_AREA)
        # culoare: aceeași lumină pe față ca în fotografie
        hull = np.zeros(photo.shape[:2], np.uint8)
        cv2.fillConvexPoly(hull, cv2.convexHull(b.astype(np.int32)), 1)
        m = hull > 0
        gain = []
        for c in range(3):
            p, q = photo[..., c][m].astype(float), warped[..., c][m]
            g = float(np.clip(p.mean() / max(q.mean(), 1), .85, 1.2))  # fără decalaj: negrul rămâne negru
            gain.append(round(g, 3))
            warped[..., c] = np.clip(warped[..., c] * g, 0, 255)
        shown = shown * (1 - wa[..., None]) + warped * wa[..., None]
        cv2.imwrite(str(out / f"{member}.webp"), np.dstack([np.full((h, w, 3), 255, np.uint8), (alpha * 255).astype(np.uint8)]), [cv2.IMWRITE_WEBP_QUALITY, 80])
        err = float(np.abs(scale * pa + [tx, ty] - pb).mean())
        fits[member] = {"x": round(float(tx - i * seat_w) / seat_w, 4), "y": round(float(ty) / seat_h, 4), "w": round(scale * w / seat_w, 4),
                        "ratio": round(w / h, 4), "color": [gain[2], gain[1], gain[0]]}
        print(member, f"{w}x{h} scale {scale:.3f} eroare {err:.1f}px", fits[member])
    (frontend / "avatar-fit.js").write_text(
        "// Generat de tools/fit_avatars.py: locul feței live pe scaun (fracțiuni din\n"
        "// felia scaunului) și câștigul de culoare pe R, G, B.\n"
        "export const AVATAR_FIT = " + json.dumps(fits, indent=2) + ";\n", encoding="utf-8", newline="\n")
    if preview:
        cv2.imwrite(preview, np.vstack([photo[380:1000], shown[380:1000].astype(np.uint8)]))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(*sys.argv[1:])
