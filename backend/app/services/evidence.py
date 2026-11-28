"""Encrypted evidence thumbnails and a thread-safe pub/sub bus for WebSocket clients.

Evidence images are JPEG crops encrypted with the data key and stored in the database
(``stored_files`` kind ``evidence``) so they survive container restarts. Images written to
``DATA_DIR/evidence`` by earlier versions are still readable and deletable.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import uuid
from pathlib import Path
from typing import Any

import numpy as np

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ..config import get_settings
from ..security import decrypt_bytes, encrypt_bytes
from . import blobstore
from ..vision.types import clip_box, encode_jpeg, resize_max_width

log = logging.getLogger("rtvis.evidence")


# ---------------------------------------------------------------- evidence


def _evidence_dir() -> Path:
    return get_settings().subdir("evidence")


def _legacy_path(name: str) -> Path:
    return _evidence_dir() / name


def _store(image: np.ndarray, quality: int, db: Session | None) -> str:
    name = f"{uuid.uuid4().hex}.jpg.enc"
    blobstore.put("evidence", name, encrypt_bytes(encode_jpeg(image, quality)), db=db)
    return name


def save_evidence(
    frame: np.ndarray,
    bbox: tuple[float, float, float, float] | None,
    pad: float = 0.12,
    *,
    db: Session | None = None,
) -> str | None:
    """Crop, downscale, JPEG-encode and encrypt an evidence image. Returns its name.

    Pass the caller's session so the image is committed (or rolled back) with the event.
    """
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
        return _store(image, 82, db)
    except SQLAlchemyError:
        # A failed database write leaves the caller's transaction unusable. Re-raise so the
        # caller rolls back (and retries) instead of carrying on with a dead session.
        raise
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
    db: Session | None = None,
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
        return _store(image, 85, db), relative
    except SQLAlchemyError:
        raise  # see save_evidence
    except Exception:  # pragma: no cover - defensive; evidence is optional
        log.exception("Failed to store context evidence image")
        return None, None


def load_evidence(name: str | None, db: Session | None = None) -> bytes | None:
    """Return the decrypted JPEG, or None when it does not exist (or was pruned)."""
    if not blobstore.valid_name(name):
        return None
    token = blobstore.get("evidence", name, db=db)
    if token is None:
        path = _legacy_path(name)
        if not path.exists():
            return None
        token = path.read_bytes()
    return decrypt_bytes(token)


def delete_evidence(name: str | None, db: Session | None = None) -> bool:
    """Delete an evidence image from the database (and any legacy file). True if found."""
    if not blobstore.valid_name(name):
        return False
    removed = blobstore.remove("evidence", name, db=db)
    try:
        _legacy_path(name).unlink()
        removed = True
    except FileNotFoundError:
        pass
    return removed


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
