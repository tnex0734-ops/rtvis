"""Encrypted evidence thumbnails and a thread-safe pub/sub bus for WebSocket clients."""

from __future__ import annotations

import asyncio
import logging
import threading
import uuid
from pathlib import Path
from typing import Any

import numpy as np

from ..config import get_settings
from ..security import decrypt_bytes, encrypt_bytes
from ..vision.types import clip_box, encode_jpeg, resize_max_width

log = logging.getLogger("rtvis.evidence")


# ---------------------------------------------------------------- evidence


def _evidence_dir() -> Path:
    return get_settings().subdir("evidence")


def save_evidence(frame: np.ndarray, bbox: tuple[float, float, float, float] | None, pad: float = 0.12) -> str | None:
    """Crop, downscale, JPEG-encode and encrypt an evidence image. Returns a relative name."""
    try:
        height, width = frame.shape[:2]
        image = frame
        if bbox is not None:
            x1, y1, x2, y2 = bbox
            pw, ph = (x2 - x1) * pad, (y2 - y1) * pad
            cx1, cy1, cx2, cy2 = clip_box((x1 - pw, y1 - ph, x2 + pw, y2 + ph), width, height)
            if cx2 - cx1 < 4 or cy2 - cy1 < 4:
                return None
            image = frame[cy1:cy2, cx1:cx2]
        image, _ = resize_max_width(image, 360)
        name = f"{uuid.uuid4().hex}.jpg.enc"
        (_evidence_dir() / name).write_bytes(encrypt_bytes(encode_jpeg(image, 82)))
        return name
    except Exception:  # pragma: no cover - defensive; evidence is optional
        log.exception("Failed to store evidence image")
        return None


def save_context_evidence(
    frame: np.ndarray,
    bbox: tuple[float, float, float, float],
    *,
    context: float = 1.5,
    min_side: int = 220,
    max_width: int = 520,
) -> tuple[str | None, list[float] | None]:
    """Store an unmodified crop around a small object with surrounding context.

    Weapon-class objects are often small, so a tight crop would be unreadable. The crop
    extends ``context`` box sizes around the object (at least ``min_side`` pixels). The
    pixels are not annotated; instead the object's box is returned relative to the crop
    (0-1) so the interface can outline it without altering the evidence image.
    """
    try:
        height, width = frame.shape[:2]
        x1, y1, x2, y2 = bbox
        bw, bh = max(1.0, x2 - x1), max(1.0, y2 - y1)
        cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
        half_w = max(bw * (0.5 + context), min_side / 2)
        half_h = max(bh * (0.5 + context), min_side / 2)
        cx1, cy1, cx2, cy2 = clip_box((cx - half_w, cy - half_h, cx + half_w, cy + half_h), width, height)
        if cx2 - cx1 < 8 or cy2 - cy1 < 8:
            return None, None
        crop = frame[cy1:cy2, cx1:cx2]
        crop_w, crop_h = float(cx2 - cx1), float(cy2 - cy1)
        relative = [
            round(max(0.0, (x1 - cx1) / crop_w), 4),
            round(max(0.0, (y1 - cy1) / crop_h), 4),
            round(min(1.0, (x2 - cx1) / crop_w), 4),
            round(min(1.0, (y2 - cy1) / crop_h), 4),
        ]
        image, _ = resize_max_width(crop, max_width)
        name = f"{uuid.uuid4().hex}.jpg.enc"
        (_evidence_dir() / name).write_bytes(encrypt_bytes(encode_jpeg(image, 85)))
        return name, relative
    except Exception:  # pragma: no cover - defensive; evidence is optional
        log.exception("Failed to store context evidence image")
        return None, None


def load_evidence(name: str) -> bytes | None:
    if not name or "/" in name or "\\" in name or ".." in name:
        return None
    path = _evidence_dir() / name
    if not path.exists():
        return None
    return decrypt_bytes(path.read_bytes())


def delete_evidence(name: str | None) -> bool:
    if not name or "/" in name or "\\" in name or ".." in name:
        return False
    path = _evidence_dir() / name
    try:
        path.unlink()
        return True
    except FileNotFoundError:
        return False


# ---------------------------------------------------------------- event bus


class EventBus:
    def __init__(self) -> None:
        self._loop: asyncio.AbstractEventLoop | None = None
        self._subscribers: set[asyncio.Queue] = set()
        self._lock = threading.Lock()

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def subscribe(self) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=500)
        with self._lock:
            self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        with self._lock:
            self._subscribers.discard(queue)

    @property
    def subscriber_count(self) -> int:
        return len(self._subscribers)

    def publish(self, message: dict[str, Any]) -> None:
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        try:
            loop.call_soon_threadsafe(self._fanout, message)
        except RuntimeError:  # loop shutting down
            pass

    def _fanout(self, message: dict[str, Any]) -> None:
        with self._lock:
            subscribers = list(self._subscribers)
        for queue in subscribers:
            if queue.full():
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                queue.put_nowait(message)
            except asyncio.QueueFull:
                pass


BUS = EventBus()
