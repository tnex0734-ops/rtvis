"""Bounded weapon scheduling and camera-timeline regression tests.

These tests deliberately use synthetic detector timing rather than model weights. The
paired cadence test reports the deterministic frame indices admitted by the old
fixed-modulo policy and the new per-epoch policy, while barrier tests exercise delayed
work and lifecycle boundaries without a shared or production database.
"""
from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import numpy as np
import pytest

from app.services import camera_manager
from app.services.camera_manager import CameraWorker
from app.services.weapon_stage import WeaponStage
from app.vision.types import Detection


FRAME = np.zeros((32, 48, 3), dtype=np.uint8)
SETTINGS = {
    "weapon_detection_enabled": True,
    "weapon_confidence": 0.25,
    "weapon_classes": ["knife"],
    "weapon_frame_interval": 3,
    "weapon_min_hits": 2,
    "weapon_alert_cooldown_seconds": 30,
    "store_evidence": False,
}


def _det() -> Detection:
    return Detection("knife", 0.8, (4.0, 4.0, 20.0, 18.0))


def _now(seconds: float) -> datetime:
    return datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=seconds)


class RecordingLogger:
    def __init__(self) -> None:
        self.alerts = []

    def handle_weapons(self, alerts, frame, settings, *, model_name, model_source):
        self.alerts.extend(alerts)
        return [f"event-{len(self.alerts)}"]


class ScriptedDetector:
    model_name = "test-weapon.pt"
    source = "oiv7"

    def __init__(self, *, first_started: threading.Event | None = None, release: threading.Event | None = None):
        self.first_started = first_started
        self.release = release
        self.calls: list[int] = []

    def detect(self, frame, confidence, classes):
        self.calls.append(int(frame[0, 0, 0]))
        if len(self.calls) == 1 and self.first_started is not None:
            self.first_started.set()
            assert self.release is not None
            assert self.release.wait(3.0), "controlled detector was not released"
        return [_det()], 1.0


class RecordingStage(WeaponStage):
    def __init__(self, *args, **kwargs):
        self.admitted_marks: list[int] = []
        super().__init__(*args, **kwargs)

    def _apply(self, detections, frame, now, settings, model_name, model_source, elapsed_ms, *, tracker):
        self.admitted_marks.append(int(frame[0, 0, 0]))
        return super()._apply(
            detections,
            frame,
            now,
            settings,
            model_name,
            model_source,
            elapsed_ms,
            tracker=tracker,
        )


def _frame(mark: int) -> np.ndarray:
    result = FRAME.copy()
    result[0, 0, 0] = mark
    return result


def _wait(predicate, timeout: float = 3.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.005)
    assert predicate(), "timed-out controlled scheduling condition"


def test_paired_cadence_evidence_fast_confirms_without_lowering_limits():
    """Old modulo cadence vs new per-epoch cadence, with identical frame timings."""
    baseline = [frame for frame in range(1, 13) if (frame - 1) % SETTINGS["weapon_frame_interval"] == 0]
    logger = RecordingLogger()
    stage = RecordingStage("CAM", "run", logger, "demo")
    try:
        for frame_index in range(1, 13):
            stage.submit(_frame(frame_index), _now(frame_index), SETTINGS, frame_index, scripted=[_det()])
        assert stage.admitted_marks == [1, 2, 5, 8, 11]
        assert baseline == [1, 4, 7, 10]
        assert stage.admitted_marks[1] < baseline[1]
        assert stage.alerts == 1
        assert len(logger.alerts) == 1
        assert logger.alerts[0].extra["hits"] == 2
        print(f"paired cadence baseline={baseline} new={stage.admitted_marks} confirmation_frame=2")
    finally:
        stage.stop()


def test_busy_stage_keeps_one_latest_pending_slot_and_evicts_older_offer():
    started = threading.Event()
    release = threading.Event()
    detector = ScriptedDetector(first_started=started, release=release)
    logger = RecordingLogger()
    stage = WeaponStage("CAM", "run", logger, "live")
    stage._detector = detector
    stage.state = "ready"
    try:
        stage.submit(_frame(1), _now(1), SETTINGS, 1)
        assert started.wait(1.0)
        stage.submit(_frame(4), _now(4), SETTINGS, 4)  # pending slot
        stage.submit(_frame(7), _now(7), SETTINGS, 7)  # replaces stale pending frame 4
        assert stage.frames_submitted == 3
        assert stage.frames_dropped == 1
        release.set()
        _wait(lambda: stage.frames_analysed == 2)
        assert detector.calls == [1, 7]
    finally:
        release.set()
        stage.stop()


