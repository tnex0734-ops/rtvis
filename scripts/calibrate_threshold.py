#!/usr/bin/env python3
"""Calibrate the face-recognition threshold on an authorized validation set.

Measures genuine (same person) and impostor (different people) ArcFace cosine
similarities with the same InsightFace model and quality checks RTVIS uses, then prints
the false-match rate (FMR) and false-non-match rate (FNMR) for a range of thresholds.

Dataset layout (one folder per person, two or more images each for genuine pairs):

    validation/
      CSE2024017/  front.jpg  corridor_cam2.jpg  low_light.jpg
      CSE2024021/  ...

Only use images of people who have consented to this processing.

Usage (from the repository root):

    backend/.venv/bin/python scripts/calibrate_threshold.py --dataset validation/ [--target-fmr 0.001]
    backend/.venv/bin/python scripts/calibrate_threshold.py --samples      # bundled fictional samples

The script reports the lowest threshold whose measured FMR is at or below the target and,
when the two distributions do not overlap, the separation gap between the strongest
impostor and the weakest genuine pair. Small validation sets give coarse estimates:
choose a value inside the gap that leaves margin on both sides (more on the impostor side
when a false match is costlier), quote the pair counts with any rate, and set the value in
Settings -> Recognition & processing.
"""
from __future__ import annotations

import argparse
import itertools
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("RTVIS_ENV", "development")

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def _bundled_samples(tmp: Path) -> Path:
    """Arrange the bundled fictional sample photos into the per-person layout."""
    syn = ROOT / "data" / "samples" / "synthetic"
    layout = {
        "SYN-A001": ["synthetic_person_a.jpg", "synthetic_person_a_alt.jpg"],
        "SYN-B001": ["synthetic_person_b.jpg", "synthetic_person_b_alt.jpg"],
        "SYN-C001": ["synthetic_person_c.jpg"],
    }
    for person, files in layout.items():
        folder = tmp / person
        folder.mkdir(parents=True, exist_ok=True)
        for name in files:
            (folder / name).symlink_to(syn / name)
    return tmp


def _load_embeddings(dataset: Path):
    import cv2

    from app.vision.registry import VISION

    analyzer = VISION.face_analyzer()
    embeddings: dict[str, list[tuple[str, object]]] = {}
    rejected = 0
    for folder in sorted(p for p in dataset.iterdir() if p.is_dir()):
        for path in sorted(p for p in folder.iterdir() if p.suffix.lower() in IMAGE_SUFFIXES):
            image = cv2.imread(str(path))
            if image is None:
                print(f"  skip {folder.name}/{path.name}: unreadable", file=sys.stderr)
                rejected += 1
                continue
            report = analyzer.enrollment_quality(image)
            if not report.accepted or report.embedding is None:
                print(f"  skip {folder.name}/{path.name}: {report.reason}", file=sys.stderr)
                rejected += 1
                continue
            embeddings.setdefault(folder.name, []).append((path.name, report.embedding))
    return embeddings, rejected, analyzer.model_name


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--dataset", type=Path, help="folder with one sub-folder of images per person")
    group.add_argument("--samples", action="store_true", help="use the bundled fictional sample photos")
    parser.add_argument("--target-fmr", type=float, default=0.0, help="maximum acceptable false-match rate (default 0)")
    parser.add_argument("--min", dest="t_min", type=float, default=0.20)
    parser.add_argument("--max", dest="t_max", type=float, default=0.85)
    parser.add_argument("--step", type=float, default=0.05)
    args = parser.parse_args()

    from app.vision.face import cosine_similarity

    with tempfile.TemporaryDirectory() as tmp:
        dataset = _bundled_samples(Path(tmp)) if args.samples else args.dataset
        if not dataset or not dataset.is_dir():
            print(f"Dataset folder not found: {dataset}", file=sys.stderr)
            return 2
        embeddings, rejected, model = _load_embeddings(dataset)

    people = list(embeddings)
    genuine = [
        (person, a[0], b[0], cosine_similarity(a[1], b[1]))
        for person in people
        for a, b in itertools.combinations(embeddings[person], 2)
    ]
    impostor = [
        (p1, p2, cosine_similarity(a[1], b[1]))
        for p1, p2 in itertools.combinations(people, 2)
        for a in embeddings[p1]
        for b in embeddings[p2]
    ]
    images = sum(len(v) for v in embeddings.values())
    print(f"model {model}: {len(people)} people, {images} usable images ({rejected} rejected by quality checks)")
    print(f"pairs: {len(genuine)} genuine, {len(impostor)} impostor")
    if not genuine or not impostor:
        print("Need at least one person with two images and at least two people.", file=sys.stderr)
        return 1

    g = sorted(s for *_, s in genuine)
    i = sorted(s for *_, s in impostor)
    print(f"genuine similarity : min {g[0]:.3f}  median {g[len(g) // 2]:.3f}  max {g[-1]:.3f}")
    print(f"impostor similarity: min {i[0]:.3f}  median {i[len(i) // 2]:.3f}  max {i[-1]:.3f}")
    print()
    print(f"{'threshold':>9} {'FMR':>8} {'FNMR':>8}   (FMR = impostor pairs >= t, FNMR = genuine pairs < t)")
    recommended = None
    steps = int(round((args.t_max - args.t_min) / args.step)) + 1
    for k in range(steps):
        t = round(args.t_min + k * args.step, 4)
        fmr = sum(s >= t for s in i) / len(i)
        fnmr = sum(s < t for s in g) / len(g)
        marker = ""
        if recommended is None and fmr <= args.target_fmr:
            recommended = (t, fmr, fnmr)
            marker = f"  <- lowest threshold with FMR <= {args.target_fmr:g}"
        print(f"{t:>9.2f} {fmr:>8.4f} {fnmr:>8.4f}{marker}")
    print()
    for person, a, b, s in sorted(genuine, key=lambda x: x[3])[:5]:
        print(f"weakest genuine pair: {person}: {a} vs {b} = {s:.3f}")
    for p1, p2, s in sorted(impostor, key=lambda x: -x[2])[:3]:
        print(f"strongest impostor pair: {p1} vs {p2} = {s:.3f}")
    print()
    if recommended:
        t, fmr, fnmr = recommended
        print(f"Lowest threshold meeting the FMR target: {t:.2f} (FMR {fmr:.4f}, FNMR {fnmr:.4f}; "
              f"{len(impostor)} impostor / {len(genuine)} genuine pairs).")
    else:
        print("No threshold in range meets the FMR target; extend --max or review the dataset.")
    if i[-1] < g[0]:
        print(f"Separation gap: strongest impostor {i[-1]:.3f} -> weakest genuine {g[0]:.3f} "
              f"(midpoint {(i[-1] + g[0]) / 2:.3f}). Choose a threshold inside the gap with margin on both sides.")
    else:
        print(f"Distributions overlap (strongest impostor {i[-1]:.3f} >= weakest genuine {g[0]:.3f}): "
              "every threshold trades false matches against misses; improve enrollment images or cameras.")
    print("Live video usually scores lower than still photos (pose, blur, light); include frames from your cameras.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
