#!/usr/bin/env python3
"""End-to-end test of the RTSP/CCTV camera path against a real RTSP server.

Publishes a sample video to an RTSP server (for example MediaMTX) with ffmpeg, registers it as an
``rtsp`` camera with credentials, and exercises the full path through the public HTTP API:

* credentials are masked in API responses and in error messages;
* "Test connection" succeeds with the right credentials and fails cleanly with wrong ones;
* the worker processes the stream with the real models and stores live events and sightings;
* when the stream drops, the worker reports ``reconnecting`` while the API stays responsive;
* when the stream returns, the worker recovers on its own with a new track namespace.

Usage (MediaMTX with user rtvis / streampw on 127.0.0.1:8554):
    RTVIS_ADMIN_PASSWORD=... python scripts/rtsp_smoke.py --base http://127.0.0.1:3000 \
        --rtsp rtsp://rtvis:streampw@127.0.0.1:8554/walk --video data/samples/video/synthetic_walkthrough.mp4

The script prints measured values and exits non-zero on the first failed check. The test cameras
it creates are deleted at the end.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit, urlunsplit

import httpx


def check(ok: bool, message: str) -> None:
    print(("PASS  " if ok else "FAIL  ") + message, flush=True)
    if not ok:
        sys.exit(1)


def with_password(url: str, password: str) -> str:
    parts = urlsplit(url)
    netloc = f"{parts.username}:{password}@{parts.hostname}" + (f":{parts.port}" if parts.port else "")
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


class Publisher:
    """ffmpeg pushing a looped sample video to the RTSP server in real time."""

    def __init__(self, video: str, url: str) -> None:
        self.cmd = [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-re", "-stream_loop", "-1", "-i", video,
            "-an", "-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency", "-g", "20",
            "-pix_fmt", "yuv420p", "-f", "rtsp", "-rtsp_transport", "tcp", url,
        ]
        self.proc: subprocess.Popen | None = None

    def start(self) -> None:
        self.proc = subprocess.Popen(self.cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        time.sleep(3)
        if self.proc.poll() is not None:
            err = (self.proc.stderr.read() if self.proc.stderr else b"").decode(errors="replace")
            check(False, f"ffmpeg publisher exited: {err.strip()[:300]}")

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", default=os.environ.get("RTVIS_BASE_URL", "http://127.0.0.1:3000"))
    parser.add_argument("--username", default=os.environ.get("RTVIS_ADMIN_USERNAME", "admin"))
    parser.add_argument("--rtsp", default="rtsp://rtvis:streampw@127.0.0.1:8554/walk")
    parser.add_argument("--video", default="data/samples/video/synthetic_walkthrough.mp4")
    parser.add_argument("--seconds", type=int, default=30, help="processing time before and after the outage")
    args = parser.parse_args()
    password = os.environ.get("RTVIS_ADMIN_PASSWORD")
    if not password:
        print("Set RTVIS_ADMIN_PASSWORD.", file=sys.stderr)
        return 2
    stream_password = urlsplit(args.rtsp).password or ""
    check(bool(stream_password), "RTSP URL carries credentials")
    wrong_url = with_password(args.rtsp, "WrongPass-123")

    api = httpx.Client(base_url=args.base, timeout=120)
    token = api.post("/api/auth/login", json={"username": args.username, "password": password})
    check(token.status_code == 200, f"login as {args.username} -> {token.status_code}")
    api.headers["Authorization"] = f"Bearer {token.json()['token']}"
    check(api.post("/api/system/models/load").status_code == 200, "models loaded")

    publisher = Publisher(args.video, args.rtsp)
    created: list[str] = []
    started_at = datetime.now(timezone.utc) - timedelta(seconds=5)
    try:
        publisher.start()
        print(f"      publishing {args.video} to {urlsplit(args.rtsp).hostname}:{urlsplit(args.rtsp).port}{urlsplit(args.rtsp).path}")
        stamp = datetime.now(timezone.utc).strftime("%H%M%S")

        good = api.post("/api/cameras", json={
            "camera_code": f"RTSP-{stamp}", "name": "RTSP test stream", "location_label": "MediaMTX on localhost",
            "source_type": "rtsp", "source_uri": args.rtsp,
        })
        check(good.status_code == 201, f"create rtsp camera -> {good.status_code} {good.text[:160]}")
        camera = good.json()
        created.append(camera["id"])
        check(stream_password not in good.text, f"stream password masked in API response: {camera['source_display']}")
        check(stream_password not in api.get("/api/cameras").text, "stream password absent from camera list")

        bad = api.post("/api/cameras", json={
            "camera_code": f"RTSPBAD-{stamp}", "name": "RTSP wrong credentials", "source_type": "rtsp", "source_uri": wrong_url,
        })
        check(bad.status_code == 201, f"create camera with wrong credentials -> {bad.status_code}")
        created.append(bad.json()["id"])

        tested = api.post(f"/api/cameras/{camera['id']}/test").json()
        check(tested.get("ok") is True, f"test connection (valid credentials): {tested.get('message')} "
              f"{tested.get('width')}x{tested.get('height')} in {tested.get('elapsed_ms')} ms")
        refused = api.post(f"/api/cameras/{bad.json()['id']}/test").json()
        check(refused.get("ok") is False, f"test connection (wrong credentials) fails: {refused.get('message')!r} in {refused.get('elapsed_ms')} ms")
        check("WrongPass-123" not in str(refused), "wrong password not echoed in the error")

        check(api.post(f"/api/cameras/{camera['id']}/start").status_code == 200, "start rtsp camera")

        def runtime() -> dict:
            return api.get(f"/api/cameras/{camera['id']}/status").json()

        def poll(seconds: int, label: str) -> dict:
            deadline, last = time.time() + seconds, {}
            while time.time() < deadline:
                time.sleep(5)
                last = runtime()
                rt = last["runtime"]
                print(f"      {label}:", {k: rt.get(k) for k in ("state", "fps", "latency_ms", "frames_processed", "active_tracks")})
            return last

        phase1 = poll(args.seconds, "streaming")
        check(phase1["runtime"].get("state") == "running" and phase1["runtime"].get("frames_processed", 0) > 0,
              "worker is processing the RTSP stream")
        frames_before = phase1["runtime"]["frames_processed"]

        # Outage: the publisher disappears (camera unplugged / network loss).
        publisher.stop()
        outage_started = time.time()
        state = {}
        while time.time() - outage_started < 40:
            time.sleep(2)
            state = runtime()
            if state["runtime"].get("state") in {"reconnecting", "error"}:
                break
        message = (state["runtime"].get("message") or "") + (state.get("last_error") or "")
        check(state["runtime"].get("state") == "reconnecting",
              f"stream loss detected after {time.time() - outage_started:.0f}s: state=reconnecting, message={state['runtime'].get('message')!r}")
        check(stream_password not in message, "stream password masked in the reconnect message")
        health = api.get("/api/health")
        check(health.status_code == 200 and health.json().get("status") == "ok", "API healthy during the outage")
        check(api.get("/api/cameras").status_code == 200 and api.get("/api/dashboard").status_code == 200,
              "camera list and dashboard still served during the outage")

        # Recovery: the stream comes back and the worker reconnects by itself.
        publisher.start()
        recovered_after = None
        recovery_started = time.time()
        while time.time() - recovery_started < 60:
            time.sleep(2)
            rt = runtime()["runtime"]
            if rt.get("state") == "running":
                recovered_after = time.time() - recovery_started
                break
        check(recovered_after is not None, f"worker reconnected automatically {recovered_after or 0:.0f}s after the stream returned")
        phase2 = poll(args.seconds, "after reconnect")
        check(phase2["runtime"].get("state") == "running", "worker still running after reconnect")
        check(phase2["runtime"].get("frames_processed", 0) > 0, f"frames processed after reconnect (before outage: {frames_before})")

        check(api.post(f"/api/cameras/{camera['id']}/stop").status_code == 200, "stop rtsp camera")
        events = api.get("/api/events", params={"camera_id": camera["id"], "start": started_at.isoformat(), "page_size": 500}).json()
        kinds: dict[str, int] = {}
        for event in events["items"]:
            kinds[event["event_type"]] = kinds.get(event["event_type"], 0) + 1
        modes = {e["source_mode"] for e in events["items"]}
        print("      events:", events["total"], kinds, "source_mode:", modes)
        check(events["total"] > 0 and modes == {"live"}, "live events stored for the RTSP camera")
        sightings = api.get("/api/sightings", params={"camera_id": camera["id"], "start": started_at.isoformat(), "page_size": 200}).json()
        namespaces = sorted({s["track_key"].rsplit(":", 1)[0] for s in sightings["items"]})
        recognized = [(s["person"]["roll_number"], round(s["face_match_confidence"], 3)) for s in sightings["items"] if s.get("person")]
        print("      sightings:", sightings["total"], "recognized:", recognized)
        print("      track namespaces:", namespaces)
        check(any(r == "SYN-A001" for r, _ in recognized), "enrolled person SYN-A001 recognized over RTSP")
        check(len(namespaces) >= 2, "tracks after the reconnect use a new camera/session namespace (no ID reuse)")
        print("RTSP SMOKE: ALL CHECKS PASSED")
        return 0
    finally:
        publisher.stop()
        for camera_id in created:
            api.post(f"/api/cameras/{camera_id}/stop")
            api.delete(f"/api/cameras/{camera_id}")
        api.post("/api/auth/logout")


if __name__ == "__main__":
    raise SystemExit(main())
