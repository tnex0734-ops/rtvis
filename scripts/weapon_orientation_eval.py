#!/usr/bin/env python3
"""Benchmark bounded orientation handling for the shared weapon detector.

This script uses only already-cached Open Images validation photos and already-present model
weights. It deliberately does not download data. The historical production path is the primary
Open Images pass plus the COCO knife supplement on the same frame. The candidate replaces only
the supplement input with one bounded 180-degree view, maps its boxes back, and merges
without dropping non-overlapping objects.

Example (the reference run is pinned to CPUs 3-5 by the caller):

    taskset -c 3-5 backend/.venv/bin/python scripts/weapon_orientation_eval.py \\
        --cache /home/ubuntu/weapon_eval \\
        --primary backend/models/yolov8s-oiv7.pt \\
        --supplement backend/models/yolov8s.pt \\
        --out docs/evidence/weapon_orientation_2026-12-03.json

The benchmark writes aggregated counts only. It never writes images or image identifiers to the
report. The locked split is selected from the cached manifest by stable SHA-256 ordering and is
never used to choose parameters in this script.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import sys
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.vision.types import Detection  # noqa: E402
from app.vision.weapons import (  # noqa: E402
    BY_KEY,
    CATALOGUE,
    DEFAULT_WEAPON_CLASSES,
    _clip_bbox,
    _inverse_rotate_ccw_box,
    _merge_knife_detections,
    canonical,
)

SEED = 20261203
IOU_THRESHOLD = 0.5
VIEW_NAMES = ("natural", "rotated_ccw")
FAMILIES = {item.key: item.family for item in CATALOGUE}
DISPLAY_TO_KEY = {canonical(item.oiv7_name): item.key for item in CATALOGUE}
DEFAULT_KEYS = set(DEFAULT_WEAPON_CLASSES)
KNIFE_TRUTH = {"Knife", "Kitchen knife", "Dagger", "Sword", "Axe"}
FIREARM_TRUTH = {"Handgun", "Rifle", "Shotgun"}


def _rotate_image(image: np.ndarray, rotation: str) -> np.ndarray:
    if rotation == "ccw":
        return np.ascontiguousarray(np.rot90(image, 1))
    if rotation == "cw":
        return np.ascontiguousarray(np.rot90(image, -1))
    if rotation == "180":
        return np.ascontiguousarray(np.rot90(image, 2))
    return image


def _inverse_candidate_box(
    bbox: tuple[float, float, float, float], width: int, height: int, rotation: str
) -> tuple[float, float, float, float]:
    x1, y1, x2, y2 = bbox
    if rotation == "ccw":
        return _inverse_rotate_ccw_box(bbox, width, height)
    if rotation == "cw":
        return (y1, float(height) - x2, y2, float(height) - y1)
    if rotation == "180":
        return (float(width) - x2, float(height) - y2, float(width) - x1, float(height) - y1)
    return bbox


@dataclass(frozen=True)
class Sample:
    entry: dict[str, Any]
    view: str
    image: np.ndarray
    truth: tuple[dict[str, Any], ...]


class DetectorRunner:
    """Run the two detector variants without changing the production tracker."""

    def __init__(
        self,
        primary_path: Path,
        supplement_path: Path,
        imgsz: int,
        confidence: float,
        threads: int,
        candidate_rotation: str = "ccw",
    ):
        if not primary_path.exists():
            raise FileNotFoundError(f"primary weights not found: {primary_path}")
        if not supplement_path.exists():
            raise FileNotFoundError(f"supplement weights not found: {supplement_path}")
        try:
            import torch
            from ultralytics import YOLO
        except Exception as exc:  # pragma: no cover - environment dependent
            raise RuntimeError(f"benchmark requires the repository Ultralytics environment: {exc}") from exc

        torch.set_num_threads(max(1, threads))
        try:
            torch.set_num_interop_threads(1)
        except RuntimeError:
            # The process may have initialized the inter-op pool before this script was called.
            pass
        self.primary = YOLO(str(primary_path), task="detect")
        self.supplement = YOLO(str(supplement_path), task="detect")
        self.imgsz = imgsz
        self.confidence = confidence
        self.supplement_confidence = max(confidence, 0.35)
        self.candidate_rotation = candidate_rotation
        self.primary_names = {int(k): canonical(v) for k, v in dict(self.primary.names).items()}
        self.supplement_names = {int(k): canonical(v) for k, v in dict(self.supplement.names).items()}
        self.primary_ids = sorted(
            class_id
            for class_id, name in self.primary_names.items()
            if name in {canonical(item.oiv7_name) for item in CATALOGUE if item.key in DEFAULT_KEYS}
        )
        self.supplement_knife_id = next(
            (class_id for class_id, name in self.supplement_names.items() if name == "knife"), None
        )
        if self.supplement_knife_id is None:
            raise RuntimeError("supplement weights do not expose a knife class")

    @staticmethod
    def _boxes(result, names: dict[int, str], allowed: set[str]) -> list[Detection]:
        boxes = result[0].boxes
        if boxes is None or len(boxes) == 0:
            return []
        xyxy = boxes.xyxy.cpu().numpy()
        conf = boxes.conf.cpu().numpy()
        classes = boxes.cls.cpu().numpy().astype(int)
        found: list[Detection] = []
        # The benchmark retains pixel boxes until the variant merge, matching WeaponDetector.
        for box, score, class_id in zip(xyxy, conf, classes):
            name = names.get(int(class_id))
            if name not in allowed:
                continue
            values = tuple(float(v) for v in box)
            if len(values) != 4:
                continue
            found.append(
                Detection(
                    DISPLAY_TO_KEY.get(name, name),
                    float(score),
                    (values[0], values[1], values[2], values[3]),
                )
            )
        return found

    def _primary(self, image: np.ndarray) -> list[Detection]:
        result = self.primary.predict(
            image,
            conf=self.confidence,
            classes=self.primary_ids,
            imgsz=self.imgsz,
            device="cpu",
            verbose=False,
        )
        allowed = {canonical(item.oiv7_name) for item in CATALOGUE if item.key in DEFAULT_KEYS}
        height, width = image.shape[:2]
        found: list[Detection] = []
        for detection in self._boxes(result, self.primary_names, allowed):
            clipped = _clip_bbox(detection.bbox, width, height)
            if clipped is not None:
                found.append(Detection(detection.class_name, detection.confidence, clipped))
        return found

    def _supplement(self, image: np.ndarray, rotated: bool) -> list[Detection]:
        height, width = image.shape[:2]
        supplement_image = _rotate_image(image, self.candidate_rotation) if rotated else image
        result = self.supplement.predict(
            supplement_image,
            conf=self.supplement_confidence,
            classes=[self.supplement_knife_id],
            imgsz=self.imgsz,
            device="cpu",
            verbose=False,
        )
        found: list[Detection] = []
        for class_id, score, box in self._raw_boxes(result):
            if class_id != self.supplement_knife_id:
                continue
            mapped = _inverse_candidate_box(box, width, height, self.candidate_rotation) if rotated else box
            clipped = _clip_bbox(mapped, width, height)
            if clipped is not None:
                found.append(Detection("knife", score, clipped))
        # Ultralytics already NMSes, while this protects the merge contract if a backend returns duplicates.
        from app.vision.weapons import _nms_detections

        return _nms_detections(found)

    @staticmethod
    def _raw_boxes(result) -> list[tuple[int, float, tuple[float, float, float, float]]]:
        boxes = result[0].boxes
        if boxes is None or len(boxes) == 0:
            return []
        xyxy = boxes.xyxy.cpu().numpy()
        conf = boxes.conf.cpu().numpy()
        classes = boxes.cls.cpu().numpy().astype(int)
        found: list[tuple[int, float, tuple[float, float, float, float]]] = []
        for box, score, class_id in zip(xyxy, conf, classes):
            values = tuple(float(v) for v in box)
            if len(values) == 4:
                found.append((int(class_id), float(score), (values[0], values[1], values[2], values[3])))
        return found

    def predict(self, image: np.ndarray, mode: str) -> tuple[list[Detection], float]:
        started = time.perf_counter()
        found = self._primary(image)
        _merge_knife_detections(found, self._supplement(image, rotated=mode == "candidate"))
        return found, (time.perf_counter() - started) * 1000.0


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _stable_order(entries: list[dict[str, Any]], tag: str) -> list[dict[str, Any]]:
    return sorted(entries, key=lambda item: hashlib.sha256(f"{SEED}:{tag}:{item['id']}".encode()).hexdigest())


def _real_truth(entry: dict[str, Any]) -> list[dict[str, Any]]:
    return [target for target in entry.get("truth", []) if not target.get("group") and not target.get("depiction")]


def _select_split(manifest: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    positives = [entry for entry in manifest["images"] if entry["set"] == "positive"]
    negatives = [entry for entry in manifest["images"] if entry["set"] == "negative"]
    knife = [entry for entry in positives if any(t["name"] in KNIFE_TRUTH for t in _real_truth(entry))]
    firearm = [entry for entry in positives if any(t["name"] in FIREARM_TRUTH for t in _real_truth(entry))]

    locked_ids: set[str] = set()
    for pool, tag, count in ((knife, "locked-knife", 24), (firearm, "locked-firearm", 24), (negatives, "locked-negative", 48)):
        locked_ids.update(entry["id"] for entry in _stable_order(pool, tag)[:count])
    locked = [entry for entry in manifest["images"] if entry["id"] in locked_ids]

    remaining = [entry for entry in manifest["images"] if entry["id"] not in locked_ids]
    dev_positives = [entry for entry in remaining if entry["set"] == "positive"]
    dev_negatives = [entry for entry in remaining if entry["set"] == "negative"]
    dev_knife = [entry for entry in dev_positives if any(t["name"] in KNIFE_TRUTH for t in _real_truth(entry))]
    dev_firearm = [entry for entry in dev_positives if any(t["name"] in FIREARM_TRUTH for t in _real_truth(entry))]
    dev_ids: set[str] = set()
    for pool, tag, count in ((dev_knife, "dev-knife", 24), (dev_firearm, "dev-firearm", 24), (dev_negatives, "dev-negative", 48)):
        dev_ids.update(entry["id"] for entry in _stable_order(pool, tag)[:count])
    dev = [entry for entry in remaining if entry["id"] in dev_ids]
    return {"dev": dev, "locked": locked}


def _transform_truth(truth: list[dict[str, Any]], view: str) -> tuple[dict[str, Any], ...]:
    if view == "natural":
        return tuple(truth)
    transformed: list[dict[str, Any]] = []
    for target in truth:
        x1, y1, x2, y2 = target["box"]
        # For np.rot90(image, 1) (counter-clockwise) in image coordinates:
        # (x, y) -> (y, W-x), hence normalized box [y1, 1-x2, y2, 1-x1].
        transformed.append({**target, "box": [y1, 1.0 - x2, y2, 1.0 - x1]})
    return tuple(transformed)


def _samples(cache: Path, entries: list[dict[str, Any]]) -> list[Sample]:
    import cv2

    samples: list[Sample] = []
    for entry in entries:
        image = cv2.imread(str(cache / "images" / f"{entry['id']}.jpg"), cv2.IMREAD_COLOR)
        if image is None:
            raise FileNotFoundError(f"cached image missing or unreadable: {entry['id']}")
        for view in VIEW_NAMES:
            view_image = np.ascontiguousarray(np.rot90(image, 1)) if view == "rotated_ccw" else image
            samples.append(Sample(entry, view, view_image, _transform_truth(_real_truth(entry), view)))
    return samples


def _iou(a: tuple[float, float, float, float], b: list[float]) -> float:
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    if inter <= 0:
        return 0.0
    area_a = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    area_b = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


def _family_for_prediction(name: str) -> str:
    key = canonical(name)
    return FAMILIES.get(key, "generic")


def _score(records: list[tuple[Sample, list[Detection]]], confidence: float) -> dict[str, Any]:
    positive_entries = {sample.entry["id"] for sample, _ in records if sample.entry["set"] == "positive"}
    negative_entries = {sample.entry["id"] for sample, _ in records if sample.entry["set"] == "negative"}
    positive_hits = 0
    positive_localised = 0
    negative_alerts = 0
    negative_boxes = 0
    target_total: Counter[str] = Counter()
    target_found: Counter[str] = Counter()
    family_total: Counter[str] = Counter()
    family_correct: Counter[str] = Counter()
    by_view: dict[str, dict[str, Any]] = {}

    # Each image has exactly one record per view. Score all records, then report the view slices.
    for view in VIEW_NAMES:
        view_records = [(sample, predictions) for sample, predictions in records if sample.view == view]
        view_positive_hits = 0
        view_positive_localised = 0
        view_negative_alerts = 0
        view_negative_boxes = 0
        view_target_total = 0
        view_target_found = 0
        for sample, predictions in view_records:
            height, width = sample.image.shape[:2]
            # Detector outputs are frame pixels; Open Images manifest boxes are normalized.
            preds = [
                Detection(
                    item.class_name,
                    item.confidence,
                    (
                        item.bbox[0] / width,
                        item.bbox[1] / height,
                        item.bbox[2] / width,
                        item.bbox[3] / height,
                    ),
                )
                for item in predictions
                if item.confidence >= confidence and item.class_name in DEFAULT_KEYS
            ]
            if sample.entry["set"] == "negative":
                view_negative_alerts += bool(preds)
                view_negative_boxes += len(preds)
                continue
            real = list(sample.truth)
            target_found_indices: set[int] = set()
            localized_this_image = False
            for target in real:
                name = target["name"]
                target_total[name] += 1
                view_target_total += 1
                best_index = -1
                best_overlap = 0.0
                for index, prediction in enumerate(preds):
                    overlap = _iou(prediction.bbox, target["box"])
                    if overlap > best_overlap:
                        best_overlap, best_index = overlap, index
                if best_overlap >= IOU_THRESHOLD:
                    target_found[name] += 1
                    view_target_found += 1
                    target_found_indices.add(best_index)
                    localized_this_image = True
                    family = BY_KEY.get(canonical(name), None)
                    target_family = family.family if family else "generic"
                    family_total[target_family] += 1
                    predicted_family = _family_for_prediction(preds[best_index].class_name)
                    family_correct[target_family] += predicted_family == target_family or "generic" in (
                        target_family,
                        predicted_family,
                    )
            view_positive_hits += bool(preds)
            view_positive_localised += localized_this_image
        by_view[view] = {
            "positive_images": len({sample.entry["id"] for sample, _ in view_records if sample.entry["set"] == "positive"}),
            "positive_hits": view_positive_hits,
            "positive_localised": view_positive_localised,
            "negative_images": len({sample.entry["id"] for sample, _ in view_records if sample.entry["set"] == "negative"}),
            "negative_alerts": view_negative_alerts,
            "negative_boxes": view_negative_boxes,
            "target_boxes": view_target_total,
            "target_boxes_localised": view_target_found,
        }

    # Aggregate counts are sums over the two explicitly reported views.
    positive_hits = sum(item["positive_hits"] for item in by_view.values())
    positive_localised = sum(item["positive_localised"] for item in by_view.values())
    negative_alerts = sum(item["negative_alerts"] for item in by_view.values())
    negative_boxes = sum(item["negative_boxes"] for item in by_view.values())
    return {
        "views": by_view,
        "aggregate_two_views": {
            "positive_images": len(positive_entries) * len(VIEW_NAMES),
            "positive_hits": positive_hits,
            "positive_localised": positive_localised,
            "negative_images": len(negative_entries) * len(VIEW_NAMES),
            "negative_alerts": negative_alerts,
            "negative_boxes": negative_boxes,
            "target_boxes": sum(item["target_boxes"] for item in by_view.values()),
            "target_boxes_localised": sum(item["target_boxes_localised"] for item in by_view.values()),
            "target_boxes_by_class": dict(target_total),
            "target_boxes_localised_by_class": dict(target_found),
            "family_localised": dict(family_total),
            "family_correct": dict(family_correct),
        },
    }


def _latency(values: list[float]) -> dict[str, Any]:
    warm = values[2:]
    if not warm:
        warm = values
    ordered = sorted(warm)
    p95_index = max(0, min(len(ordered) - 1, int(len(ordered) * 0.95) - 1))
    return {
        "warm_frames": len(warm),
        "p50_ms": round(statistics.median(warm), 2),
        "p95_ms": round(ordered[p95_index], 2),
        "mean_ms": round(statistics.fmean(warm), 2),
    }


def _run_split(runner: DetectorRunner, samples: list[Sample], confidence: float) -> dict[str, Any]:
    records: dict[str, list[tuple[Sample, list[Detection]]]] = {"previous_production": [], "candidate": []}
    timings: dict[str, list[float]] = {"previous_production": [], "candidate": []}
    for sample in samples:
        for mode in records:
            predictions, elapsed = runner.predict(sample.image, mode)
            records[mode].append((sample, predictions))
            timings[mode].append(elapsed)
    return {
        "counts": {
            "images": len({sample.entry["id"] for sample in samples}),
            "views": len(samples),
            "positive_images": len({sample.entry["id"] for sample in samples if sample.entry["set"] == "positive"}),
            "negative_images": len({sample.entry["id"] for sample in samples if sample.entry["set"] == "negative"}),
            "knife_positive_images": len(
                {
                    sample.entry["id"]
                    for sample in samples
                    if sample.entry["set"] == "positive"
                    and any(t["name"] in KNIFE_TRUTH for t in _real_truth(sample.entry))
                }
            ),
            "firearm_positive_images": len(
                {
                    sample.entry["id"]
                    for sample in samples
                    if sample.entry["set"] == "positive"
                    and any(t["name"] in FIREARM_TRUTH for t in _real_truth(sample.entry))
                }
            ),
        },
        "previous_production": {"metrics": _score(records["previous_production"], confidence), "latency_ms": _latency(timings["previous_production"])},
        "candidate": {"metrics": _score(records["candidate"], confidence), "latency_ms": _latency(timings["candidate"])},
    }


def run(args: argparse.Namespace) -> int:
    cache = Path(args.cache)
    manifest_path = cache / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    splits = _select_split(manifest)
    if len([entry for entry in splits["locked"] if entry["set"] == "negative"]) < 40:
        raise RuntimeError("locked split must contain at least 40 negative images")

    runner = DetectorRunner(
        Path(args.primary),
        Path(args.supplement),
        args.imgsz,
        args.confidence,
        args.threads,
        args.candidate_rotation,
    )
    report: dict[str, Any] = {
        "schema": "rtvis.weapon_orientation_eval.v1",
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "data": {
            "source": manifest.get("source"),
            "manifest_sha256": _sha256(manifest_path),
            "manifest_seed": manifest.get("seed"),
            "selection_seed": SEED,
            "selection": "stable SHA-256 ordering; 24 knife-positive, 24 firearm-positive, 48 negative targets for locked and development pools; development excludes locked IDs",
            "no_image_ids_in_report": True,
        },
        "models": {
            "primary": Path(args.primary).name,
            "supplement": Path(args.supplement).name,
            "imgsz": args.imgsz,
            "confidence": args.confidence,
            "supplement_confidence": runner.supplement_confidence,
            "cpu_threads": args.threads,
            "candidate_rotation": args.candidate_rotation,
        },
        "comparison": {
            "previous_production": "primary original frame + COCO knife supplement on original frame",
            "candidate": f"primary original frame + COCO knife supplement on one {args.candidate_rotation} frame, inverse-mapped and clipped",
            "same_inputs": True,
            "iou_threshold": IOU_THRESHOLD,
            "family_rule": "generic weapon agrees with any family; otherwise family must match",
            "views": ["natural", "rotated_ccw"],
            "transform_proxy": "np.rot90(image, 1); normalized boxes mapped as (y1, 1-x2, y2, 1-x1); no transformed images stored",
        },
        "splits": {},
    }
    split_names = (args.only_split,) if args.only_split else ("dev", "locked")
    for name in split_names:
        print(f"running {name}: {len(splits[name])} images x {len(VIEW_NAMES)} views x 2 variants", flush=True)
        report["splits"][name] = _run_split(runner, _samples(cache, splits[name]), args.confidence)
        print(f"completed {name}", flush=True)

    output = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(output)
    print(output)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("--cache", default="/home/ubuntu/weapon_eval")
    parser.add_argument("--primary", default=str(ROOT / "backend" / "models" / "yolov8s-oiv7.pt"))
    parser.add_argument("--supplement", default=str(ROOT / "backend" / "models" / "yolov8s.pt"))
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--confidence", type=float, default=0.25)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--candidate-rotation", choices=("ccw", "cw", "180", "none"), default="180",
                        help="supplement view; defaults to the deployed inference policy (180 degrees)")
    parser.add_argument("--only-split", choices=("dev", "locked"), help="evaluate one split only; tune on dev")
    parser.add_argument("--out")
    args = parser.parse_args()
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
