#!/usr/bin/env python3
"""End-to-end smoke test against a running RTVIS instance (for example the Docker image).

Run ``scripts/setup_sample_env.py`` against the same server first, so that the fictional
people SYN-A001 / SYN-B001 are enrolled and the SAMPLE-WALK upload camera exists.

Usage:
    RTVIS_ADMIN_PASSWORD=... python scripts/container_smoke.py --base http://127.0.0.1:3100

Everything goes through the public HTTP API. The script prints measured values (fps,
latency, event counts, similarity scores); it never asserts made-up constants. The exit
code is non-zero on the first failed check.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import httpx


def check(ok: bool, message: str) -> None:
    print(("PASS  " if ok else "FAIL  ") + message)
    if not ok:
        sys.exit(1)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", default=os.environ.get("RTVIS_BASE_URL", "http://127.0.0.1:3100"))
    parser.add_argument("--username", default=os.environ.get("RTVIS_ADMIN_USERNAME", "admin"))
    parser.add_argument("--camera", default="SAMPLE-WALK")
    parser.add_argument("--seconds", type=int, default=45, help="how long to let the worker process video")
    args = parser.parse_args()
    password = os.environ.get("RTVIS_ADMIN_PASSWORD")
    if not password:
        print("Set RTVIS_ADMIN_PASSWORD.", file=sys.stderr)
        return 2

    client = httpx.Client(base_url=args.base, timeout=180)
    started_at = datetime.now(timezone.utc) - timedelta(seconds=5)

    health = client.get("/api/health")
    check(health.status_code == 200, f"GET /api/health -> {health.status_code} {health.text}")
    index = client.get("/")
    check(index.status_code == 200 and 'id="root"' in index.text, "SPA index.html served at /")
    deep = client.get("/people/some-id")
    check(deep.status_code == 200 and 'id="root"' in deep.text, "SPA fallback for deep link /people/:id")
    routes = client.get("/manus-routes.json")
    check(routes.status_code == 200 and len(routes.json().get("routes", [])) == 10, "manus-routes.json lists 10 pages")
    unauth = client.get("/api/people")
    check(unauth.status_code == 401, f"unauthenticated /api/people -> {unauth.status_code}")

    login = client.post("/api/auth/login", json={"username": args.username, "password": password})
    check(login.status_code == 200, f"login as {args.username} -> {login.status_code}")
    client.headers["Authorization"] = f"Bearer {login.json()['token']}"

    loaded = client.post("/api/system/models/load")
    check(loaded.status_code == 200, f"POST /api/system/models/load -> {loaded.status_code} {loaded.text[:240]}")
    status = client.get("/api/system/status").json()
    vision = status.get("vision") or {}
    print("      system status:", {k: status.get(k) for k in ("environment", "database", "demo_mode_available", "processing_enabled")})
    print("      detector:", (vision.get("detector") or {}).get("state"), "| face:", (vision.get("face") or {}).get("state"))

    people = client.get("/api/people", params={"q": "SYN-A001"}).json()["items"]
    person = next((p for p in people if p["roll_number"] == "SYN-A001"), None)
    check(person is not None and (person or {}).get("enrollment_count", 0) > 0, "SYN-A001 exists with an enrollment")

    cameras = {c["camera_code"]: c for c in client.get("/api/cameras").json()}
    camera = cameras.get(args.camera) or {}
    check(bool(camera.get("has_video")), f"camera {args.camera} exists with an uploaded video")
    camera_id = camera["id"]

    start = client.post(f"/api/cameras/{camera_id}/start")
    check(start.status_code == 200, f"start {args.camera} -> {start.status_code} {start.text[:160]}")
    deadline = time.time() + args.seconds
    runtime: dict = {}
    while time.time() < deadline:
        time.sleep(5)
        runtime = client.get(f"/api/cameras/{camera_id}/status").json().get("runtime", {})
        print("      runtime:", {k: runtime.get(k) for k in ("state", "fps", "latency_ms", "frames_processed", "active_tracks")})
    stop = client.post(f"/api/cameras/{camera_id}/stop")
    check(stop.status_code == 200, f"stop {args.camera} -> {stop.status_code}")

    events = client.get(
        "/api/events",
        params={"camera_id": camera_id, "start": started_at.isoformat(), "page_size": 500},
    ).json()
    items = events.get("items", [])
    by_type: dict[str, int] = {}
    for event in items:
        by_type[event["event_type"]] = by_type.get(event["event_type"], 0) + 1
    modes = {event.get("source_mode") for event in items}
    print("      events this run:", events.get("total"), by_type, "source_mode:", modes)
    check(len(items) > 0, "pipeline stored detection events")
    check(modes == {"live"}, "all stored events are labelled source_mode=live (real model output)")

    sightings = client.get(
        "/api/sightings",
        params={"roll_number": "SYN-A001", "camera_id": camera_id, "start": started_at.isoformat()},
    ).json()
    scores = [s.get("face_match_confidence") for s in sightings.get("items", [])]
    print("      SYN-A001 sightings this run:", sightings.get("total"),
          "cosine similarity:", [round(v, 3) for v in scores if v is not None])
    check(sightings.get("total", 0) > 0, "a sighting of the enrolled person SYN-A001 was recorded")

    report = client.post(
        "/api/reports",
        json={
            "title": "Container smoke test",
            "start": started_at.isoformat(),
            "end": datetime.now(timezone.utc).isoformat(),
            "camera_ids": [camera_id],
            "source_mode": "live",
        },
    )
    check(report.status_code in (200, 201), f"create report -> {report.status_code} {report.text[:160]}")
    report_id = report.json()["id"]
    pdf = client.get(f"/api/reports/{report_id}/download", params={"format": "pdf"})
    check(pdf.status_code == 200 and pdf.content[:4] == b"%PDF", f"PDF download ({len(pdf.content)} bytes)")
    csv = client.get(f"/api/reports/{report_id}/download", params={"format": "csv"})
    check(csv.status_code == 200 and b"," in csv.content, f"CSV download ({len(csv.content)} bytes)")

    logout = client.post("/api/auth/logout")
    check(logout.status_code in (200, 204), f"logout -> {logout.status_code}")
    after = client.get("/api/auth/me")
    check(after.status_code == 401, f"token rejected after logout -> {after.status_code}")
    print("CONTAINER SMOKE: ALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
