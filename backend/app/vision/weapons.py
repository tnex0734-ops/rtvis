"""Weapon-class object detection: class catalogue, detector wrapper and alert confirmation.

What this module does
    It finds objects that *look like* weapon-class objects (knives, firearms, ...) in a frame
    and decides when a detection is stable enough to raise one alert for human review.

What it does not do
    It does not judge intent, does not associate the object with a person and never labels
    anyone. Every alert is advisory and has to be verified by a human reviewer.

Model
    Primary: Ultralytics YOLOv8 pretrained on Open Images V7 (601 classes), restricted at
    inference time to the catalogue below. Fallback: the COCO person/object model, which only
    has ``knife``, ``scissors`` and ``baseball bat`` (no firearm class); coverage is reported.

``WeaponTracker`` is pure logic (no model or database calls) so it can be unit tested with a
controlled clock, in the same way as :mod:`app.vision.tracker`.
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np

from .types import Detection, cpu_inference_context

log = logging.getLogger("rtvis.vision.weapons")

ADVISORY = (
    "Possible weapon-class object detected by AI. This is not a determination about any person; "
    "a human must verify the evidence before any action."
)


@dataclass(frozen=True)
class WeaponClass:
    key: str  # canonical lower-case label used in settings, events and the UI
    label: str
    family: str  # bladed | firearm | generic | tool
    default_enabled: bool
    oiv7_name: str  # display name in the Open Images V7 model
    coco_name: str | None = None  # equivalent class in the COCO fallback model


CATALOGUE: tuple[WeaponClass, ...] = (
    WeaponClass("knife", "Knife", "bladed", True, "Knife", "knife"),
    WeaponClass("kitchen knife", "Kitchen knife", "bladed", True, "Kitchen knife", "knife"),
    WeaponClass("dagger", "Dagger", "bladed", True, "Dagger"),
    WeaponClass("sword", "Sword", "bladed", True, "Sword"),
    WeaponClass("axe", "Axe", "bladed", True, "Axe"),
    WeaponClass("handgun", "Handgun", "firearm", True, "Handgun"),
    WeaponClass("rifle", "Rifle", "firearm", True, "Rifle"),
    WeaponClass("shotgun", "Shotgun", "firearm", True, "Shotgun"),
    WeaponClass("weapon", "Weapon (unspecified)", "generic", True, "Weapon"),
    # Everyday tools and sports equipment: off by default to avoid routine false alarms.
    WeaponClass("baseball bat", "Baseball bat", "tool", False, "Baseball bat", "baseball bat"),
    WeaponClass("scissors", "Scissors", "tool", False, "Scissors", "scissors"),
    WeaponClass("hammer", "Hammer", "tool", False, "Hammer"),
    WeaponClass("chainsaw", "Chainsaw", "tool", False, "Chainsaw"),
    WeaponClass("bow and arrow", "Bow and arrow", "tool", False, "Bow and arrow"),
)
BY_KEY: dict[str, WeaponClass] = {item.key: item for item in CATALOGUE}
DEFAULT_WEAPON_CLASSES: list[str] = [item.key for item in CATALOGUE if item.default_enabled]
ALL_WEAPON_CLASSES: list[str] = [item.key for item in CATALOGUE]

# Official Ultralytics release asset for the primary model (verified on download).
OIV7_WEIGHTS = {
    "yolov8n-oiv7.pt": {
        "url": "https://github.com/ultralytics/assets/releases/download/v8.3.0/yolov8n-oiv7.pt",
        "sha256": "3851dfbf39ed2a076b1f39215cc22dba64eb5646f282bf964703785b0bed6a41",
        "bytes": 7_226_939,
    },
    "yolov8s-oiv7.pt": {
        "url": "https://github.com/ultralytics/assets/releases/download/v8.3.0/yolov8s-oiv7.pt",
        "sha256": "4663086e1b8edbc4202a9ec589b03195ed149ef8aa8beeb4b503e0e35ff1731a",
        "bytes": 22_986_811,
    },
}


def canonical(name: str) -> str:
    return " ".join(str(name).lower().replace("_", " ").split())


def family_of(key: str) -> str:
    item = BY_KEY.get(canonical(key))
    return item.family if item else "generic"


def label_of(key: str) -> str:
    item = BY_KEY.get(canonical(key))
    return item.label if item else key


def catalogue_payload() -> list[dict[str, Any]]:
    return [
        {"key": c.key, "label": c.label, "family": c.family, "default_enabled": c.default_enabled}
        for c in CATALOGUE
    ]


def _frame_dimensions(frame_shape: tuple[int, ...] | None) -> tuple[int, int] | None:
    if frame_shape is None or len(frame_shape) < 2:
        return None
    return int(frame_shape[1]), int(frame_shape[0])


def _clip_bbox(
    bbox: tuple[float, float, float, float], width: int, height: int
) -> tuple[float, float, float, float] | None:
    """Clip a model box to the actual frame and reject degenerate boxes."""
    x1, y1, x2, y2 = bbox
    clipped = (
        max(0.0, min(float(width), float(x1))),
        max(0.0, min(float(height), float(y1))),
        max(0.0, min(float(width), float(x2))),
        max(0.0, min(float(height), float(y2))),
    )
    return clipped if clipped[2] > clipped[0] and clipped[3] > clipped[1] else None


def _inverse_rotate_ccw_box(
    bbox: tuple[float, float, float, float], width: int, height: int
) -> tuple[float, float, float, float]:
    """Map a box from ``np.rot90(frame, 1)`` coordinates back to the source frame."""
    x1, y1, x2, y2 = bbox
    return (float(width) - y2, x1, float(width) - y1, x2)


def _inverse_rotate_180_box(
    bbox: tuple[float, float, float, float], width: int, height: int
) -> tuple[float, float, float, float]:
    """Map a box from a 180-degree rotated frame back to source coordinates."""
    x1, y1, x2, y2 = bbox
    return (float(width) - x2, float(height) - y2, float(width) - x1, float(height) - y1)


def _nms_detections(detections: list[Detection], iou_threshold: float = 0.45) -> list[Detection]:
    """Suppress only overlapping boxes of the same output label, retaining every object."""
    kept: list[Detection] = []
    for detection in sorted(detections, key=lambda item: item.confidence, reverse=True):
        if any(
            detection.class_name == previous.class_name and iou(detection.bbox, previous.bbox) >= iou_threshold
            for previous in kept
        ):
            continue
        kept.append(detection)
    return kept


# --------------------------------------------------------------------------- detector


class WeaponDetector:
    """Ultralytics ``predict`` restricted to the weapon catalogue.

    One instance is shared by all camera workers. Ultralytics model objects are not
    thread-safe, so calls are serialised with a lock; each camera's weapon stage drops stale
    frames instead of queueing them, so a busy model slows alerts down rather than piling up.
    """

    def __init__(
        self,
        weights: Path,
        *,
        imgsz: int = 640,
        device: str = "cpu",
        source: str = "oiv7",
        supplement_weights: Path | None = None,
        supplement_min_conf: float = 0.35,
        supplement_orientation: str = "rotate_180",
    ) -> None:
        from .detector import VisionUnavailable

        try:
            from ultralytics import YOLO
        except Exception as exc:  # pragma: no cover - environment dependent
            raise VisionUnavailable(f"Ultralytics is not installed: {exc}") from exc
        if not weights.exists():
            raise VisionUnavailable(
                f"Weapon model weights not found at {weights}. Run `python -m app.cli download-models`."
            )
        started = time.perf_counter()
        self.model = YOLO(str(weights), task="detect")
        self.load_ms = round((time.perf_counter() - started) * 1000)
        self.model_name = weights.name
        self.source = source
        self.imgsz = imgsz
        self.device = device
        self._lock = threading.Lock()
        names = {int(k): canonical(v) for k, v in dict(self.model.names).items()}
        self.class_count = len(names)
        name_to_id = {v: k for k, v in names.items()}
        # catalogue key -> model class id. A model class serves at most one catalogue key
        # (in the COCO fallback "knife" covers knife; kitchen knife has no separate class).
        self.key_to_id: dict[str, int] = {}
        claimed: set[int] = set()
        for item in CATALOGUE:
            wanted = canonical(item.oiv7_name) if source == "oiv7" else canonical(item.coco_name or "")
            class_id = name_to_id.get(wanted) if wanted else None
            if class_id is not None and class_id not in claimed:
                self.key_to_id[item.key] = class_id
                claimed.add(class_id)
        self.id_to_key = {v: k for k, v in self.key_to_id.items()}
        self.supplement_model_name: str | None = None
        self.supplement_min_conf = supplement_min_conf
        if supplement_orientation not in {"none", "rotate_ccw", "rotate_180"}:
            raise ValueError("supplement_orientation must be 'none', 'rotate_ccw' or 'rotate_180'")
        self.supplement_orientation = supplement_orientation
        self._supplement_model = None
        self._supplement_knife_id: int | None = None
        if source == "oiv7" and supplement_weights is not None and supplement_weights.exists():
            if supplement_weights.resolve() != weights.resolve():
                supplement = YOLO(str(supplement_weights), task="detect")
                sup_names = {canonical(v): int(k) for k, v in dict(supplement.names).items()}
                knife_id = sup_names.get("knife")
                if knife_id is not None:
                    self._supplement_model = supplement
                    self._supplement_knife_id = knife_id
                    self.supplement_model_name = supplement_weights.name
        log.info(
            "Loaded weapon model %s (%s, %d classes, %d weapon classes%s) in %d ms",
            self.model_name,
            source,
            self.class_count,
            len(self.key_to_id),
            f", +{self.supplement_model_name} knife" if self.supplement_model_name else "",
            self.load_ms,
        )

    @property
    def coverage(self) -> list[str]:
        return list(self.key_to_id)

    def detect(self, frame: np.ndarray, confidence: float, classes: list[str]) -> tuple[list[Detection], float]:
        """Return (detections with catalogue keys as class names, inference milliseconds)."""
        requested = {canonical(c) for c in classes}
        ids = sorted({self.key_to_id[c] for c in requested if c in self.key_to_id})
        run_supplement = (
            self._supplement_model is not None
            and self._supplement_knife_id is not None
            # COCO has only a generic knife class. It must never be relabelled as kitchen knife.
            and "knife" in requested
        )
        if not ids and not run_supplement:
            return [], 0.0
        started = time.perf_counter()
        with self._lock:
            if ids:
                with cpu_inference_context(self.device):
                    results = self.model.predict(
                        frame, conf=confidence, classes=ids, imgsz=self.imgsz, device=self.device, verbose=False
                    )
            else:
                results = None
            found = self._parse(results, frame.shape)
            if run_supplement and self._supplement_model is not None and self._supplement_knife_id is not None:
                sup_conf = max(confidence, self.supplement_min_conf)
                supplement_frame = frame
                inverse_box = None
                if self.supplement_orientation in {"rotate_ccw", "rotate_180"}:
                    # np.rot90 is deliberately materialised: Ultralytics/PyTorch does not accept
                    # the negative strides returned by a view; 180 degrees keeps the source shape.
                    turns = 1 if self.supplement_orientation == "rotate_ccw" else 2
                    supplement_frame = np.ascontiguousarray(np.rot90(frame, turns))
                    height, width = frame.shape[:2]
                    if self.supplement_orientation == "rotate_ccw":
                        inverse_box = lambda box: _inverse_rotate_ccw_box(box, width, height)
                    else:
                        inverse_box = lambda box: _inverse_rotate_180_box(box, width, height)
                with cpu_inference_context(self.device):
                    sup_results = self._supplement_model.predict(
                        supplement_frame,
                        conf=sup_conf,
                        classes=[self._supplement_knife_id],
                        imgsz=self.imgsz,
                        device=self.device,
                        verbose=False,
                    )
                _merge_knife_detections(
                    found,
                    self._parse_supplement(sup_results, frame.shape, inverse_box=inverse_box),
                )
        elapsed = (time.perf_counter() - started) * 1000
        return found, elapsed

    @staticmethod
    def _iter_boxes(results) -> list[tuple[int, float, tuple[float, float, float, float]]]:
        if not results:
            return []
        boxes = results[0].boxes
        if boxes is None or len(boxes) == 0:
            return []
        xyxy = boxes.xyxy.cpu().numpy()
        conf = boxes.conf.cpu().numpy()
        cls = boxes.cls.cpu().numpy().astype(int)
        return [
            (int(class_id), float(score), (float(box[0]), float(box[1]), float(box[2]), float(box[3])))
            for box, score, class_id in zip(xyxy, conf, cls)
        ]

    def _parse(self, results, frame_shape: tuple[int, ...] | None = None) -> list[Detection]:
        found: list[Detection] = []
        dimensions = _frame_dimensions(frame_shape)
        for class_id, score, bbox in self._iter_boxes(results):
            key = self.id_to_key.get(class_id)
            if key is not None:
                clipped = _clip_bbox(bbox, *dimensions) if dimensions else bbox
                if clipped is not None:
                    found.append(Detection(key, score, clipped))
        return found

    def _parse_supplement(
        self,
        results,
        frame_shape: tuple[int, ...] | None = None,
        *,
        inverse_box=None,
    ) -> list[Detection]:
        dimensions = _frame_dimensions(frame_shape)
        found: list[Detection] = []
        for class_id, score, bbox in self._iter_boxes(results):
            # Keep the supplement strictly knife-only even if a caller supplies a model with
            # unexpected class output. This also keeps class filtering independent of merge logic.
            if class_id != self._supplement_knife_id:
                continue
            mapped = inverse_box(bbox) if inverse_box is not None else bbox
            clipped = _clip_bbox(mapped, *dimensions) if dimensions else mapped
            if clipped is not None:
                found.append(Detection("knife", score, clipped))
        return _nms_detections(found)


# --------------------------------------------------------------------------- alert logic


def iou(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    if inter <= 0:
        return 0.0
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def _merge_knife_detections(
    primary: list[Detection],
    supplement: list[Detection],
    iou_threshold: float = 0.45,
) -> list[Detection]:
    """Append non-overlapping supplemental knife boxes, preserving specific OIV7 labels."""
    for sup in supplement:
        best_idx = -1
        best_iou = iou_threshold
        for idx, det in enumerate(primary):
            if family_of(det.class_name) not in {"bladed", "generic"}:
                continue
            overlap = iou(det.bbox, sup.bbox)
            if overlap >= best_iou:
                best_idx, best_iou = idx, overlap
        if best_idx < 0:
            primary.append(sup)
        elif primary[best_idx].class_name in {"knife", "weapon"} and sup.confidence > primary[best_idx].confidence:
            primary[best_idx] = sup
    return primary


def _compatible(a: str, b: str) -> bool:
    """Same family, or one side is the generic 'weapon' class (labels flicker between frames)."""
    fa, fb = family_of(a), family_of(b)
    return fa == fb or "generic" in (fa, fb)


@dataclass
class WeaponCandidate:
    number: int
    key: str
    class_name: str
    first_seen: datetime
    last_seen: datetime
    last_mono: float
    bbox: tuple[float, float, float, float]
    confidence: float
    max_confidence: float
    hits: int = 1
    misses: int = 0
    alerted: bool = False
    suppressed: bool = False
    seen_now: bool = True
    class_votes: dict[str, float] = field(default_factory=dict)

    @property
    def family(self) -> str:
        return family_of(self.class_name)


@dataclass
class WeaponAlert:
    candidate: WeaponCandidate
    time: datetime
    confidence: float
    bbox: tuple[float, float, float, float]
    extra: dict[str, Any] = field(default_factory=dict)


def _knife_pivot(previous: WeaponCandidate, detection: Detection) -> bool:
    """Narrow fallback for an isolated knife turning around nearly the same centre.

    Long, thin axis-aligned boxes can overlap very little after a turn. Require a
    crossed axis, intersecting boxes, similar lengths and a small centre shift. No
    extrapolation on a miss, no generic-label promotion, no merging across tools.
    """
    if previous.misses or {previous.class_name, detection.class_name} - {"knife", "kitchen knife"}:
        return False
    a, b = previous.bbox, detection.bbox
    aw, ah = a[2] - a[0], a[3] - a[1]
    bw, bh = b[2] - b[0], b[3] - b[1]
    if min(aw, ah, bw, bh) <= 0 or (aw >= ah) == (bw >= bh) or iou(a, b) <= 0:
        return False
    shorter_length = min(max(aw, ah), max(bw, bh))
    if shorter_length < 0.7 * max(aw, ah, bw, bh) or max(min(aw, ah), min(bw, bh)) > 0.5 * shorter_length:
        return False
    dx = (a[0] + a[2] - b[0] - b[2]) / 2
    dy = (a[1] + a[3] - b[1] - b[3]) / 2
    return dx * dx + dy * dy <= (0.15 * shorter_length) ** 2


class WeaponTracker:
    """Confirm weapon-class detections across analysed frames before alerting.

    * Match by IoU (same family or generic); allow a tightly centred pivot for a lone knife.
    * It raises one alert once it was detected in ``min_hits`` analysed frames, allowing at
      most ``max_gap`` consecutive analysed frames without a detection in between.
    * After an alert, a new candidate of the same family on this camera is not alerted again
      until ``cooldown_seconds`` have passed (it is still drawn on the live view).
    """

    def __init__(self, camera_code: str, run_id: str, clock=time.monotonic) -> None:
        self.camera_code = camera_code
        self.run_id = run_id
        self.candidates: dict[int, WeaponCandidate] = {}
        self._next = 1
        self._last_alert: dict[str, float] = {}
        self._clock = clock
        self.alerts_raised = 0
        self.suppressed = 0

    def key_for(self, number: int) -> str:
        return f"{self.camera_code}:{self.run_id}:w{number}"

    def update(
        self,
        detections: list[Detection],
        now: datetime,
        *,
        min_hits: int = 2,
        cooldown_seconds: float = 30.0,
        max_gap: int = 2,
        ttl_seconds: float = 4.0,
        iou_threshold: float = 0.2,
    ) -> list[WeaponAlert]:
        mono = self._clock()
        alerts: list[WeaponAlert] = []
        for number, candidate in list(self.candidates.items()):
            # Expire BEFORE looking for matches: a stream stall or a jump in the
            # source timeline must not confirm a new appearance with an old hit.
            age = (now - candidate.last_seen).total_seconds()
            if mono - candidate.last_mono > ttl_seconds or not 0 <= age <= ttl_seconds:
                del self.candidates[number]
                continue
            candidate.seen_now = False
        # Greedy association, highest-confidence detections first.
        unmatched = set(self.candidates)
        lone_pair = len(unmatched) == 1 and len(detections) == 1
        for detection in sorted(detections, key=lambda d: d.confidence, reverse=True):
            best, best_iou = None, iou_threshold
            for number in unmatched:
                candidate = self.candidates[number]
                if not _compatible(candidate.class_name, detection.class_name):
                    continue
                overlap = iou(candidate.bbox, detection.bbox)
                if overlap >= best_iou:
                    best, best_iou = number, overlap
                elif lone_pair and mono - candidate.last_mono <= 1.0 and (
                    now - candidate.last_seen
                ).total_seconds() <= 1.0 and _knife_pivot(candidate, detection):
                    best = number
            if best is None:
                number = self._next
                self._next += 1
                candidate = WeaponCandidate(
                    number=number,
                    key=self.key_for(number),
                    class_name=detection.class_name,
                    first_seen=now,
                    last_seen=now,
                    last_mono=mono,
                    bbox=detection.bbox,
                    confidence=detection.confidence,
                    max_confidence=detection.confidence,
                    class_votes={detection.class_name: detection.confidence},
                )
                self.candidates[number] = candidate
            else:
                unmatched.discard(best)
                candidate = self.candidates[best]
                candidate.hits += 1
                candidate.misses = 0
                candidate.last_seen = now
                candidate.last_mono = mono
                candidate.bbox = detection.bbox
                candidate.confidence = detection.confidence
                candidate.max_confidence = max(candidate.max_confidence, detection.confidence)
                candidate.seen_now = True
                votes = candidate.class_votes
                votes[detection.class_name] = votes.get(detection.class_name, 0.0) + detection.confidence
                # Prefer a specific class over the generic label when both were seen.
                specific = {k: v for k, v in votes.items() if family_of(k) != "generic"} or votes
                candidate.class_name = max(specific, key=specific.get)  # type: ignore[arg-type]
            if not candidate.alerted and candidate.hits >= max(1, min_hits):
                candidate.alerted = True
                family = candidate.family
                last = self._last_alert.get(family)
                if last is not None and cooldown_seconds > 0 and mono - last < cooldown_seconds:
                    candidate.suppressed = True
                    self.suppressed += 1
                else:
                    self._last_alert[family] = mono
                    self.alerts_raised += 1
                    alerts.append(
                        WeaponAlert(
                            candidate=candidate,
                            time=now,
                            confidence=candidate.max_confidence,
                            bbox=candidate.bbox,
                            extra={
                                "hits": candidate.hits,
                                "first_seen": candidate.first_seen.isoformat(),
                                "seconds_to_confirm": round(
                                    max(0.0, (now - candidate.first_seen).total_seconds()), 2
                                ),
                            },
                        )
                    )
        for number in list(unmatched):
            candidate = self.candidates[number]
            candidate.misses += 1
            if candidate.misses > max_gap or mono - candidate.last_mono > ttl_seconds:
                del self.candidates[number]
        return alerts

    def reset(self) -> None:
        self.candidates.clear()

    def overlay(self, width: int, height: int) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for candidate in self.candidates.values():
            if not candidate.seen_now:
                continue
            x1, y1, x2, y2 = candidate.bbox
            items.append(
                {
                    "kind": "weapon",
                    "class": candidate.class_name,
                    "label": label_of(candidate.class_name),
                    "family": candidate.family,
                    "confidence": round(candidate.confidence, 3),
                    "bbox": [round(x1 / width, 4), round(y1 / height, 4), round(x2 / width, 4), round(y2 / height, 4)],
                    "track_id": candidate.key,
                    "track_number": candidate.number,
                    "confirmed": candidate.alerted,
                    "alerted": candidate.alerted and not candidate.suppressed,
                    "hits": candidate.hits,
                }
            )
        return items


def window_start(now: datetime, seconds: float) -> datetime:
    return now - timedelta(seconds=seconds)
