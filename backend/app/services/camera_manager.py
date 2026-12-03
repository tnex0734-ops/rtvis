"""Camera workers: capture -> detect/track -> face analysis -> weapon check -> events -> live stream.

Each enabled camera runs in its own thread, isolated from API request handling, so a
failing camera cannot crash the API. Workers publish the most recent JPEG frame plus
overlay metadata (boxes, labels, confidences, track IDs, identities) to authenticated
WebSocket subscribers.
"""

from __future__ import annotations

import logging
import secrets
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import numpy as np

from ..config import get_settings
from ..database import SessionLocal, utcnow
from ..models import Camera, Person
from ..security import decrypt_text, redact_text
from ..settings_store import get_runtime_settings
from ..vision.demo import DEMO_MODEL_NAME
from ..vision.detector import VisionUnavailable
from ..vision.registry import VISION
from ..vision.tracker import TrackManager
from ..vision.types import FaceObservation, MatchResult, encode_jpeg, person_head_crop, resize_max_width
from .camera_sources import BrowserRelaySource, CameraSpec, DemoSource, FrameSource, SourceError, build_source
from .event_service import TraceLogger
from .evidence import BUS
from .weapon_stage import WeaponStage

log = logging.getLogger("rtvis.camera")

MAX_FACES_PER_FRAME = 5
STREAM_MAX_WIDTH = 960
TERMINAL_STATES = frozenset({"completed", "error", "stopped"})
# How long a finished video waits for its queued events to be written before reporting "completed".
FINAL_WRITE_SECONDS = 120.0
WEAPON_DRAIN_SECONDS = 5.0


@dataclass
class LiveFrame:
    seq: int
    jpeg: bytes
    meta: dict[str, Any]


@dataclass
class WorkerStats:
    state: str = "starting"
    message: str | None = None
    started_at: datetime | None = None
    frames_processed: int = 0
    fps: float | None = None
    latency_ms: float | None = None
    active_tracks: int = 0
    counts: dict[str, int] = field(default_factory=dict)
    last_frame_at: float | None = None
    progress: dict[str, Any] | None = None


def load_spec(camera: Camera) -> CameraSpec:
    target: str | int | None = None
    if camera.source_uri_encrypted:
        raw = decrypt_text(camera.source_uri_encrypted)
        target = int(raw) if camera.source_type == "webcam" else raw
    return CameraSpec(
        id=camera.id,
        camera_code=camera.camera_code,
        name=camera.name,
        source_type=camera.source_type,
        target=target,
        loop_video=camera.loop_video,
        is_demo=camera.is_demo or camera.source_type == "demo",
    )


