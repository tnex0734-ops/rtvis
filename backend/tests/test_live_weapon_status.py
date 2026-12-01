"""The personal camera must not silently stop showing analysis after a toggle or worker restart."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import numpy as np
import pytest
from fastapi import WebSocketDisconnect

from app.api import ws
from app.database import utcnow
from app.services.event_service import TraceLogger
from app.services.weapon_stage import WeaponStage
from app.vision.detector import VisionUnavailable


@pytest.mark.parametrize("source,expected", [("oiv7", "ready"), ("coco", "reduced"), (None, "unavailable")])
def test_detector_status_returns_after_switching_back_on(monkeypatch, source, expected):
    detector = Mock(source=source)
    detector.detect.return_value = ([], 1.0)
    factory = Mock(return_value=detector) if source else Mock(side_effect=VisionUnavailable("Model unavailable"))
    monkeypatch.setattr("app.services.weapon_stage.VISION.weapon_detector", factory)
    stage = WeaponStage("LOCAL", "test", TraceLogger("local", "LOCAL", "live"), "live")
    frame = np.zeros((40, 40, 3), dtype=np.uint8)
    try:
        stage.load()
        assert stage.snapshot()["state"] == expected
        stage.submit(frame, utcnow(), {"weapon_detection_enabled": False}, 1)
        assert stage.snapshot()["state"] == "disabled" and not stage.current_overlay()
        stage.submit(frame, utcnow(), {"weapon_detection_enabled": True}, 1)
        assert stage.snapshot()["state"] == expected
        factory.assert_called_once()
    finally:
        stage.stop()


def test_open_viewer_receives_first_frame_of_a_restarted_camera(monkeypatch):
    """The long-lived socket must not wait for a new worker to exceed the old sequence number."""
    first, second = Mock(), Mock()
    for worker, seq in [(first, 200), (second, 1)]:
        worker.is_alive.return_value = True
        worker.wait_frame.return_value = SimpleNamespace(seq=seq, meta={}, jpeg=b"frame")
    monkeypatch.setattr(ws.CAMERAS, "get", Mock(side_effect=[first, second]))
    monkeypatch.setattr(ws, "_authenticate", AsyncMock(return_value=object()))
    socket = AsyncMock()
    socket.send_bytes.side_effect = [None, WebSocketDisconnect()]
    asyncio.run(ws.camera_stream(socket, "same-id"))
    first.wait_frame.assert_called_once_with(0, 1.5)
    second.wait_frame.assert_called_once_with(0, 1.5)
