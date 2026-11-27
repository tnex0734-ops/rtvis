"""Check one uploaded photo with the same models the cameras use.

Nothing is stored: the photo is analysed in memory and only counts are written to the audit
log. A photo is a single observation, so the multi-frame confirmation used for live weapon
alerts does not apply; boxes below the alert threshold are returned separately (marked
``below_threshold``) so a reviewer can see what the model nearly reported.
"""

from __future__ import annotations

import threading
import time
from typing import Any

import numpy as np

from ..config import get_settings
from ..vision.detector import VisionUnavailable, YoloTracker
from ..vision.device import torch_device
from ..vision.registry import VISION
from ..vision.types import resize_max_width
from ..vision.weapons import ADVISORY, DEFAULT_WEAPON_CLASSES, family_of, label_of

MAX_SIDE = 1920
LOW_CONFIDENCE_FLOOR = 0.10

_object_lock = threading.Lock()
_object_detector: YoloTracker | None = None


def _objects_model() -> YoloTracker:
    """A dedicated YOLO instance for photos so camera trackers keep their state."""
    global _object_detector
    if not VISION.vision_enabled():
        raise VisionUnavailable("Real inference is disabled (ENABLE_VISION=false).")
    with _object_lock:
        if _object_detector is None:
            settings = get_settings()
            _object_detector = YoloTracker(
                settings.yolo_model_file, imgsz=settings.yolo_imgsz, device=torch_device(settings.inference_device)
            )
        return _object_detector


def _norm(box: tuple[float, float, float, float], width: int, height: int) -> list[float]:
    x1, y1, x2, y2 = box
    return [round(x1 / width, 4), round(y1 / height, 4), round(x2 / width, 4), round(y2 / height, 4)]


def analyze_photo(image: np.ndarray, settings: dict) -> dict[str, Any]:
    if image.shape[1] > MAX_SIDE:
        image, _ = resize_max_width(image, MAX_SIDE)
    height, width = image.shape[:2]
    result: dict[str, Any] = {
        "width": width,
        "height": height,
        "weapons": [],
        "objects": [],
        "faces": [],
        "models": {},
        "timings_ms": {},
        "errors": {},
        "weapon_threshold": float(settings.get("weapon_confidence", 0.25)),
        "recognition_threshold": float(settings.get("recognition_threshold", 0.45)),
        "advisory": ADVISORY,
        "note": (
            "Single photo: each box is one model output. Live cameras additionally require the object in "
            f"{int(settings.get('weapon_min_hits', 2))} analysed frames before raising an alert."
        ),
    }

    # Weapon-class objects.
    if settings.get("weapon_detection_enabled", True):
        try:
            detector = VISION.weapon_detector()
            classes = list(settings.get("weapon_classes") or DEFAULT_WEAPON_CLASSES)
            threshold = result["weapon_threshold"]
            found, elapsed = detector.detect(image, min(threshold, LOW_CONFIDENCE_FLOOR), classes)
            result["timings_ms"]["weapon"] = round(elapsed, 1)
            result["models"]["weapon"] = f"{detector.model_name} ({detector.source})"
            result["weapon_coverage"] = detector.coverage
            for item in sorted(found, key=lambda d: d.confidence, reverse=True):
                result["weapons"].append(
                    {
                        "class": item.class_name,
                        "label": label_of(item.class_name),
                        "family": family_of(item.class_name),
                        "confidence": round(item.confidence, 3),
                        "bbox": _norm(item.bbox, width, height),
                        "below_threshold": item.confidence < threshold,
                    }
                )
        except VisionUnavailable as exc:
            result["errors"]["weapon"] = str(exc)
    else:
        result["errors"]["weapon"] = "Weapon-class detection is switched off in Settings."

    # People and everyday objects (same classes as the cameras).
    try:
        model = _objects_model()
        started = time.perf_counter()
        classes = list(settings.get("object_classes") or ["person"])
        with _object_lock:
            found = model.detect(image, float(settings.get("detection_confidence", 0.4)), classes)
        result["timings_ms"]["objects"] = round((time.perf_counter() - started) * 1000, 1)
        result["models"]["objects"] = model.model_name
        for item in sorted(found, key=lambda d: d.confidence, reverse=True):
            result["objects"].append(
                {"class": item.class_name, "confidence": round(item.confidence, 3), "bbox": _norm(item.bbox, width, height)}
            )
    except VisionUnavailable as exc:
        result["errors"]["objects"] = str(exc)

    # Faces, matched only against authorized, active, enrolled people.
    try:
        analyzer = VISION.face_analyzer()
        matcher = VISION.get_matcher()
        threshold = result["recognition_threshold"]
        started = time.perf_counter()
        faces = analyzer.faces(image)
        result["timings_ms"]["faces"] = round((time.perf_counter() - started) * 1000, 1)
        result["models"]["faces"] = analyzer.model_name
        result["templates_loaded"] = matcher.template_count
        min_face = int(settings.get("face_min_size", 40))
        for face in faces:
            x1, y1, x2, y2 = (float(v) for v in face.bbox)
            entry: dict[str, Any] = {
                "bbox": _norm((x1, y1, x2, y2), width, height),
                "det_score": round(float(face.det_score), 3),
                "face_width": int(x2 - x1),
                "matched": False,
                "result": "unknown",
            }
            embedding = getattr(face, "normed_embedding", None)
            if int(x2 - x1) < min_face:
                entry["result"] = "face_too_small"
            elif embedding is not None:
                match = matcher.match(np.asarray(embedding, dtype=np.float32), threshold, analyzer.model_name)
                entry.update(
                    matched=match.matched,
                    result=match.result,
                    similarity=round(match.similarity, 3) if match.similarity is not None else None,
                    person_id=match.person_id if match.matched else None,
                    full_name=match.full_name if match.matched else None,
                    roll_number=match.roll_number if match.matched else None,
                )
            result["faces"].append(entry)
    except VisionUnavailable as exc:
        result["errors"]["faces"] = str(exc)

    result["summary"] = {
        "weapon_alerts": sum(1 for w in result["weapons"] if not w["below_threshold"]),
        "weapon_low_confidence": sum(1 for w in result["weapons"] if w["below_threshold"]),
        "people": sum(1 for o in result["objects"] if o["class"] == "person"),
        "objects": sum(1 for o in result["objects"] if o["class"] != "person"),
        "faces": len(result["faces"]),
        "recognized": sum(1 for f in result["faces"] if f.get("matched")),
    }
    return result
