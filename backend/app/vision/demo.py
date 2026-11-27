"""Procedural synthetic footage and scripted detections for DEMO mode.

Nothing produced here is model output. Frames are drawn programmatically and carry a
permanent "DEMO DATA" watermark; the detections and similarity values are deterministic
script values so the rest of the pipeline (tracking, sightings, search, reports) can be
exercised without a camera, GPU or enrolled faces. Every resulting record is stored with
``source_mode = 'demo'``.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from datetime import datetime, timezone

import cv2
import numpy as np

from .types import Detection

DEMO_MODEL_NAME = "demo-script (not a model)"
FRAME_W, FRAME_H = 960, 540
PALETTE: list[tuple[int, int, int]] = [(150, 110, 70), (70, 120, 160), (90, 150, 110), (140, 90, 140), (120, 120, 120)]


@dataclass
class Actor:
    uid: int
    start: float
    duration: float
    path: tuple[tuple[float, float], tuple[float, float]]
    roll_number: str | None
    similarity: float
    carry: str | None
    color: tuple[int, int, int]
    scale: float


class DemoScene:
    """A looping corridor with scripted synthetic actors.

    Once per cycle a drawn prop (a knife, or a handgun on alternate cycles) lies on a bench
    for a few seconds, labelled "DEMO PROP". Its box is published in ``weapon_truth`` so the
    weapon-alert pipeline can be exercised without a model. It is never attributed to an actor.
    """

    CYCLE_SECONDS = 48.0
    PROP_WINDOW = (6.0, 15.0)  # seconds within each cycle during which the prop is drawn

    def __init__(self, camera_code: str, roll_numbers: list[str], seed: int | None = None) -> None:
        self.camera_code = camera_code
        self.roll_numbers = roll_numbers or []
        self.seed = seed if seed is not None else sum(ord(c) for c in camera_code)
        self._background = self._draw_background()
        self._cycle_cache: dict[int, list[Actor]] = {}
        self.weapon_truth: list[Detection] = []

    # ------------------------------------------------------------ script

    def _actors_for_cycle(self, cycle: int) -> list[Actor]:
        if cycle in self._cycle_cache:
            return self._cycle_cache[cycle]
        rng = random.Random(self.seed * 1000 + cycle)
        actors: list[Actor] = []
        t = 0.5
        index = 0
        while t < self.CYCLE_SECONDS - 4:
            known = self.roll_numbers and rng.random() < 0.65
            roll = rng.choice(self.roll_numbers) if known else None
            similarity = round(rng.uniform(0.58, 0.86), 3) if roll else round(rng.uniform(0.12, 0.34), 3)
            direction = rng.choice(["lr", "rl", "approach"])
            if direction == "lr":
                path = ((-0.08, rng.uniform(0.55, 0.75)), (1.08, rng.uniform(0.55, 0.75)))
            elif direction == "rl":
                path = ((1.08, rng.uniform(0.55, 0.75)), (-0.08, rng.uniform(0.55, 0.75)))
            else:
                x = rng.uniform(0.3, 0.7)
                path = ((x, 0.42), (x + rng.uniform(-0.15, 0.15), 1.25))
            actors.append(
                Actor(
                    uid=cycle * 100 + index + 1,
                    start=t,
                    duration=rng.uniform(9.0, 14.0),
                    path=path,
                    roll_number=roll,
                    similarity=similarity,
                    carry=rng.choice([None, None, "laptop", "backpack", "cell phone"]),
                    color=rng.choice(PALETTE),
                    scale=rng.uniform(0.85, 1.1),
                )
            )
            index += 1
            t += rng.uniform(3.5, 7.0)
        self._dedupe_identities(actors)
        self._cycle_cache = {cycle: actors}
        return actors

    def _dedupe_identities(self, actors: list[Actor]) -> None:
        """One person cannot be in two places at once: if an actor's scripted identity is already
        on screen (overlapping time window), give it a free identity, or Unknown if none is free.
        Runs after the random script is drawn so the deterministic sequence is unchanged."""
        for i, actor in enumerate(actors):
            if actor.roll_number is None:
                continue
            end = actor.start + actor.duration
            busy = {
                other.roll_number
                for other in actors[:i]
                if other.roll_number and other.start < end and actor.start < other.start + other.duration
            }
            if actor.roll_number not in busy:
                continue
            free = [r for r in self.roll_numbers if r not in busy]
            if free:
                actor.roll_number = free[actor.uid % len(free)]
            else:
                actor.roll_number = None
                actor.similarity = round(0.12 + (actor.uid % 23) / 100, 3)

    def render(self, elapsed: float) -> tuple[np.ndarray, list[Detection], dict[int, tuple[str | None, float]]]:
        cycle = int(elapsed // self.CYCLE_SECONDS)
        local_t = elapsed - cycle * self.CYCLE_SECONDS
        frame = self._background.copy()
        detections: list[Detection] = []
        identities: dict[int, tuple[str | None, float]] = {}
        visible: list[tuple[float, Actor, float, float, float]] = []
        for actor in self._actors_for_cycle(cycle):
            progress = (local_t - actor.start) / actor.duration
            if not 0.0 <= progress <= 1.0:
                continue
            (x0, y0), (x1, y1) = actor.path
            x = x0 + (x1 - x0) * progress
            y = y0 + (y1 - y0) * progress
            depth = 0.55 + 0.75 * max(0.0, min(1.0, (y - 0.4) / 0.8))
            visible.append((y, actor, x, y, depth * actor.scale))
        for _, actor, x, y, size in sorted(visible, key=lambda v: v[0]):
            box = self._draw_actor(frame, actor, x, y, size, local_t)
            if box is None:
                continue
            bx1, by1, bx2, by2 = box
            wobble = 0.03 * math.sin(local_t * 1.7 + actor.uid)
            detections.append(Detection("person", round(0.86 + wobble, 3), box, actor.uid))
            identities[actor.uid] = (actor.roll_number, actor.similarity)
            if actor.carry:
                obj_box = self._draw_carry(frame, actor.carry, box)
                if obj_box:
                    detections.append(
                        Detection(actor.carry, round(0.71 + wobble, 3), obj_box, actor.uid * 10 + 7)
                    )
        self.weapon_truth = self._draw_prop(frame, cycle, local_t)
        self._watermark(frame)
        return frame, detections, identities

    def _draw_prop(self, frame, cycle: int, local_t: float) -> list[Detection]:
        """Draw the scripted prop on a bench and return its scripted (not model) detection."""
        start, end = self.PROP_WINDOW
        if not start <= local_t <= end:
            return []
        bench_y = int(FRAME_H * 0.47)
        bx1, bx2 = int(FRAME_W * 0.74), int(FRAME_W * 0.93)
        cv2.rectangle(frame, (bx1, bench_y), (bx2, bench_y + 14), (64, 84, 104), -1)
        cv2.rectangle(frame, (bx1 + 6, bench_y + 14), (bx1 + 14, bench_y + 46), (52, 66, 80), -1)
        cv2.rectangle(frame, (bx2 - 14, bench_y + 14), (bx2 - 6, bench_y + 46), (52, 66, 80), -1)
        kind = "knife" if cycle % 2 == 0 else "handgun"
        px, py = int(FRAME_W * 0.80), bench_y - 2
        if kind == "knife":
            blade = np.array([[px, py - 10], [px + 58, py - 6], [px + 70, py - 2], [px, py - 2]], dtype=np.int32)
            cv2.fillPoly(frame, [blade], (205, 208, 212), cv2.LINE_AA)
            cv2.rectangle(frame, (px - 34, py - 11), (px, py - 1), (30, 48, 80), -1)
            box = (float(px - 36), float(py - 14), float(px + 72), float(py + 1))
        else:
            cv2.rectangle(frame, (px, py - 22), (px + 58, py - 10), (38, 38, 42), -1)
            grip = np.array([[px + 4, py - 12], [px + 20, py - 12], [px + 14, py + 2], [px - 2, py + 2]], dtype=np.int32)
            cv2.fillPoly(frame, [grip], (30, 30, 34), cv2.LINE_AA)
            cv2.rectangle(frame, (px + 20, py - 10), (px + 28, py - 4), (60, 60, 64), 1)
            box = (float(px - 4), float(py - 25), float(px + 61), float(py + 4))
        cv2.putText(frame, "DEMO PROP", (px - 30, py + 22), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (80, 200, 255), 1, cv2.LINE_AA)
        progress = (local_t - start) / (end - start)
        confidence = round(0.58 + 0.2 * math.sin(progress * math.pi), 3)
        return [Detection(kind, confidence, box)]

    # ------------------------------------------------------------ drawing

    def _draw_background(self) -> np.ndarray:
        frame = np.zeros((FRAME_H, FRAME_W, 3), dtype=np.uint8)
        for row in range(FRAME_H):
            shade = int(28 + 30 * (row / FRAME_H))
            frame[row, :] = (shade + 6, shade + 3, shade)
        horizon = int(FRAME_H * 0.38)
        cv2.rectangle(frame, (0, 0), (FRAME_W, horizon), (46, 44, 40), -1)
        vanishing = (FRAME_W // 2, horizon - 40)
        for i in range(-8, 9):
            cv2.line(frame, vanishing, (FRAME_W // 2 + i * 160, FRAME_H), (60, 58, 52), 1, cv2.LINE_AA)
        for i in range(1, 9):
            y = horizon + int((FRAME_H - horizon) * (i / 8) ** 1.6)
            cv2.line(frame, (0, y), (FRAME_W, y), (58, 56, 50), 1, cv2.LINE_AA)
        for i, x in enumerate(range(40, FRAME_W, 180)):
            cv2.rectangle(frame, (x, 50), (x + 110, horizon - 30), (70, 68, 60), 2)
            cv2.putText(frame, f"ROOM {101 + i}", (x + 12, 80), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (120, 118, 110), 1, cv2.LINE_AA)
        return frame

    def _draw_actor(self, frame, actor: Actor, x: float, y: float, size: float, t: float):
        height = int(230 * size)
        width = int(80 * size)
        cx = int(x * FRAME_W)
        foot = int(y * FRAME_H * 0.78 + 90)
        top = foot - height
        if cx + width < 0 or cx - width > FRAME_W:
            return None
        stride = int(6 * size * math.sin(t * 6 + actor.uid))
        body = (actor.color[0], actor.color[1], actor.color[2])
        cv2.line(frame, (cx - width // 5, foot - height // 3), (cx - width // 5 + stride, foot), (40, 40, 48), max(3, width // 6))
        cv2.line(frame, (cx + width // 5, foot - height // 3), (cx + width // 5 - stride, foot), (40, 40, 48), max(3, width // 6))
        cv2.rectangle(frame, (cx - width // 2, top + height // 5), (cx + width // 2, foot - height // 3), body, -1)
        head_r = max(8, int(width * 0.32))
        cv2.circle(frame, (cx, top + head_r), head_r, (130, 160, 196), -1, cv2.LINE_AA)
        cv2.ellipse(frame, (cx, top + head_r - head_r // 3), (head_r, head_r // 2), 0, 180, 360, (40, 40, 50), -1)
        x1 = max(0, cx - width // 2 - 6)
        x2 = min(FRAME_W - 1, cx + width // 2 + 6)
        y1 = max(0, top - 4)
        y2 = min(FRAME_H - 1, foot + 4)
        if x2 - x1 < 12 or y2 - y1 < 30:
            return None
        return (float(x1), float(y1), float(x2), float(y2))

    def _draw_carry(self, frame, carry: str, box) -> tuple[float, float, float, float] | None:
        x1, y1, x2, y2 = (int(v) for v in box)
        w, h = x2 - x1, y2 - y1
        if carry == "laptop":
            ox1, oy1, ox2, oy2 = x2 - w // 6, y1 + h // 2, x2 + w // 2, y1 + h // 2 + h // 8
            cv2.rectangle(frame, (ox1, oy1), (ox2, oy2), (180, 180, 186), -1)
        elif carry == "backpack":
            ox1, oy1, ox2, oy2 = x1 - w // 5, y1 + h // 5, x1 + w // 4, y1 + h // 2
            cv2.rectangle(frame, (ox1, oy1), (ox2, oy2), (30, 30, 34), -1)
            cv2.rectangle(frame, (ox1, oy1), (ox2, oy2), (90, 90, 96), 1)
        else:
            ox1, oy1, ox2, oy2 = x2 - w // 8, y1 + int(h * 0.45), x2 + w // 10, y1 + int(h * 0.52)
            cv2.rectangle(frame, (ox1, oy1), (ox2, oy2), (20, 20, 20), -1)
        ox1, ox2 = max(0, ox1), min(FRAME_W - 1, ox2)
        oy1, oy2 = max(0, oy1), min(FRAME_H - 1, oy2)
        if ox2 - ox1 < 4 or oy2 - oy1 < 4:
            return None
        return (float(ox1), float(oy1), float(ox2), float(oy2))

    def _watermark(self, frame) -> None:
        overlay = frame.copy()
        cv2.rectangle(overlay, (0, 0), (FRAME_W, 34), (0, 0, 0), -1)
        cv2.addWeighted(overlay, 0.55, frame, 0.45, 0, frame)
        cv2.putText(
            frame,
            f"DEMO DATA - SYNTHETIC FOOTAGE - {self.camera_code}",
            (12, 23),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.6,
            (80, 200, 255),
            2,
            cv2.LINE_AA,
        )
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        cv2.putText(frame, stamp, (FRAME_W - 250, 23), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (210, 210, 210), 1, cv2.LINE_AA)