def test_reset_invalidates_delayed_work_and_reenable_replaces_tracker():
    started = threading.Event()
    release = threading.Event()
    detector = ScriptedDetector(first_started=started, release=release)
    logger = RecordingLogger()
    stage = WeaponStage("CAM", "old-run", logger, "live")
    stage._detector = detector
    stage.state = "ready"
    old_tracker = stage.tracker
    try:
        stage.submit(_frame(1), _now(1), SETTINGS, 1)
        assert started.wait(1.0)
        stage.reset("new-run")
        assert stage.tracker is not old_tracker and stage.tracker.run_id == "new-run"
        release.set()
        time.sleep(0.05)
        assert logger.alerts == []
        assert stage.tracker.candidates == {}

        # Disable then enable must also replace the tracker, so a provisional hit
        # from before the toggle cannot become a confirmation after it.
        demo = WeaponStage("DEMO", "run", RecordingLogger(), "demo")
        try:
            demo.submit(_frame(1), _now(1), SETTINGS, 1, scripted=[_det()])
            previous = demo.tracker
            demo.submit(_frame(2), _now(2), {**SETTINGS, "weapon_detection_enabled": False}, 2)
            demo.submit(_frame(3), _now(3), SETTINGS, 3, scripted=[_det()])
            assert demo.tracker is not previous
            assert demo.tracker.candidates[1].hits == 1
            assert demo.alerts == 0
        finally:
            demo.stop()
    finally:
        release.set()
        stage.stop()


def test_stop_drops_delayed_work_without_stale_evidence():
    started = threading.Event()
    release = threading.Event()
    detector = ScriptedDetector(first_started=started, release=release)
    logger = RecordingLogger()
    stage = WeaponStage("CAM", "run", logger, "live")
    stage._detector = detector
    stage.state = "ready"
    stage.submit(_frame(1), _now(1), SETTINGS, 1)
    assert started.wait(1.0)
    stage.stop(timeout=0.05)
    release.set()
    time.sleep(0.05)
    assert logger.alerts == []


def test_natural_end_drain_allows_admitted_work_to_finish():
    started = threading.Event()
    release = threading.Event()
    detector = ScriptedDetector(first_started=started, release=release)
    logger = RecordingLogger()
    stage = WeaponStage("CAM", "run", logger, "live")
    stage._detector = detector
    stage.state = "ready"
    stage.submit(_frame(1), _now(1), SETTINGS, 1)
    assert started.wait(1.0)
    drained: list[bool] = []
    waiter = threading.Thread(target=lambda: drained.append(stage.drain(2.0)))
    waiter.start()
    time.sleep(0.03)
    assert waiter.is_alive(), "drain must wait for the admitted in-flight job"
    release.set()
    waiter.join(2.0)
    assert drained == [True]
    assert stage.frames_analysed == 1
    stage.stop()


def test_upload_weapon_time_uses_source_position_and_keeps_loop_monotonic(monkeypatch):
    class Source:
        def __init__(self):
            self.items = iter([0.0, 0.4, 0.8, 0.1])

        def progress(self):
            return {"position_seconds": next(self.items), "duration_seconds": 1.0}

    worker = object.__new__(CameraWorker)
    worker.spec = SimpleNamespace(source_type="upload")
    worker.source = Source()
    worker._upload_time_origin = None
    worker._upload_last_position = 0.0
    worker._upload_cycle_offset = 0.0
    worker._upload_duration = None
    wall = [_now(100)]
    monkeypatch.setattr(camera_manager, "utcnow", lambda: wall[0])
    times = [worker._frame_time() for _ in range(4)]
    deltas = [(right - left).total_seconds() for left, right in zip(times, times[1:])]
    assert deltas[:2] == [0.4, 0.4]
    assert times == sorted(times)
    assert deltas[2] == 0.3  # 0.8 -> next loop at 1.1 source seconds


@pytest.mark.parametrize('positive,expected_calls,expected_alerts', [
    ({1, 2}, [1, 2, 4], 1),   # brief appearance; latest eligible frame is already clear
    ({1}, [1, 2, 4], 0),      # first hit alone is never a saved alert
    (set(), [1, 4], 0),      # negative primary never spends another pass on the neighbour
])
def test_adjacent_capture_has_to_pass_its_own_inference(positive, expected_calls, expected_alerts):
    entered, resume = threading.Event(), threading.Event()
    class Detector:
        source, model_name = 'oiv7', 'fixture'
        def __init__(self):
            self.calls = []
        def detect(self, frame, confidence, classes):
            idx = int(frame[0, 0, 0])
            self.calls.append(idx)
            if idx == 1:
                entered.set()
                assert resume.wait(3)
            return ([_det()] if idx in positive else []), 1.0
    logger = RecordingLogger()
    stage = WeaponStage('CAM', 'run', logger, 'live')
    detector = Detector()
    setattr(stage, '_detector', detector)  # inject a controlled, non-ML test double
    try:
        stage.submit(_frame(1), _now(0.0), SETTINGS, 1)
        assert entered.wait(2)
        for idx in (2, 3, 4):
            stage.submit(_frame(idx), _now((idx - 1) * 0.1), SETTINGS, idx)
        resume.set()
        assert stage.drain(3)
        assert detector.calls == expected_calls
        assert len(logger.alerts) == expected_alerts
        assert stage.current_overlay() == []  # most recent frame is clear
        if logger.alerts:
            assert logger.alerts[0].time == _now(0.1)
            assert logger.alerts[0].extra['hits'] == 2
    finally:
        resume.set()
        stage.stop()
