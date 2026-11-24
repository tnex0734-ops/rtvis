"""Build a reproducible test video from the synthetic (AI-generated, fictional) images.

The video exercises the *real* pipeline end to end:
  1. Person A (alternate photo, NOT the enrollment image) walks across the frame
  2. Person B (alternate photo) crosses in the opposite direction
  3. Person C (never enrolled) crosses  -> must be reported as Unknown
  4. Person A again under simulated low light (dark + sensor noise)
  5. CCTV corridor scene with a backpack, laptop and phone (object detection)

Usage:  python scripts/make_sample_video.py [output.mp4]
"""

from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
SYN = ROOT / "data" / "samples" / "synthetic"
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data" / "samples" / "video" / "synthetic_walkthrough.mp4"
W, H, FPS = 1280, 720, 15
rng = np.random.default_rng(7)


def load(name: str) -> np.ndarray:
    for ext in (".jpg", ".png"):
        path = SYN / f"{name}{ext}"
        if path.exists():
            image = cv2.imread(str(path))
            if image is not None:
                return image
    raise SystemExit(f"Missing sample image {name}")


corridor = load("synthetic_corridor")
background = cv2.GaussianBlur(cv2.resize(corridor, (W, H)), (0, 0), 9)
background = (background * 0.85).astype(np.uint8)


def cutout(image: np.ndarray, height: int) -> np.ndarray:
    scale = height / image.shape[0]
    return cv2.resize(image, (int(image.shape[1] * scale), height), interpolation=cv2.INTER_AREA)


def walk(portrait: np.ndarray, seconds: float, left_to_right: bool, height: int = 560) -> list[np.ndarray]:
    sprite = cutout(portrait, height)
    sh, sw = sprite.shape[:2]
    # Soft elliptical mask so the portrait blends into the background like a figure.
    mask = np.zeros((sh, sw), np.float32)
    cv2.ellipse(mask, (sw // 2, sh // 2 + sh // 10), (int(sw * 0.48), int(sh * 0.62)), 0, 0, 360, 1.0, -1)
    mask = cv2.GaussianBlur(mask, (0, 0), 25)[..., None]
    frames = []
    count = int(seconds * FPS)
    start, end = (-sw // 3, W - sw * 2 // 3) if left_to_right else (W - sw * 2 // 3, -sw // 3)
    for i in range(count):
        t = i / max(1, count - 1)
        x = int(start + (end - start) * t)
        y = H - sh - 8 + int(6 * np.sin(i / 2.5))  # gentle gait bob, kept inside the frame
        frame = background.copy()
        x0, x1 = max(0, x), min(W, x + sw)
        if x1 > x0:
            region = frame[y : y + sh, x0:x1].astype(np.float32)
            sp = sprite[:, x0 - x : x1 - x].astype(np.float32)
            m = mask[:, x0 - x : x1 - x]
            frame[y : y + sh, x0:x1] = (region * (1 - m) + sp * m).astype(np.uint8)
        frames.append(frame)
    return frames


def low_light(frame: np.ndarray) -> np.ndarray:
    dark = ((frame.astype(np.float32) / 255.0) ** 1.9) * 255 * 0.32
    noise = rng.normal(0, 5.0, frame.shape)
    return np.clip(dark + noise, 0, 255).astype(np.uint8)


def idle(seconds: float) -> list[np.ndarray]:
    return [background.copy() for _ in range(int(seconds * FPS))]


def corridor_scene(seconds: float) -> list[np.ndarray]:
    frames = []
    count = int(seconds * FPS)
    base = cv2.resize(corridor, (W, H))
    for i in range(count):
        zoom = 1.0 + 0.12 * i / count
        M = cv2.getRotationMatrix2D((W * 0.55, H * 0.55), 0, zoom)
        frames.append(cv2.warpAffine(base, M, (W, H), borderMode=cv2.BORDER_REFLECT))
    return frames


def label(frames: list[np.ndarray], text: str) -> list[np.ndarray]:
    for frame in frames:
        cv2.rectangle(frame, (0, 0), (W, 34), (20, 20, 20), -1)
        cv2.putText(frame, f"SYNTHETIC TEST VIDEO - {text}", (14, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.62, (200, 240, 140), 1, cv2.LINE_AA)
    return frames


segments = [
    label(idle(1.5), "empty scene"),
    label(walk(load("synthetic_person_a_alt"), 6, True), "fictional person A"),
    label(idle(4), "empty scene"),
    label(walk(load("synthetic_person_b_alt"), 6, False), "fictional person B"),
    label(idle(4), "empty scene"),
    label(walk(load("synthetic_person_c"), 6, True), "fictional person C (not enrolled)"),
    label(idle(4), "empty scene"),
    label([low_light(f) for f in walk(load("synthetic_person_a_alt"), 6, False)], "person A, simulated low light"),
    label(idle(4), "empty scene"),
    label(corridor_scene(7), "corridor with objects"),
]

OUT.parent.mkdir(parents=True, exist_ok=True)
writer = cv2.VideoWriter(str(OUT), cv2.VideoWriter_fourcc(*"mp4v"), FPS, (W, H))
total = 0
for segment in segments:
    for frame in segment:
        writer.write(frame)
        total += 1
writer.release()
print(f"Wrote {OUT} ({total} frames, {total / FPS:.1f}s at {FPS} fps)")
