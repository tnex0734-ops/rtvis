#!/usr/bin/env python3
"""End-to-end check of the browser-camera path (getUserMedia -> WebSocket relay -> pipeline).

There is no physical webcam in CI, so Chromium is started with its fake media-capture device,
which plays a video file as if it were a camera. The full user path is then exercised through
the real UI, exactly as an operator would use it:

1. Create a temporary browser-type camera through the API.
2. Sign in through the login form, open Live monitoring for that camera and press
   "Share this device's camera" (components/BrowserRelay.tsx). The page calls getUserMedia,
   starts the camera and streams JPEG frames over WS /ws/cameras/{id}/ingest.
3. While relaying, the server-side runtime must report frames processed and the page badge
   "Relaying · N sent · R received · A analysed" must increase. "received" counts frames the
   server accepted; "analysed" counts frames the pipeline actually ran on (it keeps only the
   latest frame, so it can be lower under CPU load). A screenshot of the live view is saved.
4. Press "Stop relaying"; the camera must stop. Share again, then press the camera's own
   "Stop" button: the page must end the relay too (it reacts to the server's "stopped" status).
5. Live events and sightings must be stored for the camera, and the enrolled sample person
   SYN-A001 must be recognized from the relayed frames.

The temporary camera (and its events) is deleted at the end.

Usage:
    RTVIS_ADMIN_PASSWORD=... python3 scripts/browser_camera_smoke.py [--base http://127.0.0.1:3000]
Requires: ffmpeg, pip install playwright, a Chromium build (system /usr/bin/chromium is used when present),
the sample environment (scripts/setup_sample_env.py: models loaded and SYN-A001 enrolled).
"""
from __future__ import annotations
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT = Path(__file__).resolve().parents[1]
VIDEO = ROOT / "data" / "samples" / "video" / "synthetic_walkthrough.mp4"
SCREENSHOT = ROOT / "docs" / "screenshots" / "15-live-browser-camera.png"
class Failed(Exception):
    pass
def check(ok: bool, message: str) -> None:
    print(("PASS  " if ok else "FAIL  ") + message, flush=True)
    if not ok:
        raise Failed(message)
class Api:
    def __init__(self, base: str) -> None:
        self.base = base
        self.token: str | None = None
    def call(self, method: str, path: str, body: dict | None = None, params: dict | None = None) -> tuple[int, dict]:
        url = f"{self.base}{path}" + ("?" + urllib.parse.urlencode(params) if params else "")
        req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None, method=method)
        req.add_header("Content-Type", "application/json")
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                raw = resp.read()
                return resp.status, (json.loads(raw) if raw else {})
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            try:
                return exc.code, json.loads(raw)
            except ValueError:
                return exc.code, {"detail": raw.decode(errors="replace")}
def make_fake_capture(source: Path, workdir: Path) -> Path:
    """Convert the sample video into an MJPEG file for Chromium's fake capture device.
    Chromium plays .mjpeg files at 30 fps, so the clip is resampled to 30 fps to keep real-time speed."""
    target = workdir / "walkthrough.mjpeg"
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-y", "-i", str(source), "-vf", "fps=30", "-q:v", "5", "-f", "mjpeg", str(target)],
        check=True,
    )
    return target
