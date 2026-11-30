"""Process-wide model registry.

The face analyzer and template matcher are shared between camera workers. YOLO trackers
are created per worker because tracking state lives on the model instance.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

from ..config import get_settings
from .detector import VisionUnavailable, YoloTracker
from .device import onnx_providers, torch_device
from .face import FaceAnalyzer, FaceMatcher
from .weapons import ALL_WEAPON_CLASSES, WeaponDetector

log = logging.getLogger("rtvis.vision.registry")


class VisionRegistry:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._face: FaceAnalyzer | None = None
        self._face_error: str | None = None
        self._face_state = "not_loaded"
        self._detector_state = "not_loaded"
        self._detector_error: str | None = None
        self.matcher = FaceMatcher()
        self._template_version = 0
        self._template_lock = threading.Lock()
        self._detector_device: str | None = None
        self._weapon: WeaponDetector | None = None
        self._weapon_state = "not_loaded"
        self._weapon_error: str | None = None
        self._weapon_lock = threading.Lock()
        self.weapon_stats: dict[str, Any] = {"frames_analysed": 0, "last_inference_ms": None, "alerts_raised": 0}

    # ------------------------------------------------------------ models

    def vision_enabled(self) -> bool:
        return get_settings().enable_vision

    def face_analyzer(self) -> FaceAnalyzer:
        if not self.vision_enabled():
            raise VisionUnavailable("Real inference is disabled (ENABLE_VISION=false).")
        with self._lock:
            if self._face is not None:
                return self._face
            settings = get_settings()
            self._face_state = "loading"
            try:
                self._face = FaceAnalyzer(
                    settings.face_model_name,
                    settings.model_dir / "insightface",
                    settings.face_det_size,
                    device=settings.inference_device,
                )
                self._face_state = "ready"
                self._face_error = None
            except VisionUnavailable as exc:
                self._face_state = "error"
                self._face_error = str(exc)
                raise
            return self._face

    def new_tracker(self) -> YoloTracker:
        if not self.vision_enabled():
            raise VisionUnavailable("Real inference is disabled (ENABLE_VISION=false).")
        settings = get_settings()
        device = torch_device(settings.inference_device)
        try:
            tracker = YoloTracker(settings.yolo_model_file, imgsz=settings.yolo_imgsz, device=device)
        except VisionUnavailable as exc:
            self._detector_state = "error"
            self._detector_error = str(exc)
            raise
        except Exception as exc:  # pragma: no cover - environment dependent
            self._detector_state = "error"
            self._detector_error = str(exc)
            raise VisionUnavailable(f"YOLO model could not be loaded: {exc}") from exc
        self._detector_state = "ready"
        self._detector_error = None
        self._detector_device = device
        return tracker

    def weapon_detector(self) -> WeaponDetector:
        """Shared weapon-class detector. Falls back to the COCO model (reduced coverage)."""
        if not self.vision_enabled():
            raise VisionUnavailable("Real inference is disabled (ENABLE_VISION=false).")
        settings = get_settings()
        if not settings.enable_weapon_detection:
            raise VisionUnavailable("Weapon-class detection is disabled (ENABLE_WEAPON_DETECTION=false).")
        with self._weapon_lock:
            if self._weapon is not None:
                return self._weapon
            self._weapon_state = "loading"
            device = torch_device(settings.inference_device)
            primary = settings.weapon_model_file
            try:
                if primary.exists():
                    supplement = settings.weapon_supplement_file
                    self._weapon = WeaponDetector(
                        primary,
                        imgsz=settings.weapon_imgsz,
                        device=device,
                        source="oiv7",
                        supplement_weights=supplement if supplement.exists() else None,
                        supplement_min_conf=settings.weapon_supplement_min_confidence,
                    )
                else:
                    log.warning(
                        "Weapon model %s not found; using the COCO model for knife/scissors/baseball bat only", primary
                    )
                    self._weapon = WeaponDetector(
                        settings.yolo_model_file, imgsz=settings.yolo_imgsz, device=device, source="coco"
                    )
            except VisionUnavailable as exc:
                self._weapon_state = "error"
                self._weapon_error = str(exc)
                raise
            except Exception as exc:  # pragma: no cover - environment dependent
                self._weapon_state = "error"
                self._weapon_error = str(exc)
                raise VisionUnavailable(f"Weapon model could not be loaded: {exc}") from exc
            self._weapon_state = "ready" if self._weapon.source == "oiv7" else "reduced"
            self._weapon_error = None
            return self._weapon

    def record_weapon_inference(self, elapsed_ms: float, alerts: int) -> None:
        stats = self.weapon_stats
        stats["frames_analysed"] = int(stats["frames_analysed"] or 0) + 1
        stats["last_inference_ms"] = round(elapsed_ms, 1)
        stats["alerts_raised"] = int(stats["alerts_raised"] or 0) + alerts

    def weapon_status(self) -> dict[str, Any]:
        settings = get_settings()
        primary = settings.weapon_model_file
        detector = self._weapon
        if detector is not None:
            model, source, coverage = detector.model_name, detector.source, detector.coverage
        elif primary.exists():
            model, source, coverage = primary.name, "oiv7", list(ALL_WEAPON_CLASSES)
        else:
            model, source, coverage = settings.yolo_model_file.name, "coco", ["knife", "scissors", "baseball bat"]
        missing = [key for key in ALL_WEAPON_CLASSES if key not in coverage]
        return {
            "enabled_by_environment": settings.enable_weapon_detection,
            "model": model,
            "source": source,
            "dataset": "Open Images V7 (601 classes)" if source == "oiv7" else "COCO (80 classes) - reduced coverage",
            "primary_model": primary.name,
            "primary_weights_present": primary.exists(),
            "state": self._weapon_state,
            "error": self._weapon_error,
            "coverage": coverage,
            "not_covered": missing,
            "reduced_coverage": source != "oiv7",
            "input_size": detector.imgsz if detector else (settings.weapon_imgsz if source == "oiv7" else settings.yolo_imgsz),
            "device": detector.device if detector else "not loaded yet",
            **self.weapon_stats,
        }

    # ------------------------------------------------------------ templates

    def bump_templates(self) -> None:
        with self._template_lock:
            self._template_version += 1

    def get_matcher(self) -> FaceMatcher:
        if self.matcher.version != self._template_version:
            self.reload_templates()
        return self.matcher

    def reload_templates(self) -> int:
        from ..database import SessionLocal
        from ..models import FaceEnrollment, Person
        from ..security import decrypt_embedding

        with self._template_lock:
            version = self._template_version
        model_name = f"insightface/{get_settings().face_model_name}"
        templates = []
        with SessionLocal() as db:
            rows = (
                db.query(FaceEnrollment, Person)
                .join(Person, Person.id == FaceEnrollment.person_id)
                .filter(
                    Person.authorization_status == "authorized",
                    Person.is_active.is_(True),
                    FaceEnrollment.revoked_at.is_(None),
                    FaceEnrollment.model_name == model_name,
                )
                .all()
            )
            for enrollment, person in rows:
                try:
                    vector = decrypt_embedding(enrollment.embedding_ciphertext)
                except Exception:  # pragma: no cover - key mismatch
                    log.error("Could not decrypt template %s; skipping", enrollment.id)
                    continue
                templates.append((person.id, person.full_name, person.roll_number, vector))
        self.matcher.load(templates, version)
        log.info("Loaded %d authorized face templates (version %d)", len(templates), version)
        return len(templates)

    # ------------------------------------------------------------ status

    def status(self) -> dict[str, Any]:
        settings = get_settings()
        weights = settings.yolo_model_file
        face_dir = settings.model_dir / "insightface" / "models" / settings.face_model_name
        if self._face is not None:
            face_runtime = self._face.runtime
        else:
            requested, _ = onnx_providers(settings.inference_device) if settings.enable_vision else (["CPUExecutionProvider"], -1)
            face_runtime = f"ONNX Runtime ({', '.join(requested)}; not loaded yet)"
        return {
            "vision_enabled": settings.enable_vision,
            "inference_device": settings.inference_device,
            "detector": {
                "model": weights.name,
                "weights_present": weights.exists(),
                "state": self._detector_state,
                "error": self._detector_error,
                "tracker": "ByteTrack (Ultralytics)",
                "device": self._detector_device or "not loaded yet",
            },
            "face": {
                "model": f"insightface/{settings.face_model_name}",
                "weights_present": face_dir.exists() and any(face_dir.glob("*.onnx")),
                "state": self._face_state,
                "error": self._face_error,
                "runtime": face_runtime,
                "templates_loaded": self.matcher.template_count,
                "templates_loaded_at": self.matcher.loaded_at,
            },
            "weapon": self.weapon_status(),
            "checked_at": time.time(),
        }


VISION = VisionRegistry()
