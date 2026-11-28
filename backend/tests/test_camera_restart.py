"""Stop then Start straight away must give a fresh worker, never the one that is shutting down."""

from __future__ import annotations

import threading
from types import SimpleNamespace

import pytest

from app.services import camera_manager
from app.services.camera_manager import CameraManager


class SlowStoppingWorker(threading.Thread):
    """Stands in for CameraWorker: keeps running after stop() for ``linger`` seconds (closing tracks etc.)."""

    linger = 0.4

    def __init__(self, spec, manager) -> None:
        super().__init__(daemon=True)
        self.spec = spec
        self.stop_event = threading.Event()
        self._release = threading.Event()

    def stop(self) -> None:
        self.stop_event.set()

    def run(self) -> None:
        self.stop_event.wait()
        self._release.wait(self.linger)


@pytest.fixture
def manager(monkeypatch):
    monkeypatch.setattr(camera_manager, "CameraWorker", SlowStoppingWorker)
    monkeypatch.setattr(camera_manager, "load_spec", lambda camera: SimpleNamespace(id=camera.id))
    monkeypatch.setattr(camera_manager, "get_runtime_settings", lambda: {"processing_enabled": True})
    mgr = CameraManager()
    yield mgr
    for worker in list(mgr._workers.values()):
        worker.stop()
        worker._release.set()


CAMERA = SimpleNamespace(id="cam-1", enabled=True)


def test_start_is_idempotent_while_running(manager):
    first = manager.start(CAMERA)
    assert manager.start(CAMERA) is first


def test_start_right_after_stop_waits_for_the_old_worker_and_starts_a_new_one(manager):
    first = manager.start(CAMERA)
    first.stop()  # what POST /stop does before its join times out; the thread is still winding down
    assert first.is_alive()
    second = manager.start(CAMERA)
    assert second is not first
    assert not first.is_alive()
    assert second.is_alive() and not second.stop_event.is_set()
    assert manager.get(CAMERA.id) is second


def test_start_reports_a_clear_error_when_the_old_worker_will_not_finish(manager, monkeypatch):
    monkeypatch.setattr(SlowStoppingWorker, "linger", 30.0)
    monkeypatch.setattr(CameraManager, "STOP_WAIT_SECONDS", 0.2)
    first = manager.start(CAMERA)
    first.stop()
    with pytest.raises(RuntimeError, match="still stopping"):
        manager.start(CAMERA)
    assert manager.get(CAMERA.id) is first
