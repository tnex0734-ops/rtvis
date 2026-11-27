#!/usr/bin/env python3
"""Measure weapon-class detection on held-out Open Images V7 validation photos.

The script exists so the numbers quoted in docs/MODELS.md and docs/TEST_RESULTS.md can be
reproduced, and so a different model or threshold can be judged the same way before it is adopted.

    # 1. download annotations + images (about 300 MB, cached; safe to re-run)
    backend/.venv/bin/python scripts/weapon_eval.py fetch --cache data/runtime/weapon_eval

    # 2. run one or more weight files over the cached set and write the report
    backend/.venv/bin/python scripts/weapon_eval.py run --cache data/runtime/weapon_eval \
        --weights backend/models/yolov8n-oiv7.pt backend/models/yolov8n.pt \
        --out docs/evidence/weapon_model_eval.txt

What is measured
* Positives: every validation image with at least one real (non-depiction) box of a weapon class.
* Negatives: a seeded random sample of validation images with no weapon-class box and no
  human-verified positive weapon image label; half of them contain people.
* Sensitivity: share of positive images that raise at least one alert, and share of ground-truth
  boxes that are localised (IoU >= 0.5) by an alert box, per class and per object size.
* False alerts: share of negative images that raise at least one alert.
* CPU latency of the weapon model alone.

Limits that the report repeats: these are Flickr photographs, not CCTV footage; negatives are
"not annotated as containing a weapon", which is weaker than "verified weapon-free".
"""

from __future__ import annotations

import argparse
import concurrent.futures
import csv
import json
import random
import statistics
import sys
import time
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SOURCES = {
    "classes.csv": "https://storage.googleapis.com/openimages/v7/oidv7-class-descriptions-boxable.csv",
    "boxes.csv": "https://storage.googleapis.com/openimages/v5/validation-annotations-bbox.csv",
    "images.csv": "https://storage.googleapis.com/openimages/2018_04/validation/validation-images-with-rotation.csv",
    "labels.csv": "https://storage.googleapis.com/openimages/v5/validation-annotations-human-imagelabels-boxable.csv",
}
IMAGE_URL = "https://s3.amazonaws.com/open-images-dataset/validation/{image_id}.jpg"

# Open Images display name -> family. The families are only used to group the report.
FAMILIES = {
    "Knife": "bladed",
    "Kitchen knife": "bladed",
    "Dagger": "bladed",
    "Sword": "bladed",
    "Axe": "bladed",
    "Handgun": "firearm",
    "Rifle": "firearm",
    "Shotgun": "firearm",
    "Weapon": "generic",
    "Baseball bat": "tool",
    "Scissors": "tool",
    "Hammer": "tool",
    "Chainsaw": "tool",
    "Bow and arrow": "tool",
}
PERSON_CLASSES = {"Person", "Man", "Woman", "Boy", "Girl"}
THRESHOLDS = (0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.50, 0.60)
SIZE_BUCKETS = (("small <1% of frame", 0.0, 0.01), ("medium 1-10%", 0.01, 0.10), ("large >10%", 0.10, 1.01))


def canonical(name: str) -> str:
    return " ".join(name.lower().replace("_", " ").split())


CANONICAL_FAMILY = {canonical(name): family for name, family in FAMILIES.items()}


# --------------------------------------------------------------------------- fetch


def _download(url: str, target: Path, attempts: int = 3) -> bool:
    if target.exists() and target.stat().st_size > 0:
        return True
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(url, timeout=60) as response:
                data = response.read()
            if not data:
                raise ValueError("empty body")
            tmp = target.with_suffix(target.suffix + ".part")
            tmp.write_bytes(data)
            tmp.replace(target)
            return True
        except Exception as exc:  # network errors are retried, then reported
            if attempt == attempts - 1:
                print(f"  failed {url}: {exc}", file=sys.stderr)
            time.sleep(1.5 * (attempt + 1))
    return False


