"""Face detection, embedding extraction and matching against the authorized registry.

Recognition is advisory. A similarity score is the cosine similarity between L2-normalised
ArcFace embeddings; it is not a probability that two faces belong to the same person.
Unknown is always the safe fallback.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .detector import VisionUnavailable
from .device import onnx_providers
from .types import FaceObservation, MatchResult, enhance_low_light, mean_luminance, sharpness

log = logging.getLogger("rtvis.vision.face")


@dataclass
class QualityReport:
    accepted: bool
    reason: str | None
    det_score: float | None = None
    face_width: int | None = None
    brightness: float | None = None
    sharpness: float | None = None
    quality_score: float | None = None
    embedding: np.ndarray | None = None


class FaceAnalyzer:
    """Thin wrapper around InsightFace ``FaceAnalysis`` (RetinaFace-style detector + ArcFace)."""

    def __init__(self, model_name: str, model_root: Path, det_size: int = 640, device: str = "auto") -> None:
        try:
            from insightface.app import FaceAnalysis
        except Exception as exc:  # pragma: no cover - environment dependent
            raise VisionUnavailable(f"InsightFace is not installed: {exc}") from exc
        started = time.perf_counter()
        providers, ctx_id = onnx_providers(device)
        try:
            self.app = FaceAnalysis(
                name=model_name,
                root=str(model_root),
                allowed_modules=["detection", "recognition"],
                providers=providers,
            )
            self.app.prepare(ctx_id=ctx_id, det_size=(det_size, det_size))
        except Exception as exc:
            raise VisionUnavailable(f"InsightFace model '{model_name}' could not be loaded: {exc}") from exc
        self.model_name = f"insightface/{model_name}"
        self.providers = self._active_providers() or providers
        self._lock = threading.Lock()  # ONNX sessions are shared between camera workers
        log.info(
            "Loaded InsightFace %s in %.0f ms (providers: %s)",
            model_name,
            (time.perf_counter() - started) * 1000,
            ", ".join(self.providers),
        )

    def _active_providers(self) -> list[str]:
        """Providers actually bound to the loaded ONNX sessions (may differ from the request)."""
        for model in getattr(self.app, "models", {}).values():
            session = getattr(model, "session", None)
            if session is not None:
                try:
                    return list(session.get_providers())
                except Exception:  # pragma: no cover - defensive
                    return []
        return []

    @property
    def runtime(self) -> str:
        return f"ONNX Runtime ({', '.join(self.providers)})"

    def faces(self, image: np.ndarray, det_size: int | None = None, *, extract_embedding: bool = True):
        """Detect faces and optionally compute ArcFace embeddings.

        ``det_size`` lets live person crops use a smaller detector input than enrollment
        photos, which keeps CPU latency manageable. ``extract_embedding=False`` refreshes
        face bounding boxes without paying recognition inference cost.
        """
        if det_size is None and extract_embedding:
            with self._lock:
                return self.app.get(image)
        from insightface.app.common import Face

        target_size = det_size or 640
        with self._lock:
            bboxes, kpss = self.app.det_model.detect(image, input_size=(target_size, target_size), max_num=0)
            if bboxes.shape[0] == 0:
                return []
            recognizer = self.app.models.get("recognition") if extract_embedding else None
            faces = []
            for index in range(bboxes.shape[0]):
                face = Face(
                    bbox=bboxes[index, 0:4],
                    kps=kpss[index] if kpss is not None else None,
                    det_score=bboxes[index, 4],
                )
                if recognizer is not None and face.kps is not None:
                    recognizer.get(image, face)
                faces.append(face)
            return faces

    def analyze_crop(
        self,
        crop: np.ndarray,
        offset: tuple[int, int],
        *,
        min_face: int,
        low_light: bool,
        low_light_threshold: float,
        det_size: int = 320,
        extract_embedding: bool = True,
    ) -> FaceObservation:
        if crop.size == 0 or min(crop.shape[:2]) < 24:
            return FaceObservation(found=False, reason="crop_too_small")
        brightness = mean_luminance(crop)
        enhanced = False
        image = crop
        if low_light and brightness < low_light_threshold:
            image = enhance_low_light(crop)
            enhanced = True
        faces = self.faces(image, det_size, extract_embedding=extract_embedding)
        if not faces and enhanced:
            # Fall back to the original crop if enhancement destroyed detail.
            faces = self.faces(crop, det_size, extract_embedding=extract_embedding)
            enhanced = False if faces else enhanced
        if not faces:
            return FaceObservation(found=False, brightness=brightness, enhanced=enhanced, reason="no_face")
        face = max(faces, key=lambda f: (f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1]))
        x1, y1, x2, y2 = (float(v) for v in face.bbox)
        width = int(x2 - x1)
        ox, oy = offset
        observation = FaceObservation(
            found=True,
            det_score=float(face.det_score),
            face_width=width,
            face_bbox=(x1 + ox, y1 + oy, x2 + ox, y2 + oy),
            brightness=brightness,
            enhanced=enhanced,
        )
        if width < min_face:
            observation.reason = "face_too_small"
            return observation
        if not extract_embedding:
            return observation
        embedding = getattr(face, "normed_embedding", None)
        if embedding is None:
            observation.reason = "no_embedding"
            return observation
        observation.embedding = np.asarray(embedding, dtype=np.float32)
        return observation

    def enrollment_quality(self, image: np.ndarray) -> QualityReport:
        """Strict checks for enrollment images: one clear, frontal, well-lit face."""
        height, width = image.shape[:2]
        if min(height, width) < 112:
            return QualityReport(False, "Image is smaller than 112 px.")
        faces = self.faces(image)
        if not faces:
            return QualityReport(False, "No face detected.")
        faces = sorted(faces, key=lambda f: (f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1]), reverse=True)
        primary = faces[0]
        if len(faces) > 1:
            second = faces[1]
            area_primary = (primary.bbox[2] - primary.bbox[0]) * (primary.bbox[3] - primary.bbox[1])
            area_second = (second.bbox[2] - second.bbox[0]) * (second.bbox[3] - second.bbox[1])
            if area_second > 0.25 * area_primary:
                return QualityReport(False, "More than one face detected. Use an image of only this person.")
        x1, y1, x2, y2 = (int(v) for v in primary.bbox)
        face_width = x2 - x1
        crop = image[max(0, y1):max(0, y2), max(0, x1):max(0, x2)]
        brightness = mean_luminance(crop)
        sharp = sharpness(crop)
        det_score = float(primary.det_score)
        report = QualityReport(
            False, None, det_score=det_score, face_width=face_width, brightness=brightness, sharpness=sharp
        )
        if det_score < 0.6:
            report.reason = f"Face detection confidence too low ({det_score:.2f})."
        elif face_width < 80:
            report.reason = f"Face is too small ({face_width}px wide, need at least 80px)."
        elif brightness < 40:
            report.reason = "Image is too dark for enrollment."
        elif brightness > 235:
            report.reason = "Image is over-exposed."
        elif sharp < 15:
            report.reason = "Image is too blurry."
        else:
            embedding = getattr(primary, "normed_embedding", None)
            if embedding is None:
                report.reason = "Recognition model returned no embedding."
            else:
                report.accepted = True
                report.embedding = np.asarray(embedding, dtype=np.float32)
                # Composite 0..1 quality indicator for operators (not a model output).
                report.quality_score = round(
                    float(
                        0.5 * min(1.0, det_score)
                        + 0.25 * min(1.0, face_width / 200.0)
                        + 0.25 * min(1.0, sharp / 150.0)
                    ),
                    3,
                )
        return report


@dataclass
class _Template:
    person_id: str
    full_name: str
    roll_number: str
    vector: np.ndarray


class FaceMatcher:
    """Cosine-similarity matcher over decrypted templates of authorized people only."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._templates: list[_Template] = []
        self._matrix: np.ndarray | None = None
        self._version = -1
        self.loaded_at: float | None = None

    @property
    def template_count(self) -> int:
        return len(self._templates)

    def load(self, templates: list[tuple[str, str, str, np.ndarray]], version: int) -> None:
        with self._lock:
            self._templates = [
                _Template(pid, name, roll, _normalise(vec)) for pid, name, roll, vec in templates
            ]
            self._matrix = (
                np.stack([t.vector for t in self._templates]) if self._templates else None
            )
            self._version = version
            self.loaded_at = time.time()

    @property
    def version(self) -> int:
        return self._version

    def match(self, embedding: np.ndarray, threshold: float, model_name: str) -> MatchResult:
        with self._lock:
            if self._matrix is None or not self._templates:
                return MatchResult(False, None, None, None, None, threshold, model_name, "no_templates")
            scores = self._matrix @ _normalise(embedding)
            # Best score per person (a person may have several templates).
            best: dict[str, tuple[float, _Template]] = {}
            for score, template in zip(scores.tolist(), self._templates):
                current = best.get(template.person_id)
                if current is None or score > current[0]:
                    best[template.person_id] = (score, template)
            ranked = sorted(best.values(), key=lambda item: item[0], reverse=True)
            top_score, top = ranked[0]
            if top_score >= threshold:
                return MatchResult(
                    True, top.person_id, top.full_name, top.roll_number, float(top_score), threshold, model_name, "matched"
                )
            return MatchResult(False, None, None, None, float(top_score), threshold, model_name, "unknown")


def _normalise(vector: np.ndarray) -> np.ndarray:
    vector = np.asarray(vector, dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(vector))
    return vector / norm if norm > 0 else vector


def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.dot(_normalise(a), _normalise(b)))
