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
            "checked_at": time.time(),
        }


VISION = VisionRegistry()
