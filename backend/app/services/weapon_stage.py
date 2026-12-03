"""Per-camera weapon-class analysis stage.

The weapon model is slower than the person tracker, so live mode runs it on its own
thread. Each camera holds one working frame, the latest eligible pending frame and
at most one nearby independent capture for a possible confirmation. A configured cadence is
kept per stage epoch (rather than modulo the camera's global frame counter), and a
single immediate follow-up is admitted after a first positive observation so a brief
object can reach the existing multi-frame confirmation rule quickly.

A delayed inference is tagged with the epoch and tracker that admitted it.  Reset,
disable and stop invalidate that tag before replacing state, so stale work cannot
update a new run or write evidence after the lifecycle boundary.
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
        self._run_id = run_id
        self.tracker = WeaponTracker(camera_code, run_id)
        self.overlay: list[dict[str, Any]] = []
        self.state = "idle"
        self.message: str | None = None
        self.frames_analysed = 0
        self.frames_dropped = 0
        self.frames_submitted = 0
        self.fast_followups = 0
        self.alerts = 0
        self.last_ms: float | None = None
        self._on_alerts = on_alerts
        self._detector: WeaponDetector | None = None
        self._load_failed = False
        self._cond = threading.Condition()
        self._lifecycle = threading.RLock()
        # Only lifecycle transitions take this gate together with _lifecycle. Normal
        # frame admission and overlay reads never wait on evidence/database writes.
        self._commit_lock = threading.Lock()
        self._overlay_lock = threading.Lock()
        self._overlay_at = 0.0
        # (frame, source/event time, settings snapshot, epoch, source frame index)
        self._pending: tuple[np.ndarray, datetime, dict, int, int] | None = None
        self._neighbor: tuple[np.ndarray, datetime, dict, int, int] | None = None
        self._working_source: tuple[datetime, int, int] | None = None
        self._sample_started = 0.0
        self._working = False
        self._stopped = False
        self._thread: threading.Thread | None = None
        self._epoch = 0
        # Cadence starts at the first offered frame after construction/reset, not at
        # camera frame 1. This avoids a reconnect waiting for the global frame counter
        # to align with weapon_frame_interval.
        self._next_due_frame: int | None = None
        # At most one immediate follow-up is requested for a newly observed candidate.
        # It is never an extra queue: it only changes admission of the next frame.
        self._fast_followup = False

    # ------------------------------------------------------------ lifecycle

    def load(self) -> bool:
        """Load the shared weapon model (live mode). A failure disables only this stage."""
        if self.mode != "live":
            return True
        with self._lifecycle:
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
        """Start a new stream epoch and forget candidates without losing counters."""
        with self._commit_lock, self._lifecycle:
            self._invalidate_epoch()
            self._run_id = run_id
            self.tracker = WeaponTracker(self.camera_code, run_id)
            with self._overlay_lock:
                self.overlay = []
                self._overlay_at = 0.0

    def _invalidate_epoch(self) -> None:
        """Invalidate pending and in-flight results before replacing stage state."""
        self._epoch += 1
        self._fast_followup = False
        self._next_due_frame = None
        with self._cond:
            self._pending = None
            self._neighbor = None
            self._working_source = None
            self._cond.notify_all()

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
        # Taking the lifecycle lock makes stop linearize before a delayed job can
        # enter _apply. If evidence is already being written, stop waits for that
        # one bounded write; ordinary submit/view calls do not take this gate.
        with self._commit_lock, self._lifecycle:
            self._stopped = True
            self._invalidate_epoch()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout)

    def drain(self, timeout: float = 5.0) -> bool:
        """Wait for already-admitted work at a natural source end.

        Unlike :meth:`stop`, this does not invalidate the epoch. It is intentionally
        called only after an upload/demo source reports ``end`` and has a bounded
        wait so a hung model cannot hold completion forever.
        """
        deadline = time.monotonic() + max(0.0, timeout)
        with self._cond:
            while self._pending is not None or self._working:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                self._cond.wait(remaining)
        return True

    def snapshot(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "message": self.message,
            "frames_analysed": self.frames_analysed,
            "frames_dropped": self.frames_dropped,
            "frames_submitted": self.frames_submitted,
            "fast_followups": self.fast_followups,
            "alerts": self.alerts,
            "last_inference_ms": self.last_ms,
        }

    # ------------------------------------------------------------ processing

    @staticmethod
    def _effective_settings(settings: dict) -> dict:
        """Apply safety floors without changing any configured cadence/confidence."""
        effective = dict(settings)
        # A weapon alert always requires temporal confirmation. Settings validation
        # also enforces this, but the stage remains safe for direct callers and old
        # saved snapshots containing the former value 1.
        effective["weapon_min_hits"] = max(2, int(settings.get("weapon_min_hits", 2)))
        return effective

    def submit(
        self,
        frame: np.ndarray,
        now: datetime,
        settings: dict,
        frame_index: int,
        scripted: list[Detection] | None = None,
    ) -> None:
        """Offer a processed frame without waiting for model inference or a DB write."""
        if not settings.get("weapon_detection_enabled", True):
            with self._commit_lock, self._lifecycle:
                if self.state != "disabled":
                    self._invalidate_epoch()
                    self.state, self.message = "disabled", "Weapon-class detection is switched off in Settings."
                with self._overlay_lock:
                    self.overlay = []
                    self._overlay_at = 0.0
            return

        if self.mode != "live":
            epoch = None
            effective: dict | None = None
            detections: list[Detection] = []
            with self._lifecycle:
                if self._stopped:
                    return
                if self.state == "disabled":
                    self._invalidate_epoch()
                    self.tracker = WeaponTracker(self.camera_code, self._run_id)
                    self.state, self.message = "idle", None
                interval = max(1, int(settings.get("weapon_frame_interval", 2)))
                if not self._cadence_due(frame_index):
                    return
                effective = self._effective_settings(settings)
                classes = set(effective.get("weapon_classes") or DEFAULT_WEAPON_CLASSES)
                confidence = float(effective.get("weapon_confidence", 0.25))
                detections = [
                    d for d in (scripted or []) if d.class_name in classes and d.confidence >= confidence
                ]
                self._mark_admitted(frame_index, interval)
                self.state = "demo"
                self.message = "DEMO: scripted prop boxes, not model output."
                epoch = self._epoch
            with self._commit_lock:
                with self._lifecycle:
                    if self._stopped or epoch != self._epoch or effective is None:
                        return
                    alerts = self._apply(
                        detections,
                        frame,
                        now,
                        effective,
                        DEMO_MODEL_NAME,
                        "demo-script",
                        None,
                        tracker=self.tracker,
                    )
                self._persist_alerts(alerts, frame, effective, DEMO_MODEL_NAME, "demo-script")
            return

        if not self.load():
            return
        with self._lifecycle:
            if self._stopped:
                return
            if self.state == "disabled":
                self._invalidate_epoch()
                self.tracker = WeaponTracker(self.camera_code, self._run_id)
                self._set_loaded_state()
            interval = max(1, int(settings.get("weapon_frame_interval", 2)))
            with self._cond:
                job = None
                # Do not wait until inference finishes to obtain the second photo:
                # by then a briefly visible object may already be gone. Keep the
                # first distinct, closely timed capture for this job only. Never
                # run it just because it exists; a real first hit must request it.
                if self._working_source is not None and self._neighbor is None:
                    source_time, epoch, source_index = self._working_source
                    delta = (now - source_time).total_seconds()
                    if epoch == self._epoch and frame_index > source_index and 0.03 <= delta <= 0.5:
                        job = (frame.copy(), now, self._effective_settings(settings), self._epoch, frame_index)
                        self._neighbor = job
                if not self._cadence_due(frame_index):
                    return
                if self._pending is not None:
                    self.frames_dropped += 1
                self._pending = job or (frame.copy(), now, self._effective_settings(settings), self._epoch, frame_index)
                self.frames_submitted += 1
                self._mark_admitted(frame_index, interval)
                should_start = self._thread is None
                if should_start:
                    self._thread = threading.Thread(
                        target=self._loop, name=f"weapons-{self.camera_code}", daemon=True
                    )
                    # Start while holding the condition lock so stop cannot observe
                    # an assigned-but-not-started thread and then miss its work.
                    self._thread.start()
                self._cond.notify()

    def _cadence_due(self, frame_index: int) -> bool:
        return self._fast_followup or self._next_due_frame is None or frame_index >= self._next_due_frame

    def _mark_admitted(self, frame_index: int, interval: int) -> None:
        if self._fast_followup:
            self.fast_followups += 1
            self._fast_followup = False
        self._next_due_frame = frame_index + interval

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
                assert job is not None
                self._working_source = (job[1], job[3], job[4])
                self._sample_started = time.monotonic()
            epoch = -1
            try:
                frame, now, settings, epoch, _index = job
                first_hit = self._analyse(frame, now, settings, epoch)
                with self._lifecycle:
                    if epoch == self._epoch and self.state == "error":
                        self._set_loaded_state()
                    # A neighbour can only be consumed once. Process it immediately
                    # on a new hit, then return to the latest eligible frame. Drop
                    # identical or older pending work; never count a frame twice.
                    with self._cond:
                        neighbor = self._neighbor
                        if (first_hit and neighbor is not None and epoch == self._epoch
                                and not self._stopped and time.monotonic() - self._sample_started <= 1.5):
                            self._fast_followup = False
                            self.fast_followups += 1
                            if self._pending is not None and self._pending[4] <= neighbor[4]:
                                self._pending = None
                            self._working_source = None
                        else:
                            neighbor = None
                        self._neighbor = None
                if neighbor is not None:
                    f2, t2, s2, e2, _ = neighbor
                    self._analyse(f2, t2, s2, e2)
            except Exception:  # pragma: no cover - isolation: never kill the camera
                with self._lifecycle:
                    if epoch == self._epoch and self.state != "disabled":
                        self.state, self.message = "error", "Could not analyse the latest weapon frame. Retrying."
                log.exception("Weapon analysis failed on %s", self.camera_code)
            finally:
                with self._cond:
                    self._neighbor = None
                    self._working_source = None
                    self._working = False
                    self._cond.notify_all()

    def _analyse(self, frame: np.ndarray, now: datetime, settings: dict, epoch: int) -> bool:
        detector = self._detector
        if detector is None:
            return False
        classes = list(settings.get("weapon_classes") or DEFAULT_WEAPON_CLASSES)
        confidence = float(settings.get("weapon_confidence", 0.25))
        detections, elapsed = detector.detect(frame, confidence, classes)
        # Apply state under the short lifecycle lock. The commit gate is held while
        # evidence is written, but ordinary submit/view calls never acquire it; a
        # reset/disable/stop waits for this one commit before invalidating the epoch.
        with self._commit_lock:
            with self._lifecycle:
                if self._stopped or epoch != self._epoch:
                    return False
                prior = set(self.tracker.candidates)
                alerts = self._apply(
                    detections,
                    frame,
                    now,
                    settings,
                    detector.model_name,
                    detector.source,
                    elapsed,
                    tracker=self.tracker,
                )
                VISION.record_weapon_inference(elapsed, len(alerts))
                first_hit = any(k not in prior and c.hits == 1 for k, c in self.tracker.candidates.items())
            self._persist_alerts(alerts, frame, settings, detector.model_name, detector.source)
            return first_hit

    def _apply(
        self,
        detections: list[Detection],
        frame: np.ndarray,
        now: datetime,
        settings: dict,
        model_name: str,
        model_source: str,
        elapsed_ms: float | None,
        *,
        tracker: WeaponTracker,
    ) -> list:
        prior_candidates = set(tracker.candidates)
        alerts = tracker.update(
            detections,
            now,
            min_hits=max(2, int(settings.get("weapon_min_hits", 2))),
            cooldown_seconds=float(settings.get("weapon_alert_cooldown_seconds", 30)),
        )
        self.frames_analysed += 1
        if elapsed_ms is not None:
            self.last_ms = round(elapsed_ms, 1)
        # One fast follow-up is enough to turn the first observation into a
        # multi-frame confirmation. Do not re-arm on every positive frame: doing
        # that would defeat weapon_frame_interval and compete with face recognition.
        # A new candidate can appear alongside an unrelated/expired old one. Use
        # candidate identity, rather than ``not tracker.candidates``, so a brief
        # first observation still gets its one bounded follow-up.
        new_candidate = any(number not in prior_candidates for number in tracker.candidates)
        if detections and new_candidate and not alerts:
            self._fast_followup = True
        height, width = frame.shape[:2]
        overlay = tracker.overlay(width, height)
        with self._overlay_lock:
            self.overlay = overlay
            self._overlay_at = time.monotonic()
        return alerts

    def _persist_alerts(
        self,
        alerts: list,
        frame: np.ndarray,
        settings: dict,
        model_name: str,
        model_source: str,
    ) -> None:
        if not alerts:
            return
        created = self.logger.handle_weapons(
            alerts, frame, settings, model_name=model_name, model_source=model_source
        )
        self.alerts += len(created)
        if self._on_alerts and created:
            self._on_alerts(len(created))
