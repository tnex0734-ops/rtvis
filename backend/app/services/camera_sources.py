"""Camera input sources: server webcam, RTSP/HTTP stream, uploaded video, browser relay, demo."""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path

# Bound RTSP open/read time so an unreachable camera cannot hang a worker forever.
os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp|timeout;6000000")

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from ..security import redact_text  # noqa: E402
from ..vision.demo import DemoScene  # noqa: E402
from ..vision.types import Detection, decode_image  # noqa: E402

VIDEO_EXTENSIONS = {".mp4", ".avi", ".mov", ".mkv", ".webm", ".m4v", ".mpg", ".mpeg"}


class SourceError(RuntimeError):
    pass


@dataclass
class CameraSpec:
    id: str
    camera_code: str
    name: str
    source_type: str
    target: str | int | None
    loop_video: bool
    is_demo: bool


class FrameSource:
    """Base class. ``read`` returns (status, frame) with status ok | wait | end | error."""

    live: bool = True

    def open(self) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    def read(self) -> tuple[str, np.ndarray | None]:  # pragma: no cover - interface
        raise NotImplementedError

    def close(self) -> None:
        pass

    def describe(self) -> dict:
        return {}

    def progress(self) -> dict | None:
        return None  # Live inputs have no playback position.


class OpenCVSource(FrameSource):
    def __init__(self, kind: str, target: str | int, loop_video: bool = True) -> None:
        self.kind = kind
        self.target = target
        self.loop_video = loop_video
        self.cap: cv2.VideoCapture | None = None
        self.live = kind != "upload"
        self.native_fps = 0.0
        self._start = 0.0
        self._frame_pos = 0
        self.width = 0
        self.height = 0
        self._failures = 0
        self.frame_count = 0

    def open(self) -> None:
        if self.kind == "upload":
            path = Path(str(self.target))
            if not path.exists():
                raise SourceError("No video file has been uploaded for this camera.")
            cap = cv2.VideoCapture(str(path))
        elif self.kind == "webcam":
            cap = cv2.VideoCapture(int(self.target))
        else:
            cap = cv2.VideoCapture(str(self.target), cv2.CAP_FFMPEG)
        if not cap or not cap.isOpened():
            label = {"webcam": f"webcam index {self.target}", "upload": "uploaded video"}.get(self.kind, "stream")
            raise SourceError(f"Could not open {label}. Check the device/URL, permissions and network access.")
        try:
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        except Exception:  # pragma: no cover - backend dependent
            pass
        self.cap = cap
        self.native_fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        if not (1.0 <= self.native_fps <= 120.0):
            self.native_fps = 25.0
        self.width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        self.height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        self.frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0) if self.kind == "upload" else 0
        self._start = time.monotonic()
        self._frame_pos = 0

    def read(self) -> tuple[str, np.ndarray | None]:
        if self.cap is None:
            return "error", None
        if self.kind == "upload":
            # Real-time playback: skip frames that inference could not keep up with.
            target = int((time.monotonic() - self._start) * self.native_fps)
            while self._frame_pos < target - 1:
                if not self.cap.grab():
                    break
                self._frame_pos += 1
            ok, frame = self.cap.read()
            self._frame_pos += 1
            if not ok or frame is None:
                if not self.loop_video:
                    return "end", None
                self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                self._start = time.monotonic()
                self._frame_pos = 0
                ok, frame = self.cap.read()
                if not ok:
                    return "error", None
            return "ok", frame
        ok, frame = self.cap.read()
        if not ok or frame is None:
            self._failures += 1
            return ("error", None) if self._failures >= 5 else ("wait", None)
        self._failures = 0
        return "ok", frame

    def close(self) -> None:
        if self.cap is not None:
            self.cap.release()
            self.cap = None

    def describe(self) -> dict:
        return {"width": self.width, "height": self.height, "fps": round(self.native_fps, 2)}

    def progress(self) -> dict | None:
        """Playback position of an uploaded video (None for live sources)."""
        if self.kind != "upload" or self.native_fps <= 0:
            return None
        position = min(self._frame_pos, self.frame_count) if self.frame_count else self._frame_pos
        duration = self.frame_count / self.native_fps if self.frame_count else None
        return {
            "position_seconds": round(position / self.native_fps, 1),
            "duration_seconds": round(duration, 1) if duration else None,
            "percent": round(100.0 * position / self.frame_count, 1) if self.frame_count else None,
            "looping": self.loop_video,
        }


