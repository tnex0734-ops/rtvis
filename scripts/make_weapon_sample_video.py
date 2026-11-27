"""Build ``data/samples/video/weapon_photo_sample.mp4`` from the attributed Open Images photos.

The clip is a slow pan/zoom over three CC BY 2.0 photographs (knife, handgun, a negative
example with no weapon) so the Analyze page can be tried end to end with the *real* weapon
model. Each segment carries an on-screen credit line. Licence details: data/samples/weapons/ATTRIBUTION.csv.

    backend/.venv/bin/python scripts/make_weapon_sample_video.py
"""
from __future__ import annotations

import csv
import shutil
import subprocess
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
PHOTOS = ROOT / "data" / "samples" / "weapons"
OUT = ROOT / "data" / "samples" / "video" / "weapon_photo_sample.mp4"
W, H, FPS, SECONDS = 1280, 720, 10, 5.0


def fit(image: np.ndarray, scale: float, shift: float) -> np.ndarray:
    """Letterbox the photo into the frame with a gentle zoom (scale) and horizontal pan (shift)."""
    h, w = image.shape[:2]
    base = min(W / w, (H - 60) / h) * scale
    resized = cv2.resize(image, (int(w * base), int(h * base)), interpolation=cv2.INTER_AREA)
    canvas = np.full((H, W, 3), 24, np.uint8)
    rh, rw = resized.shape[:2]
    x = (W - rw) // 2 + int(shift)
    y = (H - 60 - rh) // 2
    sx0, sy0 = max(0, -x), max(0, -y)
    dx0, dy0 = max(0, x), max(0, y)
    cw, ch = min(rw - sx0, W - dx0), min(rh - sy0, H - 60 - dy0)
    canvas[dy0 : dy0 + ch, dx0 : dx0 + cw] = resized[sy0 : sy0 + ch, sx0 : sx0 + cw]
    return canvas


def main() -> None:
    with (PHOTOS / "ATTRIBUTION.csv").open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(str(OUT), cv2.VideoWriter.fourcc(*"mp4v"), FPS, (W, H))
    frames = int(FPS * SECONDS)
    for row in rows:
        photo = cv2.imread(str(PHOTOS / row["file"]))
        if photo is None:
            raise SystemExit(f"missing {row['file']}")
        for index in range(frames):
            t = index / max(1, frames - 1)
            frame = fit(photo, 0.92 + 0.08 * t, -30 + 60 * t)
            cv2.rectangle(frame, (0, H - 60), (W, H), (16, 16, 16), -1)
            credit = f'Sample photo: "{row["title"]}" by {row["author"]} (CC BY 2.0, Open Images V7) - resized'
            cv2.putText(frame, credit, (18, H - 34), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (235, 235, 235), 1, cv2.LINE_AA)
            cv2.putText(
                frame,
                "RTVIS sample clip for testing weapon-class detection. Expected: " + row["expected"],
                (18, H - 12),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                (170, 200, 255),
                1,
                cv2.LINE_AA,
            )
            writer.write(frame)
    writer.release()
    if shutil.which("ffmpeg"):  # H.264 is ~5x smaller than OpenCV's mp4v and plays in browsers
        tmp = OUT.with_name(OUT.stem + ".h264.mp4")
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(OUT), "-c:v", "libx264", "-preset", "slow",
             "-crf", "26", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(tmp)],
            check=True,
        )
        tmp.replace(OUT)
    print(f"wrote {OUT} ({OUT.stat().st_size / 1024:.0f} KB, {len(rows) * frames} frames at {FPS} fps)")


if __name__ == "__main__":
    main()
