"""Focused tests for the bounded orientation-aware weapon supplement."""
from __future__ import annotations

import sys
from types import SimpleNamespace
from pathlib import Path

import numpy as np

# Keep this test runnable from both the repository root and ``cd backend`` without changing
# global pytest configuration or environment.
_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from scripts.weapon_orientation_eval import Sample, _family_for_prediction, _iou, _score
from app.vision.types import Detection
from app.vision.weapons import (
    WeaponDetector,
    _inverse_rotate_ccw_box,
    _inverse_rotate_180_box,
    _merge_knife_detections,
    _nms_detections,
)


class _Tensor:
    def __init__(self, value):
        self.value = np.asarray(value)

    def cpu(self):
        return self

    def numpy(self):
        return self.value


class _Boxes:
    def __init__(self, rows):
        self.xyxy = _Tensor([row[0] for row in rows])
        self.conf = _Tensor([row[1] for row in rows])
        self.cls = _Tensor([row[2] for row in rows])

    def __len__(self):
        return len(self.xyxy.value)


class _Model:
    def __init__(self, names, rows):
        self.names = names
        self.rows = rows
        self.frames = []

    def predict(self, frame, **kwargs):
        self.frames.append((frame.copy(), kwargs))
        return [SimpleNamespace(boxes=_Boxes(self.rows))]


def _det(name: str, confidence: float, box: tuple[float, float, float, float]) -> Detection:
    return Detection(name, confidence, box)


def _detector(primary, supplement, orientation="rotate_ccw") -> WeaponDetector:
    detector = object.__new__(WeaponDetector)
    detector.model = primary
    detector.imgsz = 640
    detector.device = "cpu"
    detector.source = "oiv7"
    detector._lock = __import__("threading").Lock()
    detector.key_to_id = {"knife": 0, "handgun": 1}
    detector.id_to_key = {0: "knife", 1: "handgun"}
    detector._supplement_model = supplement
    detector._supplement_knife_id = 0
    detector.supplement_min_conf = 0.35
    detector.supplement_orientation = orientation
    return detector


def test_inverse_ccw_box_mapping_is_exact_for_non_square_frame():
    # Source frame is W=100, H=80; rotated view is W=80, H=100.
    source = (10.0, 20.0, 40.0, 50.0)
    # Independent forward mapping for np.rot90(image, 1): (x, y) -> (y, W-x).
    rotated = (source[1], 100.0 - source[2], source[3], 100.0 - source[0])
    assert rotated == (20.0, 60.0, 50.0, 90.0)
    assert _inverse_rotate_ccw_box(rotated, 100, 80) == source


def test_inverse_180_box_mapping_is_exact_for_non_square_frame():
    source = (10.0, 20.0, 40.0, 50.0)
    rotated = (100.0 - source[2], 80.0 - source[3], 100.0 - source[0], 80.0 - source[1])
    assert rotated == (60.0, 30.0, 90.0, 60.0)
    assert _inverse_rotate_180_box(rotated, 100, 80) == source


def test_supplement_boxes_are_mapped_clipped_and_same_label_nms_keeps_best():
    primary = _Model({0: "knife", 1: "handgun"}, [((0, 0, 30, 20), 0.2, 0)])
    # Two duplicate supplement boxes plus one separate knife object; one box extends beyond the view.
    supplement = _Model(
        {0: "knife"},
        [
            ((10, 20, 40, 50), 0.80, 0),
            ((11, 21, 41, 51), 0.70, 0),
            ((-5, 70, 20, 110), 0.75, 0),
        ],
    )
    detector = _detector(primary, supplement)
    found, _ = detector.detect(np.zeros((80, 100, 3), dtype=np.uint8), 0.25, ["knife"])

    assert len(found) == 2
    assert {(item.confidence, item.bbox) for item in found} == {
        (0.8, (50.0, 10.0, 80.0, 40.0)),
        (0.75, (0.0, 0.0, 30.0, 20.0)),
    }
    assert supplement.frames[0][0].shape == (100, 80, 3)


def test_supplement_is_bypassed_when_knife_labels_are_not_requested():
    primary = _Model({0: "knife", 1: "handgun"}, [((0, 0, 10, 10), 0.9, 1)])
    supplement = _Model({0: "knife"}, [((10, 20, 40, 50), 0.99, 0)])
    detector = _detector(primary, supplement)

    found, _ = detector.detect(np.zeros((80, 100, 3), dtype=np.uint8), 0.25, ["handgun"])

    assert [item.class_name for item in found] == ["handgun"]
    assert supplement.frames == []


def test_generic_knife_supplement_is_not_relabelled_as_kitchen_knife():
    primary = _Model({0: "knife", 1: "handgun"}, [])
    supplement = _Model({0: "knife"}, [((10, 20, 40, 50), 0.99, 0)])
    detector = _detector(primary, supplement)

    found, _ = detector.detect(np.zeros((80, 100, 3), dtype=np.uint8), 0.25, ["kitchen knife"])

    assert found == []
    assert supplement.frames == []


def test_merge_does_not_drop_a_second_non_overlapping_object():
    merged = _merge_knife_detections(
        [_det("knife", 0.65, (10.0, 10.0, 40.0, 40.0))],
        [_det("knife", 0.80, (12.0, 12.0, 42.0, 42.0)), _det("knife", 0.75, (60.0, 10.0, 90.0, 40.0))],
    )
    assert len(merged) == 2
    assert {item.bbox for item in merged} == {(12.0, 12.0, 42.0, 42.0), (60.0, 10.0, 90.0, 40.0)}


def test_nms_is_label_aware():
    detections = [
        _det("knife", 0.9, (0.0, 0.0, 50.0, 50.0)),
        _det("knife", 0.8, (1.0, 1.0, 49.0, 49.0)),
        _det("kitchen knife", 0.7, (1.0, 1.0, 49.0, 49.0)),
    ]
    kept = _nms_detections(detections)
    assert [(item.class_name, item.confidence) for item in kept] == [("knife", 0.9), ("kitchen knife", 0.7)]


def test_score_normalizes_pixel_boxes_and_rejects_wrong_family():
    image = np.zeros((80, 100, 3), dtype=np.uint8)
    entry = {"id": "score-fixture", "set": "positive", "truth": [{"name": "Knife", "box": [0.2, 0.25, 0.6, 0.75]}]}
    sample = Sample(entry, "natural", image, tuple(entry["truth"]))
    exact = _det("knife", 0.9, (20.0, 20.0, 60.0, 60.0))
    wrong_family = _det("handgun", 0.9, (20.0, 20.0, 60.0, 60.0))

    exact_score = _score([(sample, [exact])], 0.25)
    wrong_score = _score([(sample, [wrong_family])], 0.25)

    assert _iou((0.2, 0.25, 0.6, 0.75), [0.2, 0.25, 0.6, 0.75]) == 1.0
    assert exact_score["aggregate_two_views"]["target_boxes_localised"] == 1
    assert exact_score["aggregate_two_views"]["family_correct"] == {"bladed": 1}
    assert wrong_score["aggregate_two_views"]["target_boxes_localised"] == 1
    assert wrong_score["aggregate_two_views"]["family_correct"] == {"bladed": 0}
    assert _family_for_prediction("handgun") == "firearm"