class BrowserRelaySource(FrameSource):
    """Frames captured by an authorized operator's browser (getUserMedia) and relayed via WebSocket."""

    def __init__(self) -> None:
        self._frame: np.ndarray | None = None
        self._seq = 0
        self._read_seq = 0
        self._cond = threading.Condition()
        self.last_push = 0.0

    def open(self) -> None:
        return None

    def wake(self) -> None:
        """Wake readers which are waiting for a frame without consuming one."""
        with self._cond:
            self._cond.notify_all()

    def push(self, jpeg: bytes) -> bool:
        frame = decode_image(jpeg)
        if frame is None:
            return False
        with self._cond:
            self._frame = frame
            self._seq += 1
            self.last_push = time.monotonic()
            self._cond.notify_all()
        return True

    def wait_latest(
        self,
        after_seq: int,
        timeout: float | None = None,
        *,
        not_before: float | None = None,
        stop_event: threading.Event | None = None,
    ) -> tuple[int, np.ndarray] | None:
        """Wait for the newest decoded frame after ``after_seq``.

        The cursor belongs to the caller, so the face loop and a browser weapon
        listener can consume the same bounded latest-frame slot independently.
        ``not_before`` lets a listener sleep on this condition until its cadence
        is due while still returning the newest frame, rather than polling or
        accumulating a queue. The condition is released before returning so
        callers never hold the source lock during resize or inference admission.
        """
        deadline = None if timeout is None else time.monotonic() + max(0.0, timeout)
        with self._cond:
            while True:
                if stop_event is not None and stop_event.is_set():
                    return None
                now = time.monotonic()
                if self._seq > after_seq and (not_before is None or now >= not_before):
                    assert self._frame is not None
                    return self._seq, self._frame
                wait_for: float | None = None
                if deadline is not None:
                    wait_for = max(0.0, deadline - now)
                if not_before is not None:
                    due_in = max(0.0, not_before - now)
                    wait_for = due_in if wait_for is None else min(wait_for, due_in)
                if wait_for == 0.0:
                    return None
                self._cond.wait(wait_for)
                if deadline is not None and time.monotonic() >= deadline:
                    return None

    def read(self) -> tuple[str, np.ndarray | None]:
        result = self.wait_latest(self._read_seq, timeout=1.0)
        if result is None:
            return "wait", None
        seq, frame = result
        self._read_seq = seq
        return "ok", frame

    def close(self) -> None:
        # Browser frames are owned by the relay and need no decoder release, but
        # close must wake a listener so the worker can join it before replacement.
        self.wake()


class DemoSource(FrameSource):
    live = False

    def __init__(self, camera_code: str, roll_numbers: list[str], fps: float = 10.0) -> None:
        self.scene = DemoScene(camera_code, roll_numbers)
        self.fps = fps
        self._start = 0.0
        self.truth: list[Detection] = []
        self.weapon_truth: list[Detection] = []
        self.identities: dict[int, tuple[str | None, float]] = {}

    def open(self) -> None:
        self._start = time.monotonic()

    def read(self) -> tuple[str, np.ndarray | None]:
        frame, self.truth, self.identities = self.scene.render(time.monotonic() - self._start)
        self.weapon_truth = self.scene.weapon_truth
        return "ok", frame

    def describe(self) -> dict:
        return {"width": 960, "height": 540, "fps": self.fps, "synthetic": True}


def build_source(spec: CameraSpec, demo_rolls: list[str] | None = None) -> FrameSource:
    if spec.source_type == "demo":
        return DemoSource(spec.camera_code, demo_rolls or [])
    if spec.source_type == "browser":
        return BrowserRelaySource()
    if spec.target is None or spec.target == "":
        raise SourceError("Camera source is not configured.")
    return OpenCVSource(spec.source_type, spec.target, spec.loop_video)


def test_source(spec: CameraSpec, timeout: float = 10.0) -> dict:
    """Open the source and read a frame on a helper thread with a hard timeout."""
    if spec.source_type == "demo":
        return {"ok": True, "message": "Synthetic demo source is available (DEMO DATA).", "width": 960, "height": 540, "fps": 10.0}
    if spec.source_type == "browser":
        return {
            "ok": True,
            "message": "Browser relay requires an operator to open Live Monitoring and grant camera permission.",
        }
    result: dict = {}

    def attempt() -> None:
        source = None
        try:
            source = build_source(spec)
            source.open()
            status, frame = "wait", None
            for _ in range(10):
                status, frame = source.read()
                if status == "ok":
                    break
            if frame is None:
                result.update(ok=False, message="Source opened but returned no frames.")
            else:
                h, w = frame.shape[:2]
                info = source.describe()
                result.update(ok=True, message="Connection successful.", width=w, height=h, fps=info.get("fps"))
        except SourceError as exc:
            result.update(ok=False, message=str(exc))
        except Exception as exc:  # pragma: no cover - backend specific
            result.update(ok=False, message=redact_text(f"Unexpected error: {exc}"))
        finally:
            if source is not None:
                source.close()

    thread = threading.Thread(target=attempt, daemon=True)
    thread.start()
    thread.join(timeout)
    if thread.is_alive():
        return {"ok": False, "message": f"Timed out after {timeout:.0f}s waiting for the source to respond."}
    return result or {"ok": False, "message": "Connection test did not complete."}


def probe_video_file(path: Path, max_reads: int = 10) -> dict | None:
    """Decode the first frame of an uploaded file. Returns None if it is not decodable video.

    The extension check alone accepts any bytes named ``*.mp4``; decoding a frame here means a
    broken or mislabelled upload is rejected immediately instead of failing when the camera starts.
    """
    cap = cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened():
            return None
        for _ in range(max_reads):
            ok, frame = cap.read()
            if ok and frame is not None and frame.size:
                h, w = frame.shape[:2]
                return {"width": int(w), "height": int(h), "fps": float(cap.get(cv2.CAP_PROP_FPS) or 0.0) or None}
        return None
    finally:
        cap.release()