def fetch(args: argparse.Namespace) -> int:
    cache = Path(args.cache)
    (cache / "images").mkdir(parents=True, exist_ok=True)
    for name, url in SOURCES.items():
        print(f"annotations: {name}")
        if not _download(url, cache / name):
            return 1

    names: dict[str, str] = {}
    with open(cache / "classes.csv", newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            names[row["LabelName"]] = row["DisplayName"]
    weapon_mids = {mid for mid, name in names.items() if name in FAMILIES}

    truth: dict[str, list[dict]] = defaultdict(list)
    has_person: set[str] = set()
    with open(cache / "boxes.csv", newline="") as handle:
        for row in csv.DictReader(handle):
            name = names.get(row["LabelName"])
            if name in PERSON_CLASSES:
                has_person.add(row["ImageID"])
            if name not in FAMILIES:
                continue
            truth[row["ImageID"]].append(
                {
                    "name": name,
                    "box": [float(row["XMin"]), float(row["YMin"]), float(row["XMax"]), float(row["YMax"])],
                    "group": row["IsGroupOf"] == "1",
                    "depiction": row["IsDepiction"] == "1",
                    "occluded": row["IsOccluded"] == "1",
                    "truncated": row["IsTruncated"] == "1",
                }
            )

    labelled_positive: set[str] = set()
    with open(cache / "labels.csv", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["LabelName"] in weapon_mids and row["Confidence"] == "1":
                labelled_positive.add(row["ImageID"])

    info: dict[str, dict] = {}
    with open(cache / "images.csv", newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            info[row["ImageID"]] = {
                "license": row["License"],
                "author": row["Author"],
                "landing_url": row["OriginalLandingURL"],
            }

    positives = sorted(i for i, boxes in truth.items() if any(not b["depiction"] for b in boxes))
    pool = sorted(i for i in info if i not in truth and i not in labelled_positive)
    rng = random.Random(args.seed)
    with_people = [i for i in pool if i in has_person]
    without_people = [i for i in pool if i not in has_person]
    half = args.negatives // 2
    negatives = sorted(rng.sample(with_people, half) + rng.sample(without_people, args.negatives - half))

    manifest = {
        "source": "Open Images V7 validation split (box annotations v5, boxable classes)",
        "seed": args.seed,
        "images": [],
    }
    for image_id in positives:
        manifest["images"].append({"id": image_id, "set": "positive", "person": image_id in has_person,
                                   "truth": truth[image_id], **info.get(image_id, {})})
    for image_id in negatives:
        manifest["images"].append({"id": image_id, "set": "negative", "person": image_id in has_person,
                                   "truth": [], **info.get(image_id, {})})

    wanted = [entry["id"] for entry in manifest["images"]]
    print(f"images: {len(positives)} positive, {len(negatives)} negative; downloading missing files…")

    def grab(image_id: str) -> tuple[str, bool]:
        return image_id, _download(IMAGE_URL.format(image_id=image_id), cache / "images" / f"{image_id}.jpg")

    done = 0
    failed: list[str] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool_exec:
        for image_id, ok in pool_exec.map(grab, wanted):
            done += 1
            if not ok:
                failed.append(image_id)
            if done % 100 == 0 or done == len(wanted):
                print(f"  {done}/{len(wanted)}")
    manifest["images"] = [entry for entry in manifest["images"] if entry["id"] not in set(failed)]
    (cache / "manifest.json").write_text(json.dumps(manifest, indent=1))
    licences = Counter(entry.get("license", "") for entry in manifest["images"])
    print(f"manifest written: {len(manifest['images'])} images, {len(failed)} failed downloads")
    print("licences:", dict(licences))
    return 0


# --------------------------------------------------------------------------- run


def _iou(a: list[float], b: list[float]) -> float:
    x1, y1, x2, y2 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    if inter <= 0:
        return 0.0
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def _inside(pred: list[float], group: list[float]) -> float:
    """Share of the predicted box that lies inside a group-of / depiction region."""
    x1, y1, x2, y2 = max(pred[0], group[0]), max(pred[1], group[1]), min(pred[2], group[2]), min(pred[3], group[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    area = (pred[2] - pred[0]) * (pred[3] - pred[1])
    return inter / area if area > 0 else 0.0


def _predict(weights: Path, manifest: dict, cache: Path, imgsz: int, floor: float) -> dict:
    import cv2
    from ultralytics import YOLO

    model = YOLO(str(weights))
    model_names = {int(k): canonical(v) for k, v in model.names.items()}
    class_ids = sorted(k for k, v in model_names.items() if v in CANONICAL_FAMILY)
    predictions: dict[str, list] = {}
    timings: list[float] = []
    for index, entry in enumerate(manifest["images"]):
        image = cv2.imread(str(cache / "images" / f"{entry['id']}.jpg"))
        if image is None:
            continue
        height, width = image.shape[:2]
        started = time.perf_counter()
        result = model.predict(image, conf=floor, imgsz=imgsz, classes=class_ids, device="cpu", verbose=False)[0]
        elapsed = (time.perf_counter() - started) * 1000
        if index >= 5:  # the first calls include lazy initialisation
            timings.append(elapsed)
        found = []
        for box in result.boxes:
            x1, y1, x2, y2 = (float(v) for v in box.xyxy[0])
            found.append({"name": model_names[int(box.cls[0])], "conf": float(box.conf[0]),
                          "box": [x1 / width, y1 / height, x2 / width, y2 / height]})
        predictions[entry["id"]] = found
    return {
        "weights": weights.name,
        "classes": [model_names[i] for i in class_ids],
        "num_model_classes": len(model_names),
        "predictions": predictions,
        "latency_ms": {
            "median": round(statistics.median(timings), 1),
            "p95": round(sorted(timings)[int(len(timings) * 0.95) - 1], 1),
            "mean": round(statistics.fmean(timings), 1),
            "frames": len(timings),
        },
    }


def _score(run: dict, manifest: dict, alert_classes: set[str], threshold: float) -> dict:
    positive_images = Counter()
    positive_hits = Counter()
    positive_localised = Counter()
    box_total = Counter()
    box_found = Counter()
    size_total = Counter()
    size_found = Counter()
    family_total = Counter()
    family_correct = Counter()
    negatives = {"all": 0, "person": 0, "no person": 0}
    negative_alerts = {"all": 0, "person": 0, "no person": 0}
    negative_boxes = 0
    unmatched_on_positives = 0
    true_boxes = 0
    false_alert_classes = Counter()
    false_alert_ids: list[str] = []

    for entry in manifest["images"]:
        preds = [p for p in run["predictions"].get(entry["id"], [])
                 if p["conf"] >= threshold and p["name"] in alert_classes]
        if entry["set"] == "negative":
            strata = ("all", "person" if entry["person"] else "no person")
            for key in strata:
                negatives[key] += 1
                negative_alerts[key] += bool(preds)
            negative_boxes += len(preds)
            if preds:
                false_alert_ids.append(entry["id"])
                false_alert_classes.update(p["name"] for p in preds)
            continue

        real = [t for t in entry["truth"] if not t["depiction"] and not t["group"]]
        soft = [t for t in entry["truth"] if t["depiction"] or t["group"]]
        used: set[int] = set()
        image_localised = False
        for target in real:
            best, best_index = 0.0, -1
            for index, pred in enumerate(preds):
                overlap = _iou(pred["box"], target["box"])
                if overlap > best:
                    best, best_index = overlap, index
            name = target["name"]
            area = (target["box"][2] - target["box"][0]) * (target["box"][3] - target["box"][1])
            bucket = next(label for label, low, high in SIZE_BUCKETS if low <= area < high)
            box_total[name] += 1
            size_total[bucket] += 1
            if best >= 0.5:
                used.add(best_index)
                box_found[name] += 1
                size_found[bucket] += 1
                image_localised = True
                family = FAMILIES[name]
                family_total[family] += 1
                predicted_family = CANONICAL_FAMILY[preds[best_index]["name"]]
                family_correct[family] += predicted_family == family or "generic" in (family, predicted_family)
        for index, pred in enumerate(preds):
            if index in used:
                true_boxes += 1
            elif any(_iou(pred["box"], t["box"]) >= 0.5 for t in real):
                true_boxes += 1  # duplicate box on an already-found weapon: not a false alert
            elif any(_inside(pred["box"], t["box"]) >= 0.5 for t in soft):
                image_localised = image_localised or True
            else:
                unmatched_on_positives += 1
        for name in {t["name"] for t in entry["truth"] if not t["depiction"]}:
            positive_images[name] += 1
            positive_hits[name] += bool(preds)
            positive_localised[name] += image_localised
        positive_images["ANY"] += 1
        positive_hits["ANY"] += bool(preds)
        positive_localised["ANY"] += image_localised

    false_boxes = unmatched_on_positives + negative_boxes
    return {
        "threshold": threshold,
        "positive_images": dict(positive_images),
        "positive_hits": dict(positive_hits),
        "positive_localised": dict(positive_localised),
        "box_total": dict(box_total),
        "box_found": dict(box_found),
        "size_total": dict(size_total),
        "size_found": dict(size_found),
        "family_total": dict(family_total),
        "family_correct": dict(family_correct),
        "negatives": negatives,
        "negative_alerts": negative_alerts,
        "negative_boxes": negative_boxes,
        "unmatched_on_positives": unmatched_on_positives,
        "true_boxes": true_boxes,
        "box_precision": round(true_boxes / (true_boxes + false_boxes), 3) if true_boxes + false_boxes else None,
        "false_alert_classes": dict(false_alert_classes),
        "false_alert_ids": false_alert_ids,
    }


def _pct(part: int, whole: int) -> str:
    return f"{part:4d}/{whole:<4d} {100 * part / whole:5.1f}%" if whole else "   -/-        -  "


def _report(runs: list[dict], manifest: dict, alert_sets: dict[str, set[str]], detail_at: float) -> str:
    counts = Counter(entry["set"] for entry in manifest["images"])
    lines = [
        "RTVIS weapon-class detection — measured on Open Images V7 validation photographs",
        "=" * 82,
        f"generated     : {time.strftime('%Y-%m-%d %H:%M:%S %Z')}",
        f"evaluation set: {counts['positive']} positive images (>=1 real weapon-class box), "
        f"{counts['negative']} negative images (seed {manifest['seed']})",
        "image source  : Open Images V7 validation split; Flickr photographs, CC BY 2.0",
        "ground truth  : human-drawn boxes; depictions and group-of boxes are not counted as targets",
        "",
        "Read this before the numbers",
        "- 'alert' means at least one weapon-class box at or above the confidence threshold.",
        "- 'localised' means an alert box overlaps a ground-truth weapon box with IoU >= 0.5.",
        "- Negatives are images without weapon annotations. That is weaker than verified weapon-free.",
        "- These are photographs, often close-ups. CCTV footage has smaller, blurrier objects: expect",
        "  lower sensitivity there (see the object-size table).",
        "",
    ]
    for run in runs:
        lines += [
            "-" * 82,
            f"MODEL {run['weights']}  ({run['num_model_classes']} classes; weapon-relevant: {', '.join(run['classes'])})",
            f"CPU latency per image, weapon model only: median {run['latency_ms']['median']} ms, "
            f"mean {run['latency_ms']['mean']} ms, p95 {run['latency_ms']['p95']} ms over {run['latency_ms']['frames']} images",
            "",
        ]
        for set_name, alert_classes in alert_sets.items():
            usable = alert_classes & set(run["classes"])
            if not usable:
                continue
            lines += [f"Alert classes [{set_name}]: {', '.join(sorted(usable))}", ""]
            lines.append("  conf   positive images     localised           false alerts on     with people         "
                         "without people      box")
            lines.append("         raising an alert    (IoU>=0.5)          negative images                         "
                         "                    precision")
            scored = {t: _score(run, manifest, usable, t) for t in THRESHOLDS}
            for threshold, s in scored.items():
                lines.append(
                    f"  {threshold:.2f}   {_pct(s['positive_hits'].get('ANY', 0), s['positive_images'].get('ANY', 0))}"
                    f"   {_pct(s['positive_localised'].get('ANY', 0), s['positive_images'].get('ANY', 0))}"
                    f"   {_pct(s['negative_alerts']['all'], s['negatives']['all'])}"
                    f"   {_pct(s['negative_alerts']['person'], s['negatives']['person'])}"
                    f"   {_pct(s['negative_alerts']['no person'], s['negatives']['no person'])}"
                    f"   {s['box_precision']}"
                )
            detail = scored[detail_at]
            lines += ["", f"  Per ground-truth class at confidence {detail_at:.2f}",
                      "  class            images with an alert   ground-truth boxes localised"]
            for name in FAMILIES:
                if detail["positive_images"].get(name):
                    lines.append(
                        f"  {name:15s}  {_pct(detail['positive_hits'].get(name, 0), detail['positive_images'][name])}"
                        f"      {_pct(detail['box_found'].get(name, 0), detail['box_total'].get(name, 0))}"
                    )
            lines += ["", f"  Ground-truth boxes localised by object size at confidence {detail_at:.2f}"]
            for label, _, _ in SIZE_BUCKETS:
                lines.append(f"  {label:20s} {_pct(detail['size_found'].get(label, 0), detail['size_total'].get(label, 0))}")
            lines += ["", f"  Family agreement for localised boxes at confidence {detail_at:.2f} "
                          "(generic 'weapon' counts as agreeing)"]
            for family in ("bladed", "firearm", "generic", "tool"):
                if detail["family_total"].get(family):
                    lines.append(f"  {family:10s} {_pct(detail['family_correct'].get(family, 0), detail['family_total'][family])}")
            if detail["false_alert_classes"]:
                classes = ", ".join(f"{k} x{v}" for k, v in sorted(detail["false_alert_classes"].items(), key=lambda kv: -kv[1]))
                lines += ["", f"  Classes raised on negative images at {detail_at:.2f}: {classes}"]
            lines.append("")
    return "\n".join(lines) + "\n"


def run(args: argparse.Namespace) -> int:
    cache = Path(args.cache)
    manifest = json.loads((cache / "manifest.json").read_text())
    default_alert = {"knife", "kitchen knife", "dagger", "sword", "axe", "handgun", "rifle", "shotgun", "weapon"}
    alert_sets = {
        "default": default_alert,
        "default + tools": default_alert | {"baseball bat", "scissors", "hammer", "chainsaw", "bow and arrow"},
    }
    runs = []
    for weights in args.weights:
        path = Path(weights)
        stored = cache / f"predictions_{path.stem}_{args.imgsz}.json"
        if stored.exists() and not args.fresh:
            result = json.loads(stored.read_text())
        else:
            print(f"running {path.name} at imgsz {args.imgsz} on {len(manifest['images'])} images…")
            result = _predict(path, manifest, cache, args.imgsz, floor=0.05)
            stored.write_text(json.dumps(result))
        runs.append(result)
    report = _report(runs, manifest, alert_sets, args.detail_at)
    print(report)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(report)
    if args.json:
        summary = {
            run_["weights"]: {
                name: [_score(run_, manifest, classes & set(run_["classes"]), t) for t in THRESHOLDS]
                for name, classes in alert_sets.items() if classes & set(run_["classes"])
            }
            for run_ in runs
        }
        Path(args.json).write_text(json.dumps(summary, indent=1))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    fetch_parser = commands.add_parser("fetch", help="download annotations and the evaluation images")
    fetch_parser.add_argument("--cache", default=str(ROOT / "data" / "runtime" / "weapon_eval"))
    fetch_parser.add_argument("--negatives", type=int, default=600)
    fetch_parser.add_argument("--seed", type=int, default=20261126)
    fetch_parser.set_defaults(handler=fetch)
    run_parser = commands.add_parser("run", help="run weights over the cached set and report")
    run_parser.add_argument("--cache", default=str(ROOT / "data" / "runtime" / "weapon_eval"))
    run_parser.add_argument("--weights", nargs="+", required=True)
    run_parser.add_argument("--imgsz", type=int, default=640)
    run_parser.add_argument("--detail-at", type=float, default=0.35, choices=THRESHOLDS)
    run_parser.add_argument("--out")
    run_parser.add_argument("--json")
    run_parser.add_argument("--fresh", action="store_true", help="ignore cached predictions")
    run_parser.set_defaults(handler=run)
    args = parser.parse_args()
    return args.handler(args)


if __name__ == "__main__":
    raise SystemExit(main())
