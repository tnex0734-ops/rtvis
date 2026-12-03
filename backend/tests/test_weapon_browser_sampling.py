"""Deterministic browser-frame admission tests.

The source keeps one latest decoded frame, while the face loop and weapon listener
own independent sequence cursors. The listener is deliberately exercised with a
fake stage so no model, database, or production inference is involved.
"""
from __future__ import annotations

import threading
import time
from datetime import datetime, timezone
from types import SimpleNamespace

import cv2
import numpy as np

from app.services import camera_manager
from app.services.camera_manager import CameraWorker
from app.services.camera_sources import BrowserRelaySource


SETTINGS = {
    "processing_enabled": True,
    "weapon_detection_enabled": True,
    "max_processing_fps": 10.0,
    "weapon_frame_interval": 2,
}


def _jpeg(mark: int) -> bytes:
    frame = np.zeros((24, 32, 3), dtype=np.uint8)
    frame[0, 0, 0] = mark
    ok, encoded = cv2.imencode(".png", frame)
    assert ok
    return encoded.tobytes()


def _wait(predicate, timeout: float = 2.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.005)
    assert predicate(), "timed out waiting for browser listener"


class RecordingStage:
    def __init__(self) -> None:
        self.calls: list[tuple[int, int, bool]] = []
        self.stop_calls = 0
        self._lock = threading.Lock()

    def submit(self, frame, now, settings, frame_index, scripted=None) -> None:
        with self._lock:
            self.calls.append((int(frame[0, 0, 0]), frame_index, bool(settings["weapon_detection_enabled"])))

    def stop(self) -> None:
        self.stop_calls += 1


def _worker(source: BrowserRelaySource, stage: RecordingStage) -> CameraWorker:
    worker = object.__new__(CameraWorker)
    worker.source = source
    worker.spec = SimpleNamespace(source_type="browser")  # type: ignore[assignment]
    worker.mode = "live"
    worker.stop_event = threading.Event()
    worker.weapons = stage  # type: ignore[assignment]
    worker._frame_time = lambda: datetime.now(timezone.utc)
    return worker


def _start_listener(worker: CameraWorker, source: BrowserRelaySource):
    stop = threading.Event()
    thread = threading.Thread(
        target=worker._browser_weapon_loop,
        args=(source, stop),
        daemon=True,
    )
    thread.start()
    return stop, thread


def _stop_listener(source: BrowserRelaySource, stop: threading.Event, thread: threading.Thread) -> None:
    stop.set()
    source.wake()
    thread.join(2.0)
    assert not thread.is_alive()


def test_browser_source_has_independent_cursors_without_double_reading():
    source = BrowserRelaySource()
    source.push(_jpeg(1))

    face_result = source.wait_latest(0, timeout=0.1)
    weapon_result = source.wait_latest(0, timeout=0.1)
    assert face_result is not None and weapon_result is not None
    face_seq, face_frame = face_result
    weapon_seq, weapon_frame = weapon_result
    assert face_seq == weapon_seq == 1
    assert int(face_frame[0, 0, 0]) == int(weapon_frame[0, 0, 0]) == 1

    assert source.wait_latest(face_seq, timeout=0) is None
    assert source.wait_latest(weapon_seq, timeout=0) is None

    source.push(_jpeg(2))
    next_face = source.wait_latest(face_seq, timeout=0.1)
    next_weapon = source.wait_latest(weapon_seq, timeout=0.1)
    assert next_face is not None and next_weapon is not None
    assert next_face[0] == next_weapon[0] == 2
    assert int(next_face[1][0, 0, 0]) == int(next_weapon[1][0, 0, 0]) == 2


def test_stalled_face_path_still_offers_fresh_browser_frames_once_and_bounded(monkeypatch):
    source = BrowserRelaySource()
    stage = RecordingStage()
    worker = _worker(source, stage)
    monkeypatch.setattr(camera_manager, "get_runtime_settings", lambda: dict(SETTINGS))
    stop, thread = _start_listener(worker, source)
    try:
        # The face path can now remain stalled after this first capture; the
        # listener receives it without sharing the face loop's read cursor.
        source.push(_jpeg(1))
        _wait(lambda: len(stage.calls) == 1)
        time.sleep(0.12)
        assert len(stage.calls) == 1, "same captured frame was submitted twice"

        # Simulate a 120 fps browser burst. Latest-frame replacement plus the
        # configured 10 fps gate keeps offers bounded and never duplicates a seq.
        for mark in range(2, 31):
            source.push(_jpeg(mark))
        time.sleep(0.12)
        source.push(_jpeg(31))
        _wait(lambda: len(stage.calls) >= 2)
        time.sleep(0.12)
        assert len(stage.calls) <= 4
        marks = [mark for mark, _index, _enabled in stage.calls]
        assert len(marks) == len(set(marks))
        indices = [index for _mark, index, _enabled in stage.calls]
        assert indices == list(range(1, len(indices) + 1))
    finally:
        _stop_listener(source, stop, thread)


def test_browser_listener_disable_reenable_and_global_kill_are_lifecycle_safe(monkeypatch):
    source = BrowserRelaySource()
    stage = RecordingStage()
    worker = _worker(source, stage)
    runtime = dict(SETTINGS)
    monkeypatch.setattr(camera_manager, "get_runtime_settings", lambda: dict(runtime))
    stop, thread = _start_listener(worker, source)
    try:
        source.push(_jpeg(1))
        _wait(lambda: len(stage.calls) == 1)

        runtime["weapon_detection_enabled"] = False
        source.push(_jpeg(2))
        _wait(lambda: len(stage.calls) == 2)
        assert stage.calls[-1][2] is False
        source.push(_jpeg(3))
        time.sleep(0.12)
        assert len(stage.calls) == 2, "disabled stage should not receive every browser frame"

        runtime["weapon_detection_enabled"] = True
        source.push(_jpeg(4))
        _wait(lambda: len(stage.calls) == 3)
        assert stage.calls[-1][2] is True

        runtime["processing_enabled"] = False
        source.push(_jpeg(5))
        _wait(lambda: stage.stop_calls == 1)
        thread.join(2.0)
        assert not thread.is_alive()
    finally:
        _stop_listener(source, stop, thread)
