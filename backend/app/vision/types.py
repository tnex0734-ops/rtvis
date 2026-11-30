"""Shared vision data structures and frame preprocessing utilities."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
import threading

import cv2
import numpy as np

# Serialise PyTorch CPU inference across worker threads so Windows OpenMP pools do not contend.
_CPU_INFERENCE_LOCK = threading.Lock()


@contextmanager
def cpu_inference_context(device: str):
    """Acquire shared CPU inference lock only when running on CPU."""
    if str(device).lower() == "cpu":
        with _CPU_INFERENCE_LOCK:
            yield
    else:
        yield


@dataclass
class Detection:
    """One detector output for a frame. ``track_id`` is the raw tracker ID (camera-local)."""

    class_name: str
    confidence: float
    bbox: tuple[float, float, float, float]  # x1, y1, x2, y2 in frame pixels
    track_id: int | None = None


@dataclass
class FaceObservation:
    """Result of analysing one person crop. All numbers are actual model outputs."""

    found: bool
    embedding: np.ndarray | None = None
    det_score: float | None = None
    face_width: int | None = None
    face_bbox: tuple[float, float, float, float] | None = None  # in full-frame pixels
    brightness: float | None = None
    enhanced: bool = False
    reason: str | None = None


@dataclass
class MatchResult:
    """Outcome of comparing an embedding to the authorized registry."""

    matched: bool
    person_id: str | None
    full_name: str | None
    roll_number: str | None
    similarity: float | None
    threshold: float
    model_name: str
    result: str  # matched | unknown | no_templates


@dataclass
class FrameAnalysis:
    detections: list[Detection]
    faces: dict[int, tuple[FaceObservation, MatchResult | None]] = field(default_factory=dict)
    inference_ms: float = 0.0


def mean_luminance(image: np.ndarray) -> float:
    if image.size == 0:
        return 0.0
    gray = image if image.ndim == 2 else cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    return float(gray.mean())


def sharpness(image: np.ndarray) -> float:
    if image.size == 0:
        return 0.0
    gray = image if image.ndim == 2 else cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def enhance_low_light(image: np.ndarray) -> np.ndarray:
    """CLAHE on the LAB lightness channel followed by a mild gamma lift."""
    lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)
    lightness, a, b = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8))
    lightness = clahe.apply(lightness)
    enhanced = cv2.cvtColor(cv2.merge((lightness, a, b)), cv2.COLOR_LAB2BGR)
    gamma = 0.7
    table = np.array([((i / 255.0) ** gamma) * 255 for i in range(256)], dtype=np.uint8)
    return cv2.LUT(enhanced, table)


def resize_max_width(frame: np.ndarray, max_width: int) -> tuple[np.ndarray, float]:
    height, width = frame.shape[:2]
    if width <= max_width:
        return frame, 1.0
    scale = max_width / float(width)
    resized = cv2.resize(frame, (max_width, int(round(height * scale))), interpolation=cv2.INTER_AREA)
    return resized, scale


def clip_box(box: tuple[float, float, float, float], width: int, height: int) -> tuple[int, int, int, int]:
    x1, y1, x2, y2 = box
    return (
        int(max(0, min(width - 1, x1))),
        int(max(0, min(height - 1, y1))),
        int(max(0, min(width, x2))),
        int(max(0, min(height, y2))),
    )


def person_head_crop(frame: np.ndarray, box: tuple[float, float, float, float]) -> tuple[np.ndarray, tuple[int, int]]:
    """Crop the upper part of a person box (padded) where a face is expected."""
    height, width = frame.shape[:2]
    x1, y1, x2, y2 = box
    bw, bh = x2 - x1, y2 - y1
    pad_x = bw * 0.15
    crop_box = clip_box((x1 - pad_x, y1 - bh * 0.08, x2 + pad_x, y1 + max(bh * 0.6, bw * 1.1)), width, height)
    cx1, cy1, cx2, cy2 = crop_box
    return frame[cy1:cy2, cx1:cx2], (cx1, cy1)


def encode_jpeg(image: np.ndarray, quality: int = 80) -> bytes:
    ok, buffer = cv2.imencode(".jpg", image, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        raise ValueError("JPEG encoding failed")
    return buffer.tobytes()


def decode_image(data: bytes) -> np.ndarray | None:
    array = np.frombuffer(data, dtype=np.uint8)
    if array.size == 0:
        return None
    return cv2.imdecode(array, cv2.IMREAD_COLOR)
