"""Temporal identity checks, independent of model quality."""
from datetime import datetime, timedelta, timezone

import pytest

from app.vision.types import Detection
from app.vision.weapons import WeaponTracker, iou


T0 = datetime(2026, 12, 1, tzinfo=timezone.utc)
HORIZONTAL = (10.0, 45.0, 110.0, 55.0)
VERTICAL = (57.0, 1.0, 67.0, 101.0)


def det(box, label="knife"):
    return Detection(label, 0.65, box)


def test_adjacent_single_knife_pivot_preserves_track_and_review_hits():
    clock = [0.0]
    tr = WeaponTracker("cam", "run", lambda: clock[0])
    assert iou(HORIZONTAL, VERTICAL) < 0.2
    assert not tr.update([det(HORIZONTAL)], T0)
    first = tr.overlay(200, 200)[0]
    assert not first["confirmed"]
    clock[0] += 0.3
    alerts = tr.update([det(VERTICAL, "kitchen knife")], T0 + timedelta(seconds=0.3))
    assert len(alerts) == 1 and alerts[0].candidate.key == first["track_id"]
    assert alerts[0].extra["hits"] == 2 and alerts[0].bbox == VERTICAL


@pytest.mark.parametrize("second,delay,gap", [
    ([det(VERTICAL, "handgun")], 0.2, False),
    ([det(VERTICAL, "weapon")], 0.2, False),
    ([det((95, 0, 105, 100))], 0.2, False),  # centre shifted substantially
    ([det((59, 36, 61, 64))], 0.2, False),  # large change in object size
    ([det(VERTICAL), det((250, 0, 260, 100))], 0.2, False),
    ([det(VERTICAL)], 1.5, False),
    ([det(VERTICAL)], 0.2, True),
])
def test_ambiguous_or_interrupted_pivot_does_not_confirm(second, delay, gap):
    tr = WeaponTracker("cam", "run", lambda: 0.0)
    assert not tr.update([det(HORIZONTAL)], T0)
    if gap:
        assert not tr.update([], T0 + timedelta(seconds=0.1))
        assert tr.overlay(300, 200) == []
    assert not tr.update(second, T0 + timedelta(seconds=delay))
    assert all(not item["confirmed"] for item in tr.overlay(300, 200))


def test_two_prior_candidates_cannot_supply_a_pivot_match():
    tr = WeaponTracker("cam", "run", lambda: 0.0)
    assert not tr.update([det(HORIZONTAL), det((0, 42, 100, 52))], T0)
    assert not tr.update([det(VERTICAL)], T0 + timedelta(seconds=0.2))


@pytest.mark.parametrize("clock_delay,source_delay", [(7, 0.2), (0.2, 7), (0.2, -1)])
def test_expiry_or_backward_source_jump_before_matching(clock_delay, source_delay):
    mono = [0.0]
    tr = WeaponTracker("cam", "run", lambda: mono[0])
    assert not tr.update([det(HORIZONTAL)], T0)
    first = tr.overlay(200, 200)[0]["track_id"]
    mono[0] += clock_delay
    assert not tr.update([det(HORIZONTAL)], T0 + timedelta(seconds=source_delay))
    latest = tr.overlay(200, 200)[0]
    assert latest["track_id"] != first and latest["hits"] == 1