class CameraWorker(threading.Thread):
    def __init__(self, spec: CameraSpec, manager: "CameraManager") -> None:
        super().__init__(name=f"camera-{spec.camera_code}", daemon=True)
        self.spec = spec
        self.manager = manager
        self.stop_event = threading.Event()
        self.run_id = secrets.token_hex(3)
        self.mode = "demo" if spec.is_demo else "live"
        self.tracks = TrackManager(spec.camera_code, self.run_id)
        self.logger = TraceLogger(spec.id, spec.camera_code, self.mode)
        self.stats = WorkerStats(started_at=utcnow())
        self.source: FrameSource | None = None
        self._frame_lock = threading.Condition()
        self._latest: LiveFrame | None = None
        self._seq = 0
        self._times: deque[float] = deque(maxlen=30)
        self._latencies: deque[float] = deque(maxlen=30)
        self._frame_index = 0
        self._demo_people: dict[str, tuple[str, str, str]] = {}
        # Upload event times follow source playback position, anchored to the first
        # processed frame. The cycle fields keep looped uploads chronological.
        self._upload_time_origin: datetime | None = None
        self._upload_last_position = 0.0
        self._upload_cycle_offset = 0.0
        self._upload_duration: float | None = None
        self.weapons = WeaponStage(spec.camera_code, self.run_id, self.logger, self.mode, self._count_weapon_alerts)
        self._browser_weapon_lock = threading.Lock()
        self._browser_weapon_stop: threading.Event | None = None
        self._browser_weapon_thread: threading.Thread | None = None

    def _count_weapon_alerts(self, created: int) -> None:
        self.stats.counts["weapon_detected"] = self.stats.counts.get("weapon_detected", 0) + created

    # ------------------------------------------------------------ public

    def stop(self) -> None:
        self.stop_event.set()
        with self._frame_lock:
            self._frame_lock.notify_all()
        # A browser listener waits on the source condition rather than polling;
        # wake it immediately so _process_stream can join it before replacement.
        source = self.source
        if isinstance(source, BrowserRelaySource):
            with self._browser_weapon_lock:
                if self._browser_weapon_stop is not None:
                    self._browser_weapon_stop.set()
            source.wake()

    def latest(self) -> LiveFrame | None:
        return self._latest

    def wait_frame(self, after_seq: int, timeout: float = 2.0) -> LiveFrame | None:
        with self._frame_lock:
            if self._latest is None or self._latest.seq <= after_seq:
                self._frame_lock.wait(timeout)
            frame = self._latest
        if frame is None or frame.seq <= after_seq:
            return None
        return frame

    def push_browser_frame(self, jpeg: bytes) -> bool:
        if isinstance(self.source, BrowserRelaySource):
            return self.source.push(jpeg)
        return False

    def snapshot(self) -> dict[str, Any]:
        s = self.stats
        return {
            # A terminal state is published from inside the worker thread just before it exits, so
            # "alive" alone would announce e.g. {"state": "completed", "running": true} as the last
            # bus message and the UI would keep showing a Stop button for a finished video.
            "running": self.is_alive() and not self.stop_event.is_set() and s.state not in TERMINAL_STATES,
            "state": s.state,
            "message": s.message,
            "fps": s.fps,
            "latency_ms": s.latency_ms,
            "frames_processed": s.frames_processed,
            "active_tracks": s.active_tracks,
            "mode": self.mode,
            "started_at": s.started_at.isoformat() if s.started_at else None,
            "counts": dict(s.counts),
            "progress": dict(s.progress) if s.progress else None,
            "weapon": self.weapons.snapshot(),
        }

    # ------------------------------------------------------------ lifecycle

    def _set_state(self, state: str, message: str | None = None, *, persist: bool = True) -> None:
        changed = state != self.stats.state or message != self.stats.message
        self.stats.state = state
        self.stats.message = redact_text(message) if message else None
        if not changed:
            return
        if persist:
            status = {
                "running": "online",
                "connecting": "connecting",
                "loading_models": "connecting",
                "reconnecting": "reconnecting",
                "error": "error",
                "completed": "offline",
                "stopped": "offline",
                "waiting_for_browser": "connecting",
            }.get(state, state)
            try:
                with SessionLocal() as db:
                    camera = db.get(Camera, self.spec.id)
                    if camera is not None:
                        camera.status = status
                        camera.last_error = self.stats.message if state in {"error", "reconnecting"} else None
                        if state == "running":
                            camera.last_seen_at = utcnow()
                        db.commit()
            except Exception:  # pragma: no cover - db contention
                log.exception("Could not persist camera status")
        BUS.publish({"type": "camera_status", "camera_id": self.spec.id, "data": self.snapshot()})
        if state in {"error", "reconnecting"}:
            log.warning("Camera %s %s: %s", self.spec.camera_code, state, self.stats.message)
        else:
            log.info("Camera %s state=%s", self.spec.camera_code, state)

    def run(self) -> None:  # noqa: C901 - main loop is intentionally linear
        tracker = None
        try:
            if self.mode == "live":
                self._set_state("loading_models", "Loading YOLOv8 and InsightFace models")
                tracker = VISION.new_tracker()
                VISION.face_analyzer()
                VISION.get_matcher()
                if get_runtime_settings().get("weapon_detection_enabled", True):
                    self._set_state("loading_models", "Loading the weapon-class model")
                    self.weapons.load()  # failure disables only the weapon stage
            else:
                self._load_demo_people()
            reconnect_delay = get_settings().camera_reconnect_seconds
            while not self.stop_event.is_set():
                try:
                    self._set_state("connecting", "Opening source")
                    self.source = build_source(self.spec, list(self._demo_people))
                    self.source.open()
                    self._reset_upload_clock()
                except SourceError as exc:
                    if self.spec.source_type == "upload":
                        self._set_state("error", str(exc))
                        return
                    self._set_state("reconnecting", f"{exc} Retrying in {reconnect_delay:.0f}s.")
                    self.stop_event.wait(reconnect_delay)
                    continue
                if isinstance(self.source, BrowserRelaySource):
                    self._set_state("waiting_for_browser", "Waiting for frames from the operator's browser")
                outcome = self._process_stream(tracker)
                self._close_tracks()
                if self.source is not None:
                    self.source.close()
                if outcome == "end":
                    # Results pages read the database: only report "completed" once every queued
                    # event of this video has been written.
                    self._set_state("running", "Saving the last results")
                    # A final upload frame may already be in the bounded weapon
                    # slot. Let that admitted work finish before the event writer
                    # flush and completed status; explicit stop/reset paths do not
                    # use this drain and continue to invalidate stale work.
                    if not self.weapons.drain(WEAPON_DRAIN_SECONDS):
                        log.warning("Camera %s: weapon work still pending at natural end", self.spec.camera_code)
                    if not self.logger.flush(timeout=FINAL_WRITE_SECONDS):
                        log.warning("Camera %s: results still being saved after %.0fs", self.spec.camera_code, FINAL_WRITE_SECONDS)
                    self._set_state("completed", "Video file finished.")
                    return
                if outcome == "stopped":
                    break
                if tracker is not None:
                    tracker.reset()
                new_run = self.run_id + "r" + secrets.token_hex(1)
                self.tracks = TrackManager(self.spec.camera_code, new_run)
                self.weapons.reset(new_run)
                self._set_state("reconnecting", f"Stream interrupted. Reconnecting in {reconnect_delay:.0f}s.")
                self.stop_event.wait(reconnect_delay)
        except VisionUnavailable as exc:
            self._set_state("error", str(exc))
        except Exception as exc:  # pragma: no cover - last-resort isolation
            log.exception("Camera worker %s crashed", self.spec.camera_code)
            self._set_state("error", f"Worker error: {exc}")
        finally:
            self.weapons.stop()
            self._close_tracks()
            if self.source is not None:
                self.source.close()
            if not self.logger.flush(timeout=10.0):
                log.warning("Camera %s: last heartbeat still being written at shutdown", self.spec.camera_code)
            if self.stats.state not in {"error", "completed"}:
                self._set_state("stopped", None)
            self.manager._worker_finished(self)

    def _close_tracks(self) -> None:
        events = self.tracks.close_all(datetime.now(timezone.utc))
        if events:
            self.logger.submit(events, None, get_runtime_settings())

    def _load_demo_people(self) -> None:
        with SessionLocal() as db:
            people = (
                db.query(Person)
                .filter(
                    Person.is_synthetic.is_(True),
                    Person.authorization_status == "authorized",
                    Person.is_active.is_(True),
                )
                .all()
            )
            self._demo_people = {p.roll_number: (p.id, p.full_name, p.roll_number) for p in people}

    # ------------------------------------------------------------ processing

    def _process_stream(self, tracker) -> str:
        self._start_browser_weapon_listener()
        try:
            return self._process_stream_loop(tracker)
        finally:
            # The source is closed by run() only after this join. No old browser
            # cursor can submit into a replacement stream epoch.
            self._stop_browser_weapon_listener()

    def _start_browser_weapon_listener(self) -> None:
        source = self.source
        if self.mode != "live" or not isinstance(source, BrowserRelaySource):
            return
        if self.stop_event.is_set():
            return
        with self._browser_weapon_lock:
            if self._browser_weapon_thread is not None and self._browser_weapon_thread.is_alive():
                return
            stop = threading.Event()
            listener = threading.Thread(
                target=self._browser_weapon_loop,
                args=(source, stop),
                name=f"browser-weapons-{self.spec.camera_code}",
                daemon=True,
            )
            self._browser_weapon_stop = stop
            self._browser_weapon_thread = listener
            listener.start()

    def _stop_browser_weapon_listener(self) -> None:
        with self._browser_weapon_lock:
            stop = self._browser_weapon_stop
            listener = self._browser_weapon_thread
        if stop is None or listener is None:
            return
        stop.set()
        source = self.source
        if isinstance(source, BrowserRelaySource):
            source.wake()
        if listener is not threading.current_thread():
            listener.join()
        with self._browser_weapon_lock:
            if self._browser_weapon_thread is listener:
                self._browser_weapon_thread = None
                self._browser_weapon_stop = None

    def _browser_weapon_loop(self, source: BrowserRelaySource, stop: threading.Event) -> None:
        """Admit browser frames to weapons independently from person/face work.

        ``source.wait_latest`` owns the condition wait and keeps only its newest
        decoded frame. The listener's local cursor prevents double-reading while
        max_processing_fps bounds offers; WeaponStage then applies its own
        weapon_frame_interval and one-pending-slot budget.
        """
        cursor = 0
        offer_index = 0
        next_due = 0.0
        weapon_enabled: bool | None = None
        while not stop.is_set() and not self.stop_event.is_set():
            settings = get_runtime_settings()
            if not settings.get("processing_enabled", True):
                # Invalidate any delayed weapon result immediately. Leave the
                # camera loop to publish the normal kill-switch state once its
                # current face operation returns.
                self.weapons.stop()
                return
            max_fps = max(1.0, float(settings.get("max_processing_fps", 10.0)))
            result = source.wait_latest(
                cursor,
                timeout=1.0,
                not_before=next_due if next_due > time.monotonic() else None,
                stop_event=stop,
            )
            if result is None:
                continue
            cursor, frame = result
            # Re-read settings after the condition wait so a runtime cadence or
            # disable change takes effect on the very next admitted frame.
            settings = get_runtime_settings()
            if not settings.get("processing_enabled", True):
                self.weapons.stop()
                return
            now_mono = time.monotonic()
            max_fps = max(1.0, float(settings.get("max_processing_fps", max_fps)))
            next_due = now_mono + 1.0 / max_fps
            offer_index += 1
            enabled = bool(settings.get("weapon_detection_enabled", True))
            if not enabled:
                if weapon_enabled is not False:
                    self.weapons.submit(frame, self._frame_time(), settings, offer_index)
                weapon_enabled = False
                continue
            weapon_enabled = True
            normalized, _ = resize_max_width(frame, 1280)
            self.weapons.submit(normalized, self._frame_time(), settings, offer_index)

    def _process_stream_loop(self, tracker) -> str:
        assert self.source is not None
        running_announced = False
        while not self.stop_event.is_set():
            settings = get_runtime_settings()
            if not settings.get("processing_enabled", True):
                self._set_state("stopped", "Processing disabled by the global kill switch.")
                return "stopped"
            min_interval = 1.0 / max(1.0, float(settings.get("max_processing_fps", 10.0)))
            loop_start = time.monotonic()
            status, frame = self.source.read()
            if status == "end":
                if self.stats.progress:
                    self.stats.progress = {**self.stats.progress, "percent": 100.0}
                return "end"
            if status == "error":
                return "error"
            if status == "wait" or frame is None:
                if isinstance(self.source, BrowserRelaySource) and self.source.last_push and time.monotonic() - self.source.last_push > 10:
                    self._set_state("waiting_for_browser", "Browser stream paused")
                continue
            if not running_announced or self.stats.state != "running":
                self._set_state("running", None)
                running_announced = True
            frame, _ = resize_max_width(frame, 1280)
            started = time.perf_counter()
            self._process_frame(frame, tracker, settings)
            latency = (time.perf_counter() - started) * 1000
            self._latencies.append(latency)
            now_mono = time.monotonic()
            self._times.append(now_mono)
            self.stats.frames_processed += 1
            self.stats.last_frame_at = now_mono
            if len(self._times) >= 2:
                span = self._times[-1] - self._times[0]
                self.stats.fps = round((len(self._times) - 1) / span, 2) if span > 0 else None
            self.stats.latency_ms = round(sum(self._latencies) / len(self._latencies), 1)
            self.stats.progress = self.source.progress()
            elapsed = time.monotonic() - loop_start
            if elapsed < min_interval:
                self.stop_event.wait(min_interval - elapsed)
        return "stopped"

    def _reset_upload_clock(self) -> None:
        self._upload_time_origin = None
        self._upload_last_position = 0.0
        self._upload_cycle_offset = 0.0
        self._upload_duration = None

    def _frame_time(self) -> datetime:
        """Return a weapon event time without using delayed inference completion time.

        Uploads are anchored to wall-clock UTC at the first processed frame, then
        advance by ``progress()['position_seconds']``. This preserves the existing
        datetime API while making delayed weapon events refer to source time. Face
        and tracking events continue to use their existing wall-clock timestamps.
        Live and demo weapon inputs retain current wall-clock semantics.
        """
        wall_now = utcnow()
        if self.spec.source_type != "upload" or self.source is None:
            return wall_now
        progress = self.source.progress() or {}
        try:
            position = max(0.0, float(progress.get("position_seconds") or 0.0))
        except (TypeError, ValueError):
            return wall_now
        duration = progress.get("duration_seconds")
        try:
            if duration is not None:
                self._upload_duration = max(0.0, float(duration))
        except (TypeError, ValueError):
            pass
        # Looping uploads are the only supported source transition that moves
        # backward. Add one duration so event ordering remains chronological.
        if self._upload_time_origin is not None and position + 0.05 < self._upload_last_position:
            self._upload_cycle_offset += self._upload_duration or self._upload_last_position
        logical_position = self._upload_cycle_offset + position
        if self._upload_time_origin is None:
            self._upload_time_origin = wall_now - timedelta(seconds=logical_position)
        self._upload_last_position = position
        return self._upload_time_origin + timedelta(seconds=logical_position)

    def _process_frame(self, frame: np.ndarray, tracker, settings: dict) -> None:
        now = datetime.now(timezone.utc)
        weapon_now = self._frame_time()
        self._frame_index += 1
        if self.mode == "live" and self.spec.source_type != "browser":
            # Nonblocking admission happens before the synchronous person/face
            # path, so a first weapon observation is not delayed by recognition.
            # The stage owns a one-working/one-pending budget and configured
            # cadence, so this cannot create an inference queue or block faces.
            self.weapons.submit(frame, weapon_now, settings, self._frame_index)
        classes = list(settings.get("object_classes") or ["person"])
        if self.mode == "live":
            detections = tracker.track(frame, float(settings["detection_confidence"]), classes)
        else:
            assert isinstance(self.source, DemoSource)
            detections = [d for d in self.source.truth if d.class_name in classes]
        events = self.tracks.update(
            detections,
            now,
            min_track_frames=int(settings["min_track_frames"]),
            track_ttl_seconds=float(settings["track_ttl_seconds"]),
        )
        cache_seconds = float(settings["identity_cache_seconds"])
        candidates = self.tracks.face_candidates(
            self._frame_index,
            frame_skip=int(settings["frame_skip"]),
            cache_seconds=cache_seconds,
            limit=MAX_FACES_PER_FRAME,
        )
        threshold = float(settings["recognition_threshold"])
        for state in candidates:
            if self.mode == "live":
                observation, match = self._recognize_live(frame, state.bbox, settings, threshold)
            else:
                observation, match = self._recognize_demo(state.track_id, state.bbox, threshold)
            events.extend(
                self.tracks.apply_face(
                    state, observation, match, now, self._frame_index, cache_seconds=cache_seconds
                )
            )
        if self.mode == "live" and self.spec.source_type == "browser":
            for state in self.tracks.face_box_refresh_candidates(
                self._frame_index,
                frame_skip=int(settings["frame_skip"]),
                cache_seconds=cache_seconds,
                limit=MAX_FACES_PER_FRAME,
            ):
                observation = self._detect_face_box(frame, state.bbox, settings)
                if state.confirmed:
                    state.last_face_check_frame = self._frame_index
                state.last_face_bbox = observation.face_bbox if observation.found else None
        fallback_overlays: list[dict[str, Any]] = []
        if (
            self.mode == "live"
            and self.spec.source_type == "browser"
            and not any(d.class_name == "person" for d in detections)
            and (self._frame_index - 1) % max(1, int(settings["frame_skip"])) == 0
        ):
            fallback_overlays = self._direct_face_overlays(frame, settings, threshold)
        if events:
            self.logger.submit(events, frame, settings)  # written by the camera's background writer
            for event in events:
                if event.kind in {"track_entered", "object_detected", "face_recognized", "face_unknown"}:
                    self.stats.counts[event.kind] = self.stats.counts.get(event.kind, 0) + 1
        scripted = self.source.weapon_truth if isinstance(self.source, DemoSource) else None
        if self.mode != "live":
            self.weapons.submit(frame, weapon_now, settings, self._frame_index, scripted=scripted)
        self.logger.heartbeat(list(self.tracks.tracks.values()))
        self.stats.active_tracks = sum(1 for t in self.tracks.tracks.values() if t.confirmed and not t.missing)
        self._publish_frame(frame, detections, cache_seconds, threshold, fallback_overlays)

    def _detect_face_box(self, frame, bbox, settings) -> FaceObservation:
        analyzer = VISION.face_analyzer()
        crop, offset = person_head_crop(frame, bbox)
        return analyzer.analyze_crop(
            crop,
            offset,
            min_face=int(settings["face_min_size"]),
            low_light=bool(settings["low_light_enhancement"]),
            low_light_threshold=float(settings["low_light_brightness_threshold"]),
            extract_embedding=False,
        )

    def _direct_face_overlays(self, frame: np.ndarray, settings: dict, threshold: float) -> list[dict[str, Any]]:
        """Provisional visual-only face overlays when YOLO misses a close-up person body."""
        height, width = frame.shape[:2]
        if height <= 0 or width <= 0:
            return []
        analyzer = VISION.face_analyzer()
        matcher = VISION.get_matcher()
        min_face = int(settings["face_min_size"])
        faces = analyzer.faces(frame, det_size=320)
        items: list[dict[str, Any]] = []
        for face in faces[:MAX_FACES_PER_FRAME]:
            fx1, fy1, fx2, fy2 = (float(v) for v in face.bbox)
            if (fx2 - fx1) < min_face:
                continue
            norm_box = [
                round(max(0.0, fx1 / width), 4),
                round(max(0.0, fy1 / height), 4),
                round(min(1.0, fx2 / width), 4),
                round(min(1.0, fy2 / height), 4),
            ]
            emb = getattr(face, "normed_embedding", None)
            match = matcher.match(np.asarray(emb, dtype=np.float32), threshold, analyzer.model_name) if emb is not None else None
            item: dict[str, Any] = {
                "class": "person",
                "confidence": round(float(face.det_score), 3),
                "bbox": norm_box,
                "face_bbox": norm_box,
                "track_id": None,
                "track_number": None,
                "confirmed": False,
                "identity_status": "matched" if (match and match.matched) else "unknown",
            }
            if match and match.matched:
                item["identity"] = {
                    "person_id": match.person_id,
                    "name": match.full_name,
                    "roll_number": match.roll_number,
                    "similarity": round(match.similarity or 0.0, 3),
                }
            items.append(item)
        return items

    def _recognize_live(self, frame, bbox, settings, threshold) -> tuple[FaceObservation, MatchResult | None]:
        analyzer = VISION.face_analyzer()
        crop, offset = person_head_crop(frame, bbox)
        observation = analyzer.analyze_crop(
            crop,
            offset,
            min_face=int(settings["face_min_size"]),
            low_light=bool(settings["low_light_enhancement"]),
            low_light_threshold=float(settings["low_light_brightness_threshold"]),
        )
        if not observation.found or observation.embedding is None:
            return observation, None
        match = VISION.get_matcher().match(observation.embedding, threshold, analyzer.model_name)
        return observation, match

    def _recognize_demo(self, track_id: int, bbox, threshold: float) -> tuple[FaceObservation, MatchResult]:
        """Scripted DEMO identity: never model output; the threshold rule is still applied."""
        assert isinstance(self.source, DemoSource)
        roll, similarity = self.source.identities.get(track_id, (None, 0.2))
        x1, y1, x2, _ = bbox
        width = x2 - x1
        face_box = (x1 + width * 0.25, y1, x2 - width * 0.25, y1 + width * 0.6)
        observation = FaceObservation(
            found=True, embedding=None, det_score=None, face_width=int(width * 0.5), face_bbox=face_box, brightness=None
        )
        person = self._demo_people.get(roll) if roll else None
        if person and similarity >= threshold:
            return observation, MatchResult(True, person[0], person[1], person[2], similarity, threshold, DEMO_MODEL_NAME, "matched")
        return observation, MatchResult(False, None, None, None, similarity, threshold, DEMO_MODEL_NAME, "unknown")

    def _publish_frame(
        self,
        frame: np.ndarray,
        detections,
        cache_seconds: float,
        threshold: float,
        extra_overlays: list[dict[str, Any]] | None = None,
    ) -> None:
        small, _ = resize_max_width(frame, STREAM_MAX_WIDTH)
        try:
            jpeg = encode_jpeg(small, 72)
        except ValueError:
            return
        height, width = frame.shape[:2]
        meta = {
            "camera_id": self.spec.id,
            "camera_code": self.spec.camera_code,
            "mode": self.mode,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "width": width,
            "height": height,
            "fps": self.stats.fps,
            "latency_ms": self.stats.latency_ms,
            "frames_processed": self.stats.frames_processed,
            "active_tracks": self.stats.active_tracks,
            "threshold": threshold,
            "detections": self.tracks.overlay(detections, width, height, cache_seconds)
            + (extra_overlays or [])
            + self.weapons.current_overlay(),
            "weapon": self.weapons.snapshot(),
            "progress": self.stats.progress,
        }
        with self._frame_lock:
            self._seq += 1
            self._latest = LiveFrame(self._seq, jpeg, meta)
            self._frame_lock.notify_all()


