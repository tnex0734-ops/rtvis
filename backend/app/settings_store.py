"""Administrator-tunable settings persisted in ``system_settings``.

Environment variables provide first-run defaults. After that the database is the
source of truth, and camera workers read a cached snapshot that is refreshed whenever
an administrator changes a value.
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from typing import Any, Callable

from sqlalchemy.orm import Session

from .config import get_settings
from .models import SystemSetting
from .vision.weapons import ALL_WEAPON_CLASSES, DEFAULT_WEAPON_CLASSES, canonical, catalogue_payload

DEFAULT_OBJECT_CLASSES = [
    "person",
    "backpack",
    "handbag",
    "suitcase",
    "laptop",
    "cell phone",
    "book",
    "bottle",
]


@dataclass(frozen=True)
class SettingSpec:
    key: str
    label: str
    description: str
    kind: str
    default: Callable[[], Any]
    minimum: float | None = None
    maximum: float | None = None

    def validate(self, value: Any) -> Any:
        if self.kind == "bool":
            if not isinstance(value, bool):
                raise ValueError(f"{self.label} must be true or false.")
            return value
        if self.kind in {"float", "int"}:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{self.label} must be a number.")
            value = int(value) if self.kind == "int" else float(value)
            if self.minimum is not None and value < self.minimum:
                raise ValueError(f"{self.label} must be at least {self.minimum}.")
            if self.maximum is not None and value > self.maximum:
                raise ValueError(f"{self.label} must be at most {self.maximum}.")
            return value
        if self.kind == "list":
            if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
                raise ValueError(f"{self.label} must be a list of class names.")
            cleaned = list(dict.fromkeys(v.strip().lower() for v in value))
            if "person" not in cleaned:
                cleaned.insert(0, "person")
            return cleaned[:40]
        if self.kind == "weapon_list":
            if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
                raise ValueError(f"{self.label} must be a list of weapon class names.")
            cleaned = list(dict.fromkeys(canonical(v) for v in value))
            unknown = [v for v in cleaned if v not in ALL_WEAPON_CLASSES]
            if unknown:
                raise ValueError(f"{self.label}: unsupported class {', '.join(unknown)}.")
            if not cleaned:
                raise ValueError(f"{self.label} needs at least one class. Turn the feature off instead.")
            return [key for key in ALL_WEAPON_CLASSES if key in cleaned]  # catalogue order
        raise ValueError(f"Unsupported setting type for {self.key}.")


def _specs() -> dict[str, SettingSpec]:
    env = get_settings()
    items = [
        SettingSpec(
            "recognition_threshold",
            "Face recognition threshold",
            "Minimum cosine similarity between a detected face and an enrolled template before an AI "
            "match is shown. Higher values produce fewer false matches and more Unknown results. "
            "Calibrate with an authorized validation set; the score is not a probability.",
            "float",
            lambda: env.face_recognition_threshold,
            0.1,
            0.95,
        ),
        SettingSpec(
            "detection_confidence",
            "Detection confidence",
            "Minimum YOLO confidence for a person/object detection to be tracked.",
            "float",
            lambda: env.yolo_confidence,
            0.05,
            0.95,
        ),
        SettingSpec(
            "frame_skip",
            "Face analysis interval (frames)",
            "Run face recognition on every Nth processed frame per track to limit compute load.",
            "int",
            lambda: env.frame_skip,
            1,
            60,
        ),
        SettingSpec(
            "max_processing_fps",
            "Maximum processing FPS",
            "Upper bound on frames processed per second for each camera worker.",
            "float",
            lambda: 10.0,
            1,
            30,
        ),
        SettingSpec(
            "min_track_frames",
            "Frames before a track is logged",
            "A track must persist this many frames before an entry event is recorded (reduces flicker).",
            "int",
            lambda: 3,
            1,
            60,
        ),
        SettingSpec(
            "track_ttl_seconds",
            "Track loss grace period (s)",
            "How long a track may be missing before it is closed and an exit event is recorded.",
            "float",
            lambda: env.track_id_ttl_seconds,
            0.5,
            120,
        ),
        SettingSpec(
            "identity_cache_seconds",
            "Identity cache period (s)",
            "How long an AI match is reused for the same stable track before it must be re-verified. "
            "The cache is always cleared when the track is lost.",
            "float",
            lambda: 20.0,
            1,
            600,
        ),
        SettingSpec(
            "sighting_dedupe_seconds",
            "Recognition event de-duplication (s)",
            "Suppress repeated recognition events for the same person on the same camera within this window.",
            "float",
            lambda: env.sighting_dedupe_seconds,
            0,
            600,
        ),
        SettingSpec(
            "face_min_size",
            "Minimum face width (px)",
            "Faces smaller than this are not compared because recognition becomes unreliable.",
            "int",
            lambda: 36,
            16,
            400,
        ),
        SettingSpec(
            "low_light_enhancement",
            "Low-light enhancement",
            "Apply CLAHE contrast enhancement to dark person crops before face analysis.",
            "bool",
            lambda: True,
        ),
        SettingSpec(
            "low_light_brightness_threshold",
            "Low-light brightness threshold",
            "Mean luminance (0–255) below which a crop is treated as low-light.",
            "float",
            lambda: 80.0,
            5,
            200,
        ),
        SettingSpec(
            "object_classes",
            "Tracked object classes",
            "COCO class names to record. Person is always included.",
            "list",
            lambda: list(DEFAULT_OBJECT_CLASSES),
        ),
        SettingSpec(
            "store_evidence",
            "Store evidence thumbnails",
            "Save encrypted person/object crops as visual evidence for sightings.",
            "bool",
            lambda: True,
        ),
        SettingSpec(
            "weapon_detection_enabled",
            "Weapon-class detection",
            "Look for weapon-class objects (knives, firearms and similar) in live camera frames and raise "
            "an alert for human review. Alerts are advisory: the model misses many objects, especially "
            "small or partly hidden ones, and can mistake everyday items for weapons.",
            "bool",
            lambda: env.enable_weapon_detection,
        ),
        SettingSpec(
            "weapon_confidence",
            "Weapon detection confidence",
            "Minimum model confidence for a weapon-class box. Lower values find more objects and raise "
            "more false alarms. The 0.25 default was chosen from the measured evaluation in docs/MODELS.md.",
            "float",
            lambda: env.weapon_confidence,
            0.05,
            0.95,
        ),
        SettingSpec(
            "weapon_classes",
            "Weapon classes that raise alerts",
            "Weapon-class objects that raise alerts. Tools and sports equipment (baseball bat, scissors, "
            "hammer, chainsaw, bow and arrow) are off by default because they are common in normal use.",
            "weapon_list",
            lambda: list(DEFAULT_WEAPON_CLASSES),
        ),
        SettingSpec(
            "weapon_frame_interval",
            "Weapon analysis interval (frames)",
            "Run the weapon model on every Nth processed frame per camera to limit CPU load. "
            "The first-run default is 2; an existing saved value is preserved.",
            "int",
            lambda: 2,
            1,
            30,
        ),
        SettingSpec(
            "weapon_min_hits",
            "Detections before an alert",
            "The same object must be detected in this many analysed frames (at most two misses in "
            "between) before an alert is raised. At least two analysed frames are always required; "
            "higher values reduce false alarms.",
            "int",
            lambda: 2,
            2,
            10,
        ),
        SettingSpec(
            "weapon_alert_cooldown_seconds",
            "Weapon alert cooldown (s)",
            "After an alert, further alerts of the same kind (bladed, firearm, ...) on the same camera are "
            "suppressed for this long. Boxes are still shown on the live view.",
            "float",
            lambda: 30.0,
            0,
            3600,
        ),
        SettingSpec(
            "retention_days",
            "Retention period (days)",
            "Events, sightings, recognition records, evidence and reports older than this are deleted.",
            "int",
            lambda: env.retention_days,
            1,
            3650,
        ),
        SettingSpec(
            "processing_enabled",
            "Camera processing enabled",
            "Global kill switch. When off, all camera workers stop and none can be started.",
            "bool",
            lambda: True,
        ),
    ]
    return {item.key: item for item in items}


SPECS = _specs()

_lock = threading.RLock()
_cache: dict[str, Any] | None = None


def _load(db: Session) -> dict[str, Any]:
    values = {key: spec.default() for key, spec in SPECS.items()}
    for row in db.query(SystemSetting).all():
        if row.key in SPECS:
            try:
                values[row.key] = SPECS[row.key].validate(json.loads(row.value_json))
            except (ValueError, json.JSONDecodeError):
                continue
    return values


def get_runtime_settings(db: Session | None = None) -> dict[str, Any]:
    global _cache
    with _lock:
        if _cache is None:
            if db is None:
                from .database import SessionLocal

                with SessionLocal() as session:
                    _cache = _load(session)
            else:
                _cache = _load(db)
        return dict(_cache)


def invalidate_cache() -> None:
    global _cache
    with _lock:
        _cache = None


def ensure_defaults(db: Session) -> None:
    existing = {row.key for row in db.query(SystemSetting.key).all()}
    for key, spec in SPECS.items():
        if key not in existing:
            db.add(SystemSetting(key=key, value_json=json.dumps(spec.default())))
    db.commit()
    invalidate_cache()


def update_settings(db: Session, changes: dict[str, Any], user_id: str | None) -> dict[str, tuple[Any, Any]]:
    """Validate and persist changes. Returns ``{key: (old, new)}`` for changed keys."""
    current = get_runtime_settings(db)
    validated: dict[str, Any] = {}
    for key, value in changes.items():
        if key not in SPECS:
            raise ValueError(f"Unknown setting '{key}'.")
        validated[key] = SPECS[key].validate(value)
    diff: dict[str, tuple[Any, Any]] = {}
    for key, value in validated.items():
        if current.get(key) == value:
            continue
        row = db.get(SystemSetting, key)
        if row is None:
            row = SystemSetting(key=key, value_json=json.dumps(value), updated_by=user_id)
            db.add(row)
        else:
            row.value_json = json.dumps(value)
            row.updated_by = user_id
        diff[key] = (current.get(key), value)
    db.commit()
    invalidate_cache()
    return diff


def describe(values: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "key": key,
            "label": spec.label,
            "description": spec.description,
            "type": spec.kind,
            "value": values.get(key),
            "minimum": spec.minimum,
            "maximum": spec.maximum,
            **({"options": catalogue_payload()} if spec.kind == "weapon_list" else {}),
        }
        for key, spec in SPECS.items()
    ]
