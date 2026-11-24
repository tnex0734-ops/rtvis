#!/usr/bin/env python3
"""Prepare a running RTVIS server for the documented demo workflow.

Idempotent. Uses only the public HTTP API, so it exercises the same validation, consent and
audit paths as the UI. It creates:

* two enrolled, authorized *fictional* people (SYN-A001, SYN-B001) from the sample photos,
* (fictional person C, who also appears in the sample video, is deliberately NOT registered,
  so the pipeline demonstrates the "Unknown" outcome),
* upload cameras for the bundled sample videos (processed by the real YOLOv8/InsightFace pipeline),
* one browser-camera entry for the operator's own webcam.

Usage:
    RTVIS_ADMIN_PASSWORD=... python scripts/setup_sample_env.py [--base http://127.0.0.1:3000]
                                                              [--username admin] [--with-demo-data]
"""
from __future__ import annotations

import argparse
import mimetypes
import os
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "data" / "samples"

PEOPLE = [
    {
        "full_name": "Synthetic Person A",
        "roll_number": "SYN-A001",
        "department": "Synthetic (fictional)",
        "notes": "AI-generated fictional face used for testing. Not a real person.",
        "images": ["synthetic_person_a.jpg"],
    },
    {
        "full_name": "Synthetic Person B",
        "roll_number": "SYN-B001",
        "department": "Synthetic (fictional)",
        "notes": "AI-generated fictional face used for testing. Not a real person.",
        "images": ["synthetic_person_b.jpg"],
    },
]

CAMERAS = [
    {
        "camera_code": "SAMPLE-WALK",
        "name": "Synthetic walkthrough (recorded)",
        "location_label": "Sample corridor",
        "source_type": "upload",
        "video": SAMPLES / "video" / "synthetic_walkthrough.mp4",
    },
    {
        "camera_code": "SAMPLE-PEDS",
        "name": "OpenCV pedestrian sample (recorded)",
        "location_label": "Sample street",
        "source_type": "upload",
        "video": SAMPLES / "video" / "vtest.avi",
    },
    {
        "camera_code": "BROWSER-01",
        "name": "Operator browser camera",
        "location_label": "Operator desk",
        "source_type": "browser",
        "video": None,
    },
]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", default=os.environ.get("RTVIS_BASE_URL", "http://127.0.0.1:3000"))
    parser.add_argument("--username", default=os.environ.get("RTVIS_ADMIN_USERNAME", "admin"))
    parser.add_argument("--with-demo-data", action="store_true", help="also load clearly labelled synthetic DEMO records")
    args = parser.parse_args()
    password = os.environ.get("RTVIS_ADMIN_PASSWORD")
    if not password:
        print("Set RTVIS_ADMIN_PASSWORD (the password of the administrator account).", file=sys.stderr)
        return 2

    client = httpx.Client(base_url=args.base, timeout=180)
    for _ in range(60):
        try:
            if client.get("/api/health").status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(1)
    else:
        print("Server did not become healthy.", file=sys.stderr)
        return 1

    login = client.post("/api/auth/login", json={"username": args.username, "password": password})
    if login.status_code != 200:
        print(f"Login failed: {login.status_code} {login.text}", file=sys.stderr)
        return 1
    client.headers["Authorization"] = f"Bearer {login.json()['token']}"

    # --- people --------------------------------------------------------------
    for spec in PEOPLE:
        found = client.get("/api/people", params={"q": spec["roll_number"]}).json()["items"]
        found = [p for p in found if p["roll_number"] == spec["roll_number"]]
        if found:
            person = found[0]
            print(f"person {spec['roll_number']}: exists")
        else:
            created = client.post(
                "/api/people",
                json={
                    "full_name": spec["full_name"],
                    "roll_number": spec["roll_number"],
                    "department": spec["department"],
                    "notes": spec["notes"],
                    "authorization_status": "authorized",
                    "notice_provided": True,
                    "consent_reference": "SYNTHETIC-TEST-FACE (fictional, AI-generated)",
                },
            )
            created.raise_for_status()
            person = created.json()
            print(f"person {spec['roll_number']}: created")
        if not person.get("enrollment_count"):
            files = []
            for name in spec["images"]:
                path = SAMPLES / "synthetic" / name
                files.append(("files", (path.name, path.read_bytes(), mimetypes.guess_type(path.name)[0] or "image/jpeg")))
            result = client.post(f"/api/people/{person['id']}/enroll", files=files)
            print(f"  enroll {spec['roll_number']}: {result.status_code} {result.text[:160]}")
            result.raise_for_status()

    # --- cameras -------------------------------------------------------------
    existing = {c["camera_code"]: c for c in client.get("/api/cameras").json()}
    for spec in CAMERAS:
        camera = existing.get(spec["camera_code"])
        if camera is None:
            created = client.post(
                "/api/cameras",
                json={
                    "camera_code": spec["camera_code"],
                    "name": spec["name"],
                    "location_label": spec["location_label"],
                    "source_type": spec["source_type"],
                    "enabled": True,
                    "loop_video": True,
                },
            )
            created.raise_for_status()
            camera = created.json()
            print(f"camera {spec['camera_code']}: created")
        else:
            print(f"camera {spec['camera_code']}: exists")
        video: Path | None = spec["video"]
        if video and not camera.get("has_video"):
            with video.open("rb") as handle:
                up = client.post(f"/api/cameras/{camera['id']}/video", files={"file": (video.name, handle, "video/mp4")})
            print(f"  upload {video.name}: {up.status_code}")
            up.raise_for_status()

    if args.with_demo_data:
        seeded = client.post("/api/system/demo/seed")
        print(f"demo data: {seeded.status_code} {seeded.text[:200]}")

    print("Done. Open the app, sign in and start a camera from Live monitoring.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
