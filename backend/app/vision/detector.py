"""YOLOv8 object detection with Ultralytics' ByteTrack integration.

Each camera worker owns its own ``YoloTracker`` instance because Ultralytics keeps the
tracker state on the model predictor; sharing one instance across cameras would mix
track IDs between streams.
"""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

import numpy as np

from .types import Detection, cpu_inference_context

log = logging.getLogger("rtvis.vision.detector")


class VisionUnavailable(RuntimeError):
    """Raised when a model dependency or weight file is not available."""


_load_lock = threading.Lock()


def _resolve_weights(path: Path) -> str:
    if path.exists():
        return str(path)
    # Allow an official model name (e.g. "yolov8n.pt"), which Ultralytics downloads
    # from its official release assets on first use.
    if path.name.startswith(("yolov8", "yolo11", "yolo")) and path.suffix in {".pt", ".onnx"}:
        path.parent.mkdir(parents=True, exist_ok=True)
        return str(path)
    raise VisionUnavailable(f"YOLO weights not found at {path}. Run `python -m app.cli download-models`.")


class YoloTracker:
    def __init__(self, weights: Path, imgsz: int = 640, tracker: str = "bytetrack.yaml", device: str = "cpu") -> None:
        try:
            from ultralytics import YOLO
        except Exception as exc:  # pragma: no cover - environment dependent
            raise VisionUnavailable(f"Ultralytics is not installed: {exc}") from exc
        resolved = _resolve_weights(weights)
        with _load_lock:
            started = time.perf_counter()
            self.model = YOLO(resolved, task="detect")
            log.info("Loaded YOLO model %s in %.0f ms", Path(resolved).name, (time.perf_counter() - started) * 1000)
        self.names: dict[int, str] = dict(self.model.names)
        self.name_to_id = {name: idx for idx, name in self.names.items()}
        self.imgsz = imgsz
        self.tracker = tracker
        self.device = device
        self.model_name = Path(resolved).name

    def class_ids(self, class_names: list[str]) -> list[int]:
        return [self.name_to_id[name] for name in class_names if name in self.name_to_id]

    def track(self, frame: np.ndarray, confidence: float, class_names: list[str]) -> list[Detection]:
        classes = self.class_ids(class_names) or None
        with cpu_inference_context(self.device):
            results = self.model.track(
                frame,
                persist=True,
                tracker=self.tracker,
                conf=confidence,
                classes=classes,
                imgsz=self.imgsz,
                device=self.device,
                verbose=False,
            )
        return self._parse(results)

    def detect(self, frame: np.ndarray, confidence: float, class_names: list[str] | None = None) -> list[Detection]:
        classes = self.class_ids(class_names) if class_names else None
        with cpu_inference_context(self.device):
            results = self.model.predict(
                frame, conf=confidence, classes=classes or None, imgsz=self.imgsz, device=self.device, verbose=False
            )
        return self._parse(results)

    def reset(self) -> None:
        predictor = getattr(self.model, "predictor", None)
        if predictor is not None and getattr(predictor, "trackers", None):
            for tracker in predictor.trackers:
                tracker.reset()

    def _parse(self, results) -> list[Detection]:
        detections: list[Detection] = []
        if not results:
            return detections
        boxes = results[0].boxes
        if boxes is None or len(boxes) == 0:
            return detections
        xyxy = boxes.xyxy.cpu().numpy()
        conf = boxes.conf.cpu().numpy()
        cls = boxes.cls.cpu().numpy().astype(int)
        ids = boxes.id.cpu().numpy().astype(int) if boxes.id is not None else [None] * len(xyxy)
        for box, score, class_id, track_id in zip(xyxy, conf, cls, ids):
            detections.append(
                Detection(
                    class_name=self.names.get(int(class_id), str(class_id)),
                    confidence=float(score),
                    bbox=(float(box[0]), float(box[1]), float(box[2]), float(box[3])),
                    track_id=int(track_id) if track_id is not None else None,
                )
            )
        return detections
