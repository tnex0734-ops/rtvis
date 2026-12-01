"""Per-camera weapon-class analysis stage.

The weapon model (YOLOv8s, ~115 ms per 640 px frame on the reference CPU) is slower than the
person tracker, so in live mode it runs on its own thread: the camera loop hands over at most
one frame every ``weapon_frame_interval`` processed frames and never waits for the result. If
the stage is still busy the frame is dropped (counted in ``frames_dropped``), so a slow model
delays alerts instead of slowing down tracking, the live view or face recognition.

In demo mode the scripted prop boxes from the synthetic scene are applied inline (there is no
model to wait for); the confirmation, cooldown, persistence and overlay logic is identical.
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime
from typing import Any, Callable

import numpy as np

from ..vision.demo import DEMO_MODEL_NAME
from ..vision.detector import VisionUnavailable
from ..vision.registry import VISION
from ..vision.types import Detection
from ..vision.weapons import DEFAULT_WEAPON_CLASSES, WeaponDetector, WeaponTracker
from .event_service import TraceLogger

log = logging.getLogger("rtvis.weapons")


class WeaponStage:
    def __init__(
        self,
        camera_code: str,
        run_id: str,
        logger: TraceLogger,
        mode: str,
        on_alerts: Callable[[int], None] | None = None,
    ) -> None:
        self.camera_code = camera_code
        self.logger = logger
        self.mode = mode
        self.tracker = WeaponTracker(camera_code, run_id)
        self.overlay: list[dict[str, Any]] = []
        self.state = "idle"
        self.message: str | None = None
        self.frames_analysed = 0
        self.frames_dropped = 0
        self.alerts = 0
        self.last_ms: float | None = None
        self._on_alerts = on_alerts
        self._detector: WeaponDetector | None = None
        self._load_failed = False
        self._cond = threading.Condition()
        self._overlay_lock = threading.Lock()
        self._overlay_at = 0.0
        self._pending: tuple[np.ndarray, datetime, dict] | None = None
        self._working = False
        self._stopped = False
        self._thread: threading.Thread | None = None

    # ------------------------------------------------------------ lifecycle

    def load(self) -> bool:
        """Load the shared weapon model (live mode). A failure disables only this stage."""
        if self.mode != "live":
            return True
        if self._detector is not None:
            if self.state == "idle":
                self._set_loaded_state()
            return True
        if self._load_failed:
            self.state = "unavailable"
            return False
        try:
            self._detector = VISION.weapon_detector()
        except VisionUnavailable as exc:
            self._load_failed = True
            self.state = "unavailable"
            self.message = str(exc)
            log.warning("Weapon stage disabled on %s: %s", self.camera_code, exc)
            return False
        self._set_loaded_state()
        return True

    def _set_loaded_state(self) -> None:
        assert self._detector is not None
        self.state = "ready" if self._detector.source == "oiv7" else "reduced"
        self.message = (
            None
            if self._detector.source == "oiv7"
            else "Reduced coverage: COCO fallback model detects knife, scissors and baseball bat only."
        )

    def reset(self, run_id: str) -> None:
        """New stream run (after a reconnect): forget candidates, keep counters."""
        self.tracker = WeaponTracker(self.camera_code, run_id)
        with self._overlay_lock:
            self.overlay = []
            self._overlay_at = 0.0

    def current_overlay(self, max_age_seconds: float = 4.0) -> list[dict[str, Any]]:
        """Thread-safe snapshot of current weapon boxes; expires stale boxes automatically."""
        with self._overlay_lock:
            if self.state in {"disabled", "error", "unavailable"} or not self.overlay:
                return []
            if self._overlay_at > 0 and time.monotonic() - self._overlay_at > max_age_seconds:
                self.overlay = []
                self._overlay_at = 0.0
                return []
            return list(self.overlay)

    def stop(self, timeout: float = 2.0) -> None:
        with self._cond:
            self._stopped = True
            self._pending = None
            self._cond.notify_all()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout)

    def snapshot(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "message": self.message,
            "frames_analysed": self.frames_analysed,
            "frames_dropped": self.frames_dropped,
            "alerts": self.alerts,
            "last_inference_ms": self.last_ms,
        }

    # ------------------------------------------------------------ processing

    def submit(
        self,
        frame: np.ndarray,
        now: datetime,
        settings: dict,
        frame_index: int,
        scripted: list[Detection] | None = None,
    ) -> None:
        """Offer a processed frame. Never blocks the caller on model inference."""
        if not settings.get("weapon_detection_enabled", True):
            if self.state != "disabled":
                self.state, self.message = "disabled", "Weapon-class detection is switched off in Settings."
            with self._overlay_lock:
                self.overlay = []
                self._overlay_at = 0.0
            return
        if self.state == "disabled":
            self.state, self.message = "idle", None
        interval = max(1, int(settings.get("weapon_frame_interval", 3)))
        if (frame_index - 1) % interval != 0:
            return
        if self.mode != "live":
            classes = set(settings.get("weapon_classes") or DEFAULT_WEAPON_CLASSES)
            confidence = float(settings.get("weapon_confidence", 0.25))
            detections = [d for d in (scripted or []) if d.class_name in classes and d.confidence >= confidence]
            self.state = "demo"
            self.message = "DEMO: scripted prop boxes, not model output."
            self._apply(detections, frame, now, settings, DEMO_MODEL_NAME, "demo-script", None)
            return
        if not self.load():
            return
        with self._cond:
            if self._stopped:
                return
            if self._pending is not None or self._working:
                self.frames_dropped += 1
                return
            self._pending = (frame.copy(), now, dict(settings))
            self._cond.notify()
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, name=f"weapons-{self.camera_code}", daemon=True)
            self._thread.start()

    def _loop(self) -> None:
        while True:
            with self._cond:
                while self._pending is None and not self._stopped:
                    self._cond.wait(1.0)
                if self._stopped:
                    return
                job = self._pending
                self._pending = None
                self._working = True
            try:
                frame, now, settings = job  # type: ignore[misc]
                self._analyse(frame, now, settings)
                if self.state == "error":
                    self._set_loaded_state()
            except Exception:  # pragma: no cover - isolation: never kill the camera
                if self.state != "disabled":
                    self.state, self.message = "error", "Could not analyse the latest weapon frame. Retrying."
                log.exception("Weapon analysis failed on %s", self.camera_code)
            finally:
                with self._cond:
                    self._working = False

    def _analyse(self, frame: np.ndarray, now: datetime, settings: dict) -> None:
        detector = self._detector
        if detector is None:
            return
        classes = list(settings.get("weapon_classes") or DEFAULT_WEAPON_CLASSES)
        confidence = float(settings.get("weapon_confidence", 0.25))
        detections, elapsed = detector.detect(frame, confidence, classes)
        alerts = self._apply(detections, frame, now, settings, detector.model_name, detector.source, elapsed)
        VISION.record_weapon_inference(elapsed, alerts)

    def _apply(
        self,
        detections: list[Detection],
        frame: np.ndarray,
        now: datetime,
        settings: dict,
        model_name: str,
        model_source: str,
        elapsed_ms: float | None,
    ) -> int:
        alerts = self.tracker.update(
            detections,
            now,
            min_hits=int(settings.get("weapon_min_hits", 2)),
            cooldown_seconds=float(settings.get("weapon_alert_cooldown_seconds", 30)),
        )
        self.frames_analysed += 1
        if elapsed_ms is not None:
            self.last_ms = round(elapsed_ms, 1)
        height, width = frame.shape[:2]
        overlay = self.tracker.overlay(width, height)
        with self._overlay_lock:
            self.overlay = overlay
            self._overlay_at = time.monotonic()
        if alerts:
            created = self.logger.handle_weapons(
                alerts, frame, settings, model_name=model_name, model_source=model_source
            )
            self.alerts += len(created)
            if self._on_alerts and created:
                self._on_alerts(len(created))
            return len(created)
        return 0
