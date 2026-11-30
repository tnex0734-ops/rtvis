"""Per-camera track lifecycle and identity association.

This module is pure logic (no database or model calls) so it can be unit-tested with
controlled inputs. Track keys are namespaced ``<camera_code>:<run_id>:<tracker_id>``
because tracker IDs restart for every camera worker run and are not globally unique.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import numpy as np

from .types import Detection, FaceObservation, MatchResult


@dataclass
class TrackState:
    track_id: int
    key: str
    class_name: str
    first_seen: datetime
    last_seen: datetime
    last_seen_mono: float
    bbox: tuple[float, float, float, float]
    confidence: float
    max_confidence: float
    frames: int = 1
    confirmed: bool = False
    # Database identifiers assigned by the event logger.
    session_db_id: str | None = None
    sighting_db_id: str | None = None
    # Identity cache (only for persons, only from an above-threshold match).
    person_id: str | None = None
    full_name: str | None = None
    roll_number: str | None = None
    identity_similarity: float | None = None
    identity_mono: float | None = None
    identity_matched_at: datetime | None = None
    ever_recognized: bool = False
    face_checks: int = 0
    unknown_checks: int = 0
    unknown_logged: bool = False
    best_unknown_similarity: float | None = None
    last_face_check_frame: int = -10_000
    last_face_bbox: tuple[float, float, float, float] | None = None
    last_face_status: str | None = None  # matched | unknown | no_face | face_too_small
    missing: bool = False


@dataclass
class TrackEvent:
    kind: str  # track_entered | object_detected | track_exited | face_checked | face_recognized | face_unknown
    track: TrackState
    time: datetime
    confidence: float | None = None
    observation: FaceObservation | None = None
    match: MatchResult | None = None
    crop: np.ndarray | None = None
    extra: dict[str, Any] = field(default_factory=dict)


class TrackManager:
    def __init__(self, camera_code: str, run_id: str, clock=time.monotonic) -> None:
        self.camera_code = camera_code
        self.run_id = run_id
        self.tracks: dict[int, TrackState] = {}
        self._clock = clock

    def key_for(self, track_id: int) -> str:
        return f"{self.camera_code}:{self.run_id}:{track_id}"

    # ------------------------------------------------------------ detections

    def update(
        self,
        detections: list[Detection],
        now: datetime,
        *,
        min_track_frames: int,
        track_ttl_seconds: float,
    ) -> list[TrackEvent]:
        events: list[TrackEvent] = []
        mono = self._clock()
        seen: set[int] = set()
        for detection in detections:
            if detection.track_id is None:
                continue  # unconfirmed tracker output; shown on overlay but never logged
            seen.add(detection.track_id)
            state = self.tracks.get(detection.track_id)
            if state is None or state.class_name != detection.class_name:
                if state is not None and state.confirmed:
                    events.append(self._exit_event(state, now))
                state = TrackState(
                    track_id=detection.track_id,
                    key=self.key_for(detection.track_id),
                    class_name=detection.class_name,
                    first_seen=now,
                    last_seen=now,
                    last_seen_mono=mono,
                    bbox=detection.bbox,
                    confidence=detection.confidence,
                    max_confidence=detection.confidence,
                )
                self.tracks[detection.track_id] = state
            else:
                old_bbox = state.bbox
                state.frames += 1
                state.last_seen = now
                state.last_seen_mono = mono
                state.bbox = detection.bbox
                state.confidence = detection.confidence
                state.max_confidence = max(state.max_confidence, detection.confidence)
                state.missing = False
                if state.last_face_bbox is not None and old_bbox != detection.bbox:
                    ow = max(1.0, old_bbox[2] - old_bbox[0])
                    oh = max(1.0, old_bbox[3] - old_bbox[1])
                    nw = detection.bbox[2] - detection.bbox[0]
                    nh = detection.bbox[3] - detection.bbox[1]
                    fx1, fy1, fx2, fy2 = state.last_face_bbox
                    state.last_face_bbox = (
                        detection.bbox[0] + ((fx1 - old_bbox[0]) / ow) * nw,
                        detection.bbox[1] + ((fy1 - old_bbox[1]) / oh) * nh,
                        detection.bbox[0] + ((fx2 - old_bbox[0]) / ow) * nw,
                        detection.bbox[1] + ((fy2 - old_bbox[1]) / oh) * nh,
                    )
            if not state.confirmed and state.frames >= min_track_frames:
                state.confirmed = True
                kind = "track_entered" if state.class_name == "person" else "object_detected"
                events.append(TrackEvent(kind, state, state.first_seen, confidence=state.max_confidence))
        # Temporary detection loss: keep the track during the grace period, then close it.
        for track_id in list(self.tracks):
            if track_id in seen:
                continue
            state = self.tracks[track_id]
            state.missing = True
            if mono - state.last_seen_mono > track_ttl_seconds:
                del self.tracks[track_id]
                if state.confirmed:
                    events.append(self._exit_event(state, now))
        return events

    def _exit_event(self, state: TrackState, now: datetime) -> TrackEvent:
        self._clear_identity(state)  # cached identity never outlives the track
        duration = max(0.0, (state.last_seen - state.first_seen).total_seconds())
        return TrackEvent(
            "track_exited",
            state,
            state.last_seen,
            confidence=state.max_confidence,
            extra={"duration_seconds": round(duration, 2), "frames": state.frames, "detected_at_exit_check": now.isoformat()},
        )

    def close_all(self, now: datetime) -> list[TrackEvent]:
        events = [self._exit_event(state, now) for state in self.tracks.values() if state.confirmed]
        self.tracks.clear()
        return events

    # ------------------------------------------------------------ identity

    def identity_valid(self, state: TrackState, cache_seconds: float) -> bool:
        return (
            state.person_id is not None
            and state.identity_mono is not None
            and self._clock() - state.identity_mono <= cache_seconds
        )

    def needs_face_check(self, state: TrackState, frame_index: int, *, frame_skip: int, cache_seconds: float) -> bool:
        if state.class_name != "person" or state.missing:
            return False
        if frame_index - state.last_face_check_frame < frame_skip:
            return False
        return not self.identity_valid(state, cache_seconds)

    def face_candidates(
        self, frame_index: int, *, frame_skip: int, cache_seconds: float, limit: int
    ) -> list[TrackState]:
        candidates = [
            s
            for s in self.tracks.values()
            if s.confirmed and self.needs_face_check(s, frame_index, frame_skip=frame_skip, cache_seconds=cache_seconds)
        ]
        # Never-checked tracks first, then the longest-waiting ones.
        candidates.sort(key=lambda s: (s.face_checks > 0, s.last_face_check_frame))
        return candidates[:limit]

    def face_box_refresh_candidates(
        self, frame_index: int, *, frame_skip: int, cache_seconds: float, limit: int
    ) -> list[TrackState]:
        """Confirmed cached tracks (or unconfirmed tracks lacking a face box) needing a live face-box update."""
        candidates = [
            s
            for s in self.tracks.values()
            if s.class_name == "person"
            and not s.missing
            and (
                (not s.confirmed and s.last_face_bbox is None)
                or (s.confirmed and self.identity_valid(s, cache_seconds) and frame_index - s.last_face_check_frame >= frame_skip)
            )
        ]
        candidates.sort(key=lambda s: s.last_face_check_frame)
        return candidates[:limit]

    def apply_face(
        self,
        state: TrackState,
        observation: FaceObservation,
        match: MatchResult | None,
        now: datetime,
        frame_index: int,
        *,
        cache_seconds: float,
        crop: np.ndarray | None = None,
    ) -> list[TrackEvent]:
        events: list[TrackEvent] = []
        state.last_face_check_frame = frame_index
        state.last_face_bbox = observation.face_bbox
        if not observation.found or observation.embedding is None and match is None:
            state.last_face_status = observation.reason or "no_face"
            if self.identity_valid(state, cache_seconds) is False and state.person_id is not None:
                self._clear_identity(state)
            return events
        state.face_checks += 1
        if match is not None:
            events.append(TrackEvent("face_checked", state, now, observation=observation, match=match))
        if match is not None and match.matched:
            previous = state.person_id
            state.person_id = match.person_id
            state.full_name = match.full_name
            state.roll_number = match.roll_number
            state.identity_similarity = match.similarity
            state.identity_mono = self._clock()
            state.identity_matched_at = now
            state.last_face_status = "matched"
            if previous != match.person_id:
                state.ever_recognized = True
                events.append(
                    TrackEvent(
                        "face_recognized",
                        state,
                        now,
                        confidence=state.max_confidence,
                        observation=observation,
                        match=match,
                        crop=crop,
                        extra={"previous_person_id": previous} if previous else {},
                    )
                )
            return events
        # Below threshold (or no templates): the safe result is Unknown.
        state.last_face_status = "unknown"
        state.unknown_checks += 1
        if match is not None and match.similarity is not None:
            state.best_unknown_similarity = max(state.best_unknown_similarity or -1.0, match.similarity)
        if state.person_id is not None and not self.identity_valid(state, cache_seconds):
            self._clear_identity(state)
        if state.person_id is None and not state.ever_recognized and not state.unknown_logged and state.unknown_checks >= 2:
            state.unknown_logged = True
            events.append(
                TrackEvent(
                    "face_unknown",
                    state,
                    now,
                    confidence=state.max_confidence,
                    observation=observation,
                    match=match,
                    crop=crop,
                    extra={"best_similarity": state.best_unknown_similarity},
                )
            )
        return events

    @staticmethod
    def _clear_identity(state: TrackState) -> None:
        state.person_id = None
        state.full_name = None
        state.roll_number = None
        state.identity_similarity = None
        state.identity_mono = None

    # ------------------------------------------------------------ overlay

    def overlay(self, detections: list[Detection], width: int, height: int, cache_seconds: float) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for detection in detections:
            x1, y1, x2, y2 = detection.bbox
            state = self.tracks.get(detection.track_id) if detection.track_id is not None else None
            item: dict[str, Any] = {
                "class": detection.class_name,
                "confidence": round(detection.confidence, 3),
                "bbox": [round(x1 / width, 4), round(y1 / height, 4), round(x2 / width, 4), round(y2 / height, 4)],
                "track_id": state.key if state else None,
                "track_number": detection.track_id,
                "confirmed": bool(state and state.confirmed),
            }
            if detection.class_name == "person":
                if state and self.identity_valid(state, cache_seconds):
                    item["identity"] = {
                        "person_id": state.person_id,
                        "name": state.full_name,
                        "roll_number": state.roll_number,
                        "similarity": round(state.identity_similarity or 0.0, 3),
                    }
                    item["identity_status"] = "matched"
                elif state and state.last_face_status in {"unknown"}:
                    item["identity_status"] = "unknown"
                elif state and state.last_face_status in {"no_face", "face_too_small", "crop_too_small"}:
                    item["identity_status"] = "no_face"
                else:
                    item["identity_status"] = "pending"
                if state and state.last_face_bbox:
                    fx1, fy1, fx2, fy2 = state.last_face_bbox
                    item["face_bbox"] = [
                        round(fx1 / width, 4),
                        round(fy1 / height, 4),
                        round(fx2 / width, 4),
                        round(fy2 / height, 4),
                    ]
            items.append(item)
        return items
