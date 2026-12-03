#!/usr/bin/env python3
"""Benchmark live weapon overlays using the isolated camera ingest and viewer sockets.

The benchmark replays the bundled car-negative and rotated-knife photographs through the
actual live pipeline. It uses a temporary SQLite database, never a hosted database, and
measures server-to-viewer metadata rather than hardware or screen-paint latency.

Run it with ``backend/.venv/bin/python``. ``--checkout`` may point at another checkout
with the same bundled samples, weights, and dependencies for an A/B comparison.
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from statistics import median
from typing import Any

import cv2
import httpx
from websockets.sync.client import connect

ROOT = Path(__file__).resolve().parents[1]
FPS = 8
PREROLL_FRAMES = 48
WARMUP_PREROLL_FRAMES = 64
TAIL_FRAMES = 16
PRESENTATIONS = ((750, 6), (2000, 16))


def load_frames() -> tuple[bytes, list[bytes]]:
    """Load the existing pictured sequence at the benchmark's fixed stream size."""
    folder = ROOT / "data/samples/weapons"

    def photo(filename: str):
        image = cv2.imread(str(folder / filename))
        if image is None:
            raise RuntimeError(f"Missing bundled photograph: {filename}")
        height, width = image.shape[:2]
        return cv2.resize(image, (800, round(height * 800 / width)), interpolation=cv2.INTER_AREA)

    def jpeg(image) -> bytes:
        ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 78])
        if not ok:
            raise RuntimeError("Could not encode benchmark photograph")
        return encoded.tobytes()

    negative = photo("openimages_negative_car_00d9efcc.jpg")
    knife = photo("openimages_knife_4b00a3af.jpg")
    height, width = knife.shape[:2]
    rotated_views = []
    for tilt in (18, 26, 33, 38, 33, 26):
        matrix = cv2.getRotationMatrix2D((width / 2, height / 2), tilt, 0.84)
        rotated = cv2.warpAffine(knife, matrix, (width, height), borderMode=cv2.BORDER_REPLICATE)
        rotated_views.append(jpeg(rotated))

    return jpeg(cv2.resize(negative, (width, height))), rotated_views