class CameraManager:
    #: How long ``start`` waits for a worker that was just stopped to finish before starting a new one.
    STOP_WAIT_SECONDS = 8.0

    def __init__(self) -> None:
        self._workers: dict[str, CameraWorker] = {}
        self._lock = threading.RLock()

    def start(self, camera: Camera) -> CameraWorker:
        settings = get_runtime_settings()
        if not settings.get("processing_enabled", True):
            raise RuntimeError("Camera processing is disabled by the global kill switch.")
        if not camera.enabled:
            raise RuntimeError("Camera is disabled. Enable it before starting.")
        with self._lock:
            existing = self._workers.get(camera.id)
            if existing is not None and existing.is_alive():
                if not existing.stop_event.is_set():
                    return existing
                # Stopped a moment ago and still winding down (Stop then Start straight away): let it
                # finish instead of handing back a worker that is about to exit, which would leave the
                # camera looking started while nothing is analysed.
                existing.join(self.STOP_WAIT_SECONDS)
                if existing.is_alive():
                    raise RuntimeError("The camera is still stopping. Try again in a few seconds.")
            worker = CameraWorker(load_spec(camera), self)
            self._workers[camera.id] = worker
            worker.start()
            return worker

    def stop(self, camera_id: str, timeout: float = 5.0) -> bool:
        with self._lock:
            worker = self._workers.get(camera_id)
        if worker is None:
            return False
        worker.stop()
        worker.join(timeout)
        return True

    def stop_all(self, timeout: float = 5.0) -> int:
        with self._lock:
            workers = [w for w in self._workers.values() if w.is_alive()]
        for worker in workers:
            worker.stop()
        for worker in workers:
            worker.join(timeout)
        return len(workers)

    def get(self, camera_id: str) -> CameraWorker | None:
        with self._lock:
            worker = self._workers.get(camera_id)
        return worker

    def running(self) -> list[CameraWorker]:
        with self._lock:
            return [w for w in self._workers.values() if w.is_alive() and not w.stop_event.is_set()]

    def runtime(self, camera_id: str) -> dict[str, Any]:
        worker = self.get(camera_id)
        if worker is None:
            return {"running": False, "state": "stopped"}
        return worker.snapshot()

    def _worker_finished(self, worker: CameraWorker) -> None:
        BUS.publish({"type": "camera_status", "camera_id": worker.spec.id, "data": worker.snapshot()})


CAMERAS = CameraManager()
