"""Demo scene script invariants (synthetic demo source, no model involved)."""

from __future__ import annotations

from app.vision.demo import DemoScene

ROLLS = [f"DEMO-{i:03d}" for i in range(1, 9)]


def _overlaps(a, b) -> bool:
    return a.start < b.start + b.duration and b.start < a.start + a.duration


def test_a_demo_identity_is_never_on_two_tracks_at_once():
    for code in ("DEMO-CAM-01", "DEMO-CAM-02", "DEMO-CAM-03"):
        scene = DemoScene(code, ROLLS)
        for cycle in range(40):
            actors = scene._actors_for_cycle(cycle)
            for i, a in enumerate(actors):
                for b in actors[i + 1 :]:
                    if a.roll_number and _overlaps(a, b):
                        assert a.roll_number != b.roll_number, (code, cycle, a.uid, b.uid)


def test_with_a_single_identity_overlapping_actors_become_unknown():
    scene = DemoScene("DEMO-CAM-01", ["DEMO-001"])
    for cycle in range(20):
        actors = scene._actors_for_cycle(cycle)
        for i, a in enumerate(actors):
            for b in actors[i + 1 :]:
                if _overlaps(a, b) and a.roll_number and b.roll_number:
                    raise AssertionError(f"cycle {cycle}: {a.uid} and {b.uid} share DEMO-001")
        unknown = [a for a in actors if a.roll_number is None]
        assert all(0.0 < a.similarity < 0.45 for a in unknown)


def test_script_is_deterministic_per_camera():
    a = [(x.uid, x.roll_number, x.start) for x in DemoScene("DEMO-CAM-01", ROLLS)._actors_for_cycle(3)]
    b = [(x.uid, x.roll_number, x.start) for x in DemoScene("DEMO-CAM-01", ROLLS)._actors_for_cycle(3)]
    assert a == b and a