def git_identity(checkout: Path) -> dict[str, Any]:
    """Describe exactly what was tested without calling a dirty tree ``HEAD``."""
    try:
        head = subprocess.check_output(
            ["git", "-C", str(checkout), "rev-parse", "--verify", "HEAD"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        status = subprocess.check_output(
            ["git", "-C", str(checkout), "status", "--porcelain", "--untracked-files=all"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return {
            "checkout": str(checkout),
            "head_revision": None,
            "tested_revision": None,
            "working_tree": "no-git-metadata",
            "label": "archive/no Git metadata",
        }

    clean = not status
    return {
        "checkout": str(checkout),
        "head_revision": head,
        "tested_revision": head if clean else None,
        "working_tree": "clean" if clean else "dirty",
        "label": head if clean else "uncommitted working tree (HEAD not claimed as tested)",
    }


def run(
    checkout: Path,
    output: Path,
    trials: int,
) -> None:
    negative_frame, positive_frames = load_frames()
    results: list[dict[str, Any]] = []
    version = git_identity(checkout)

    with tempfile.TemporaryDirectory(prefix="rtvis-relay-bench-") as temp_dir:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]

        base_url = f"http://127.0.0.1:{port}"
        websocket_url = f"ws://127.0.0.1:{port}"
        password = "Qa9" + secrets.token_urlsafe(24)
        # Keep the server process local and prevent accidental inheritance of a hosted DSN
        # or serving credential. Each run gets a fresh temporary SQLite database.
        env = {
            key: os.environ[key]
            for key in ("PATH", "HOME", "LANG", "LD_LIBRARY_PATH")
            if key in os.environ
        }
        env.update(
            RTVIS_ENV="testing",
            REQUIRE_AUTH="true",
            ALLOW_EXTERNAL_DATABASE="false",
            DATA_DIR=temp_dir,
            DATABASE_URL=f"sqlite:///{temp_dir}/bench.db",
            MODEL_DIR=str(checkout / "backend/models"),
            RTVIS_ADMIN_USERNAME="qa",
            RTVIS_ADMIN_PASSWORD=password,
            ENABLE_VISION="true",
            INFERENCE_DEVICE="cpu",
            DEMO_ACCESS="false",
            SERVE_FRONTEND="false",
            OMP_NUM_THREADS="1",
            MKL_NUM_THREADS="1",
            OPENBLAS_NUM_THREADS="1",
        )
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--log-level",
                "error",
            ],
            cwd=checkout / "backend",
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        try:
            with httpx.Client(base_url=base_url, timeout=60, trust_env=False) as api:
                wait_for_server(api)

                def call(method: str, path: str, **kwargs: Any) -> Any:
                    response = api.request(method, path, **kwargs)
                    response.raise_for_status()
                    return response.json()

                token = call(
                    "POST",
                    "/api/auth/login",
                    json={"username": "qa", "password": password},
                )["token"]
                api.headers["Authorization"] = f"Bearer {token}"
                if call("GET", "/api/system/status")["database"] != "sqlite":
                    raise RuntimeError("Benchmark server did not use isolated SQLite")

                camera_id = call("POST", "/api/cameras/personal")["id"]
                camera_path = f"/api/cameras/{camera_id}"
                stock_settings = call("GET", "/api/settings").get("values", {})
                configured_classes = stock_settings.get("weapon_classes")

                def channel(name: str):
                    ticket = call("POST", "/api/auth/ws-ticket")["ticket"]
                    return connect(
                        f"{websocket_url}/ws/cameras/{camera_id}/{name}?ticket={ticket}",
                        compression=None,
                        proxy=None,
                    )

                for presentation_ms, presentation_frames in PRESENTATIONS:
                    for trial_number in range(trials + 1):
                        warmup = trial_number == 0
                        row = measure_trial(
                            api=api,
                            camera_path=camera_path,
                            camera_id=camera_id,
                            channel=channel,
                            negative_frame=negative_frame,
                            positive_frames=positive_frames,
                            presentation_ms=presentation_ms,
                            presentation_frames=16 if warmup else presentation_frames,
                            trial_number=trial_number,
                            warmup=warmup,
                            preroll_frames=WARMUP_PREROLL_FRAMES if warmup else PREROLL_FRAMES,
                        )
                        print(
                            f"{'warm-up' if warmup else 'measured'} "
                            f"duration={presentation_ms}ms trial={trial_number if not warmup else '-'} "
                            f"initial={format_timing(row['initial_overlay_ms'])} "
                            f"confirmed={format_timing(row['confirmed_overlay_ms'])} "
                            f"new_persisted_alerts={row['new_persisted_alerts']} "
                            f"negative_analyzed={row['negative_preroll_analyzed_frames']}",
                            flush=True,
                        )
                        if not warmup:
                            results.append(row)
        finally:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()

    summaries = {
        str(duration_ms): summarize_duration(results, duration_ms)
        for duration_ms, _ in PRESENTATIONS
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": version,
        "fps": FPS,
        "presentations": [
            {"duration_ms": duration_ms, "frames": frame_count}
            for duration_ms, frame_count in PRESENTATIONS
        ],
        "trials_per_duration": trials,
        "preroll_frames": PREROLL_FRAMES,
        "tail_frames": TAIL_FRAMES,
        "stock_settings": {
            key: stock_settings.get(key)
            for key in (
                "weapon_detection_enabled",
                "weapon_confidence",
                "weapon_classes",
                "weapon_frame_interval",
                "weapon_min_hits",
                "weapon_alert_cooldown_seconds",
            )
        },
        "configured_weapon_classes": configured_classes,
        "trials": results,
        "summaries": summaries,
    }
    output.write_text(json.dumps(payload, indent=2) + "\n")


def wait_for_server(api: httpx.Client) -> None:
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        try:
            if api.get("/api/health").status_code == 200:
                return
        except httpx.TransportError:
            pass
        time.sleep(0.2)
    raise RuntimeError("Isolated server did not start")


def format_timing(milliseconds: int | None) -> str:
    """Format an optional overlay timing for concise, unambiguous progress output."""
    return "n/a" if milliseconds is None else f"{milliseconds}ms"


def persisted_weapon_alerts(api: httpx.Client, camera_id: str) -> int:
    """Return the database-backed total for this camera, not an in-memory counter."""
    page = api.get(
        "/api/events",
        params={
            "camera_id": camera_id,
            "event_type": "weapon_detected",
            "page_size": 1,
        },
    )
    page.raise_for_status()
    return int(page.json()["total"])


def settled_persisted_count(api: httpx.Client, camera_id: str, initial: int) -> int:
    """Allow the worker's final evidence write to commit before measuring the delta."""
    last = initial
    stable_reads = 0
    deadline = time.monotonic() + 6
    while time.monotonic() < deadline:
        current = persisted_weapon_alerts(api, camera_id)
        if current == last:
            stable_reads += 1
            if stable_reads >= 3:
                return current
        else:
            last = current
            stable_reads = 0
        time.sleep(0.2)
    return last


def measure_trial(
    *,
    api: httpx.Client,
    camera_path: str,
    camera_id: str,
    channel,
    negative_frame: bytes,
    positive_frames: list[bytes],
    presentation_ms: int,
    presentation_frames: int,
    trial_number: int,
    warmup: bool,
    preroll_frames: int,
) -> dict[str, Any]:
    """Run one isolated camera epoch and return a JSON-serializable measurement row."""
    api.post(camera_path + "/start").raise_for_status()
    ready_deadline = time.monotonic() + 90
    while True:
        status = api.get(camera_path + "/status")
        status.raise_for_status()
        state = status.json()["runtime"]["state"]
        if state in ("waiting_for_browser", "running"):
            break
        if time.monotonic() > ready_deadline:
            raise RuntimeError("Camera worker not ready")
        time.sleep(0.1)

    observed: list[dict[str, Any]] = []
    faults: list[str] = []
    closing = threading.Event()
    onset: float | None = None
    before_alerts = persisted_weapon_alerts(api, camera_id)

    try:
        with channel("stream") as viewer, channel("ingest") as ingest:

            def read_viewer() -> None:
                while not closing.is_set():
                    try:
                        packet = viewer.recv(timeout=1)
                    except TimeoutError:
                        continue
                    except Exception:
                        if not closing.is_set():
                            faults.append("viewer closed early")
                        return
                    if not isinstance(packet, str):
                        continue
                    metadata = json.loads(packet)
                    if metadata.get("type") != "frame":
                        continue
                    overlays = [
                        dict(item)
                        for item in metadata.get("detections", [])
                        if item.get("kind") == "weapon"
                    ]
                    weapon = metadata.get("weapon") or {}
                    observed.append(
                        {
                            "at": time.monotonic(),
                            "frames_processed": int(metadata.get("frames_processed", 0)),
                            "weapon_frames_analysed": int(weapon.get("frames_analysed", 0)),
                            "overlays": overlays,
                        }
                    )

            reader = threading.Thread(target=read_viewer, name="relay-benchmark-reader", daemon=True)
            reader.start()
            stream_start = time.monotonic()
            for frame_number in range(preroll_frames + presentation_frames + TAIL_FRAMES):
                deadline = stream_start + frame_number / FPS
                time.sleep(max(0.0, deadline - time.monotonic()))
                in_presentation = preroll_frames <= frame_number < preroll_frames + presentation_frames
                if in_presentation and onset is None:
                    onset = time.monotonic()
                frame = (
                    positive_frames[(frame_number - preroll_frames) % len(positive_frames)]
                    if in_presentation
                    else negative_frame
                )
                ingest.send(frame)
            # Let the final viewer metadata and DB write become observable before closing.
            time.sleep(0.5)
            closing.set()
            reader.join(timeout=2)
    finally:
        api.post(camera_path + "/stop").raise_for_status()

    if onset is None:
        raise RuntimeError("Presentation onset was never set")
    if faults:
        raise RuntimeError("; ".join(faults))
    if not observed:
        raise RuntimeError("No frame metadata received")

    negative_observed = [item for item in observed if item["at"] < onset]
    negative_analyzed = max(
        (item["weapon_frames_analysed"] for item in negative_observed),
        default=0,
    )
    if negative_analyzed < 1:
        raise RuntimeError("Negative preroll produced no analyzed weapon frames")

    negative_classes = sorted(
        {
            overlay.get("class")
            for item in negative_observed
            for overlay in item["overlays"]
            if overlay.get("class")
        }
    )
    if negative_classes:
        raise RuntimeError(f"Negative preroll produced weapon overlays: {negative_classes}")

    measured_observed = [item for item in observed if item["at"] >= onset]
    initial = next((item for item in measured_observed if item["overlays"]), None)
    confirmed = next(
        (
            item
            for item in measured_observed
            if any(overlay.get("confirmed") is True for overlay in item["overlays"])
        ),
        None,
    )
    after_alerts = settled_persisted_count(api, camera_id, before_alerts)

    def overlay_classes(item: dict[str, Any] | None) -> list[str]:
        return sorted(
            {
                overlay["class"]
                for overlay in (item or {}).get("overlays", [])
                if overlay.get("class")
            }
        )

    def relative_ms(item: dict[str, Any] | None) -> int | None:
        return None if item is None else round((item["at"] - onset) * 1000)

    return {
        "duration_ms": presentation_ms,
        "presentation_frames": presentation_frames,
        "trial": trial_number,
        "initial_overlay_ms": relative_ms(initial),
        "initial_overlay_classes": overlay_classes(initial),
        "initial_overlay": (initial or {}).get("overlays"),
        "confirmed_overlay_ms": relative_ms(confirmed),
        "confirmed_overlay_classes": overlay_classes(confirmed),
        "confirmed_overlay": (confirmed or {}).get("overlays"),
        "new_persisted_alerts": after_alerts - before_alerts,
        "persisted_alerts_before": before_alerts,
        "persisted_alerts_after": after_alerts,
        "negative_preroll_analyzed_frames": negative_analyzed,
        "negative_preroll_overlay_classes": negative_classes,
        "negative_preroll_metadata_frames": len(negative_observed),
        "viewer_frame_count": len(observed),
        "max_frames_processed": max(item["frames_processed"] for item in observed),
        "max_weapon_frames_analysed": max(item["weapon_frames_analysed"] for item in observed),
    }


def summarize_duration(rows: list[dict[str, Any]], duration_ms: int) -> dict[str, Any]:
    """Summarize measured rows while preserving missing-overlay cases as nulls."""
    selected = [row for row in rows if row["duration_ms"] == duration_ms]

    def median_or_none(key: str) -> float | None:
        values = [row[key] for row in selected if row[key] is not None]
        return median(values) if values else None

    return {
        "trials": len(selected),
        "median_initial_overlay_ms": median_or_none("initial_overlay_ms"),
        "median_confirmed_overlay_ms": median_or_none("confirmed_overlay_ms"),
        "new_persisted_alerts": [row["new_persisted_alerts"] for row in selected],
        "negative_preroll_analyzed_frames": [
            row["negative_preroll_analyzed_frames"] for row in selected
        ],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--trials", type=int, default=5)
    args = parser.parse_args()
    if not 1 <= args.trials <= 50:
        parser.error("trials must be in 1..50")
    run(args.checkout.resolve(), args.output, args.trials)