def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default=os.environ.get("RTVIS_BASE_URL", "http://127.0.0.1:3000"))
    parser.add_argument("--username", default="admin")
    parser.add_argument("--seconds", type=int, default=50, help="how long to relay (the sample clip is 48 s)")
    parser.add_argument("--video", default=str(VIDEO))
    parser.add_argument("--chromium", default="/usr/bin/chromium" if Path("/usr/bin/chromium").exists() else None)
    args = parser.parse_args()
    password = os.environ.get("RTVIS_ADMIN_PASSWORD", "")
    if not password:
        print("Set RTVIS_ADMIN_PASSWORD", file=sys.stderr)
        return 2
    api = Api(args.base)
    status, body = api.call("POST", "/api/auth/login", {"username": args.username, "password": password})
    check(status == 200, f"login as {args.username} -> {status}")
    api.token = body["token"]
    status, system = api.call("GET", "/api/system/status")
    vision = system.get("vision", {}) if status == 200 else {}
    if not all(vision.get(part, {}).get("state") == "ready" for part in ("detector", "face")):
        api.call("POST", "/api/system/models/load")
        status, system = api.call("GET", "/api/system/status")
        vision = system.get("vision", {})
    check(all(vision.get(part, {}).get("state") == "ready" for part in ("detector", "face")), "detector and face models loaded")
    status, people = api.call("GET", "/api/people", params={"q": "SYN-A001"})
    check(status == 200 and any(p["roll_number"] == "SYN-A001" for p in people.get("items", [])), "sample person SYN-A001 is enrolled")
    code = "BRWS-" + datetime.now(timezone.utc).strftime("%H%M%S")
    status, camera = api.call(
        "POST",
        "/api/cameras",
        {"camera_code": code, "name": "Browser camera test", "location_label": "Chromium fake capture device", "source_type": "browser"},
    )
    check(status == 201, f"create browser camera {code} -> {status}")
    camera_id = camera["id"]
    started_at = datetime.now(timezone.utc) - timedelta(seconds=5)
    problems: list[str] = []
    try:
        with tempfile.TemporaryDirectory() as tmp:
            capture = make_fake_capture(Path(args.video), Path(tmp))
            check(capture.stat().st_size > 0, f"fake capture file prepared ({capture.stat().st_size / 1e6:.1f} MB MJPEG, 30 fps)")
            flags = [
                "--no-sandbox",
                "--use-fake-ui-for-media-stream",  # auto-accept the camera permission prompt
                "--use-fake-device-for-media-stream",
                f"--use-file-for-fake-video-capture={capture}",
            ]
            with sync_playwright() as p:
                browser = p.chromium.launch(executable_path=args.chromium, args=flags) if args.chromium else p.chromium.launch(args=flags)
                context = browser.new_context(viewport={"width": 1440, "height": 900})
                context.add_init_script(f"localStorage.setItem('rtvis.welcome-tour.v1:' + {json.dumps(args.username)} + ':admin', 'seen')")
                page = context.new_page()
                page.on("console", lambda m: m.type == "error" and problems.append(f"console: {m.text}"))
                page.on("pageerror", lambda e: problems.append(f"pageerror: {e}"))
                page.on("response", lambda r: r.status >= 500 and problems.append(f"HTTP {r.status} {r.url}"))
                page.goto(f"{args.base}/login")
                page.fill("#username", args.username)
                page.fill("#password", password)
                page.click("button[type=submit]")
                page.wait_for_url(lambda url: not url.endswith("/login"), timeout=15000)
                check(True, "signed in through the login form")
                page.goto(f"{args.base}/live?camera={camera_id}")
                share = page.get_by_role("button", name="Share this device's camera")
                share.wait_for(timeout=15000)
                check(True, "Live monitoring shows 'Share this device's camera' for the browser camera")
                share.click()
                badge = page.locator("text=/Relaying · \\d+ sent · \\d+ received · \\d+ analysed/")
                badge.wait_for(timeout=20000)
                check(True, f"relay started: badge {badge.inner_text()!r}")
                deadline = time.time() + args.seconds
                runtime: dict = {}
                shot_taken = False
                text = ""
                while time.time() < deadline:
                    page.wait_for_timeout(5000)
                    text = badge.inner_text()  # read before the status call so the badge cannot be ahead of it
                    status, info = api.call("GET", f"/api/cameras/{camera_id}/status")
                    runtime = info.get("runtime", {}) if status == 200 else {}
                    print(
                        "      relaying:",
                        repr(text),
                        {k: runtime.get(k) for k in ("state", "fps", "latency_ms", "frames_processed", "active_tracks")},
                        flush=True,
                    )
                    if not shot_taken and (runtime.get("active_tracks") or 0) > 0 and time.time() > deadline - args.seconds + 15:
                        page.wait_for_timeout(800)
                        SCREENSHOT.parent.mkdir(parents=True, exist_ok=True)
                        page.screenshot(path=str(SCREENSHOT))
                        shot_taken = True
                match = re.search(r"Relaying · (\d+) sent · (\d+) received · (\d+) analysed", text)
                sent, received, analysed = (int(match.group(1)), int(match.group(2)), int(match.group(3))) if match else (0, 0, 0)
                processed = runtime.get("frames_processed") or 0
                check(runtime.get("state") == "running", f"camera runtime state is running while relaying ({runtime.get('state')})")
                check(sent > 0 and received > 0, f"frames relayed from the page: {sent} sent, {received} received by the server")
                check(received >= 0.9 * sent - 10, "server accepted the relayed frames (received >= 90% of sent; acks every 10 frames)")
                check(0 < analysed <= processed, f"badge 'analysed' ({analysed}) is real pipeline output, not ahead of the server runtime count ({processed})")
                print(f"      pipeline analysed {processed} of {received} received frames ({processed / max(received, 1):.0%}); the rest were superseded by newer frames while the CPU was busy")
                if not shot_taken:
                    page.screenshot(path=str(SCREENSHOT))
                print(f"      screenshot: {SCREENSHOT.relative_to(ROOT)}")
                page.get_by_role("button", name="Stop relaying").click()
                page.get_by_role("button", name="Share this device's camera").wait_for(timeout=15000)
                time.sleep(2)
                status, info = api.call("GET", f"/api/cameras/{camera_id}/status")
                check(status == 200 and not info.get("runtime", {}).get("running"), f"'Stop relaying' stopped the camera (state {info.get('runtime', {}).get('state')})")
                # Stopping the camera from its own Stop button (as another operator or the kill switch would)
                # must also end the relay in the page instead of streaming into a stopped camera.
                page.get_by_role("button", name="Share this device's camera").click()
                badge.wait_for(timeout=20000)
                page.wait_for_timeout(3000)
                page.get_by_role("button", name="Stop", exact=True).click()
                page.get_by_role("button", name="Share this device's camera").wait_for(timeout=15000)
                relaying_after = page.locator("text=/Relaying · /").count()
                status, info = api.call("GET", f"/api/cameras/{camera_id}/status")
                check(
                    relaying_after == 0 and not info.get("runtime", {}).get("running"),
                    "camera 'Stop' button also ended the page's relay (no 'Relaying' badge, camera stopped)",
                )
                browser.close()
        check(not problems, "no console errors, page errors or server errors" + ("" if not problems else f": {problems}"))
        status, events = api.call("GET", "/api/events", params={"camera_id": camera_id, "start": started_at.isoformat(), "page_size": 500})
        kinds: dict[str, int] = {}
        for event in events.get("items", []):
            kinds[event["event_type"]] = kinds.get(event["event_type"], 0) + 1
        modes = {e["source_mode"] for e in events.get("items", [])}
        print("      events:", events.get("total"), kinds, "source_mode:", modes)
        check(status == 200 and events.get("total", 0) > 0 and modes == {"live"}, "live events stored for the browser camera")
        status, sightings = api.call("GET", "/api/sightings", params={"camera_id": camera_id, "start": started_at.isoformat(), "page_size": 200})
        recognized = [(s["person"]["roll_number"], round(s["face_match_confidence"], 3)) for s in sightings.get("items", []) if s.get("person")]
        print("      sightings:", sightings.get("total"), "recognized:", recognized)
        check(any(r == "SYN-A001" for r, _ in recognized), "enrolled person SYN-A001 recognized from browser-relayed frames")
        print("BROWSER CAMERA SMOKE: ALL CHECKS PASSED")
        return 0
    except Failed:
        if problems:
            print("Browser problems:", *problems, sep="\n - ")
        return 1
    finally:
        api.call("POST", f"/api/cameras/{camera_id}/stop")
        status, deleted = api.call("DELETE", f"/api/cameras/{camera_id}")
        print(f"      cleanup: deleted temporary camera {code} -> {status} {deleted}")
        api.call("POST", "/api/auth/logout")
if __name__ == "__main__":
    raise SystemExit(main())
