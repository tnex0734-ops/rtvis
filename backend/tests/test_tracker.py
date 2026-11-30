"""TrackManager: entry/exit lifecycle, temporary loss, identity cache and Unknown handling."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import numpy as np

from app.vision.face import FaceMatcher
from app.vision.tracker import TrackManager
from app.vision.types import Detection, FaceObservation, MatchResult


class FakeClock:
    def __init__(self) -> None:
        self.value = 1000.0

    def __call__(self) -> float:
        return self.value

    def advance(self, seconds: float) -> None:
        self.value += seconds


T0 = datetime(2026, 1, 5, 9, 0, tzinfo=timezone.utc)


def person(track_id=1, x=100, confidence=0.8, cls="person"):
    return Detection(cls, confidence, (x, 50, x + 80, 250), track_id)


def run(manager, clock, detections, step=0.1, frames=1, ttl=2.0, min_frames=3):
    events = []
    for _ in range(frames):
        clock.advance(step)
        events.extend(manager.update(detections, T0, min_track_frames=min_frames, track_ttl_seconds=ttl))
    return events


def test_track_entered_after_min_frames_and_exit_after_ttl():
    clock = FakeClock()
    manager = TrackManager("CAM-1", "run", clock=clock)
    assert run(manager, clock, [person()], frames=2) == []  # not yet confirmed
    entered = run(manager, clock, [person()])
    assert [e.kind for e in entered] == ["track_entered"]
    assert entered[0].track.key == "CAM-1:run:1"
    # Temporary loss within the grace period keeps the same track.
    assert run(manager, clock, [], step=1.0) == []
    assert manager.tracks[1].missing is True
    assert run(manager, clock, [person(x=110)]) == []
    assert manager.tracks[1].frames == 4 and manager.tracks[1].missing is False
    # Lost for longer than the TTL: exit is recorded once.
    exited = run(manager, clock, [], step=2.5)
    assert [e.kind for e in exited] == ["track_exited"]
    assert exited[0].extra["frames"] == 4
    assert 1 not in manager.tracks


def test_flicker_never_logged():
    clock = FakeClock()
    manager = TrackManager("CAM-1", "run", clock=clock)
    run(manager, clock, [person(track_id=9)], frames=2)
    events = run(manager, clock, [], step=3.0)
    assert events == []  # unconfirmed tracks disappear silently


def test_objects_and_untracked_detections():
    clock = FakeClock()
    manager = TrackManager("CAM-1", "run", clock=clock)
    events = run(manager, clock, [person(track_id=4, cls="backpack"), person(track_id=None)], frames=3)
    assert [e.kind for e in events] == ["object_detected"]
    assert set(manager.tracks) == {4}


def test_class_change_closes_previous_track():
    clock = FakeClock()
    manager = TrackManager("CAM-1", "run", clock=clock)
    run(manager, clock, [person(track_id=2)], frames=3)
    events = run(manager, clock, [person(track_id=2, cls="laptop")])
    assert [e.kind for e in events] == ["track_exited"]
    assert manager.tracks[2].class_name == "laptop"


def _match(similarity, matched, pid="p1"):
    return MatchResult(matched, pid if matched else None, "Asha" if matched else None, "R1" if matched else None, similarity, 0.45, "test", "matched" if matched else "unknown")


def _obs():
    return FaceObservation(True, embedding=np.ones(4, dtype=np.float32), det_score=0.8, face_width=60, face_bbox=(1, 2, 3, 4))


def test_identity_association_and_cache_expiry():
    clock = FakeClock()
    manager = TrackManager("CAM-1", "run", clock=clock)
    run(manager, clock, [person()], frames=3)
    state = manager.tracks[1]
    assert manager.needs_face_check(state, 10, frame_skip=3, cache_seconds=5)
    events = manager.apply_face(state, _obs(), _match(0.71, True), T0, 10, cache_seconds=5)
    assert [e.kind for e in events] == ["face_checked", "face_recognized"]
    assert state.person_id == "p1" and state.identity_similarity == 0.71
    overlay = manager.overlay([person()], 640, 480, cache_seconds=5)[0]
    assert overlay["identity_status"] == "matched" and overlay["identity"]["roll_number"] == "R1"
    # Same identity again: no duplicate recognition event.
    again = manager.apply_face(state, _obs(), _match(0.69, True), T0, 13, cache_seconds=5)
    assert [e.kind for e in again] == ["face_checked"]
    # Cache valid: no further checks needed.
    assert not manager.needs_face_check(state, 20, frame_skip=3, cache_seconds=5)
    clock.advance(6)
    assert manager.needs_face_check(state, 20, frame_skip=3, cache_seconds=5)
    # A later below-threshold check after cache expiry clears the identity (never kept stale).
    manager.apply_face(state, _obs(), _match(0.2, False), T0, 20, cache_seconds=5)
    assert state.person_id is None
    overlay = manager.overlay([person()], 640, 480, cache_seconds=5)[0]
    assert overlay["identity_status"] == "unknown" and "identity" not in overlay


def test_unknown_logged_once_after_two_checks():
    clock = FakeClock()
    manager = TrackManager("CAM-1", "run", clock=clock)
    run(manager, clock, [person()], frames=3)
    state = manager.tracks[1]
    first = manager.apply_face(state, _obs(), _match(0.30, False), T0, 3, cache_seconds=5)
    assert "face_unknown" not in [e.kind for e in first]
    second = manager.apply_face(state, _obs(), _match(0.33, False), T0, 6, cache_seconds=5)
    assert "face_unknown" in [e.kind for e in second]
    unknown = next(e for e in second if e.kind == "face_unknown")
    assert unknown.extra["best_similarity"] == 0.33
    third = manager.apply_face(state, _obs(), _match(0.31, False), T0, 9, cache_seconds=5)
    assert "face_unknown" not in [e.kind for e in third]


def test_no_face_does_not_count_as_check():
    clock = FakeClock()
    manager = TrackManager("CAM-1", "run", clock=clock)
    run(manager, clock, [person()], frames=3)
    state = manager.tracks[1]
    events = manager.apply_face(state, FaceObservation(False, reason="face_too_small"), None, T0, 3, cache_seconds=5)
    assert events == [] and state.face_checks == 0
    assert manager.overlay([person()], 640, 480, 5)[0]["identity_status"] == "no_face"


def test_exit_clears_identity_and_close_all():
    clock = FakeClock()
    manager = TrackManager("CAM-1", "run", clock=clock)
    run(manager, clock, [person(1), person(2, x=300)], frames=3)
    manager.apply_face(manager.tracks[1], _obs(), _match(0.8, True), T0, 3, cache_seconds=5)
    events = manager.close_all(T0 + timedelta(seconds=5))
    assert sorted(e.kind for e in events) == ["track_exited", "track_exited"]
    assert all(e.track.person_id is None for e in events)
    assert manager.tracks == {}


def test_face_candidates_prioritise_unchecked():
    clock = FakeClock()
    manager = TrackManager("CAM-1", "run", clock=clock)
    run(manager, clock, [person(1), person(2, x=300), person(3, x=500)], frames=3)
    manager.apply_face(manager.tracks[1], _obs(), _match(0.2, False), T0, 1, cache_seconds=5)
    candidates = manager.face_candidates(10, frame_skip=3, cache_seconds=5, limit=2)
    assert [c.track_id for c in candidates] == [2, 3]


def test_matcher_threshold_and_best_template():
    rng = np.random.default_rng(3)
    a, b = rng.normal(size=512), rng.normal(size=512)
    matcher = FaceMatcher()
    assert matcher.match(a, 0.45, "m").result == "no_templates"
    matcher.load([("pa", "A", "RA", a), ("pa", "A", "RA", -a), ("pb", "B", "RB", b)], version=1)
    probe = a + rng.normal(scale=0.3, size=512)
    hit = matcher.match(probe, 0.45, "m")
    assert hit.matched and hit.person_id == "pa" and hit.similarity > 0.9
    strict = matcher.match(probe, 0.99, "m")
    assert not strict.matched and strict.result == "unknown" and strict.person_id is None
    stranger = matcher.match(rng.normal(size=512), 0.45, "m")
    assert stranger.result == "unknown" and stranger.similarity < 0.45


def test_face_bbox_tracks_person_movement_and_refresh_candidates():
    clock = FakeClock()
    manager = TrackManager("CAM-1", "run", clock=clock)
    run(manager, clock, [person(1, x=100)], frames=3)
    run(manager, clock, [person(1, x=100), person(2, x=300)], frames=1)  # unconfirmed track 2
    # Unconfirmed track 2 must not starve confirmed track 1 in face_candidates.
    cands = manager.face_candidates(4, frame_skip=3, cache_seconds=10, limit=1)
    assert [c.track_id for c in cands] == [1]

    state1 = manager.tracks[1]
    obs = FaceObservation(True, embedding=np.ones(4, dtype=np.float32), det_score=0.9, face_width=40, face_bbox=(120.0, 60.0, 160.0, 100.0))
    manager.apply_face(state1, obs, _match(0.85, True), T0, 4, cache_seconds=20)
    # Track moves +50 px right without re-running face recognition: face_bbox translates smoothly.
    run(manager, clock, [person(1, x=150), person(2, x=300)], frames=1)
    overlay = manager.overlay([person(1, x=150)], 640, 480, cache_seconds=20)[0]
    assert overlay["face_bbox"] == [round(170 / 640, 4), round(60 / 480, 4), round(210 / 640, 4), round(100 / 480, 4)]

    # Refresh candidates include unconfirmed track lacking a face box, and confirmed cached track after frame_skip.
    refresh = manager.face_box_refresh_candidates(7, frame_skip=3, cache_seconds=20, limit=5)
    assert {s.track_id for s in refresh} == {1, 2}

