#!/usr/bin/env python3
"""End-to-end check of the "register a face, then be recognised by a camera" path and of the
chunked video upload, through the real UI in Chromium.

There is no physical webcam in CI, so Chromium is started with its fake media-capture device,
playing a still picture of the fictional sample "person C" (who is not registered by default).

1. Sign in through the login form. "Start here" shows the "Recognise people with your camera"
   card and the sidebar shows "Use my camera"; the card opens /camera.
2. Register a face with the webcam: People › Register a face (guided), fill the details and
   consent, press "Take a photo with my camera", take two photos and register them.
3. Use my camera: press "Start my camera". The new person must get an AI-match name tag in
   "In view now", and a recognition must be listed under "Recognised on this camera".
   "Stop my camera" stops the camera worker; leaving the page while it runs also stops it.
4. Chunked upload: on Analyse video / photo, upload a ~20 MB video (several 8 MB chunks). The
   progress bar must appear, the upload must finish and the analysis must start.
5. No console errors, page errors or HTTP 5xx responses.

Everything the test creates (person, templates, events, uploaded video) is deleted at the end;
the user's personal browser camera is kept (stopped), as in normal use.

Usage:
    python3 scripts/e2e_register_and_recognise.py [--base http://127.0.0.1:3000]
The admin password is read from RTVIS_E2E_ADMIN_PASSWORD or .secrets/dev-credentials.txt.
Requires: ffmpeg, pip install playwright, Chromium (system /usr/bin/chromium is used when present).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
FACE = ROOT / "data" / "samples" / "synthetic" / "synthetic_person_c.jpg"
VIDEO = ROOT / "data" / "samples" / "video" / "synthetic_walkthrough.mp4"
SHOTS = ROOT / "docs" / "screenshots"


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

    def call(self, method: str, path: str, body: dict | None = None, params: dict | None = None) -> tuple[int, dict | list]:
        url = f"{self.base}{path}" + ("?" + urllib.parse.urlencode(params, doseq=True) if params else "")
        req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None, method=method)
        req.add_header("Content-Type", "application/json")
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                raw = resp.read()
                return resp.status, (json.loads(raw) if raw else {})
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            try:
                return exc.code, json.loads(raw)
            except ValueError:
                return exc.code, {"detail": raw.decode(errors="replace")}


def admin_password() -> str:
    value = os.environ.get("RTVIS_E2E_ADMIN_PASSWORD", "")
    creds = ROOT / ".secrets" / "dev-credentials.txt"
    if not value and creds.exists():
        for line in creds.read_text().splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0] == "admin":
                value = parts[1]
    return value


def still_capture(image: Path, workdir: Path) -> Path:
    """A 1280x720, 30 fps MJPEG of one still picture for Chromium's fake camera (it loops the file)."""
    target = workdir / "face.mjpeg"
    subprocess.run(
        [
            "ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-loop", "1", "-i", str(image), "-t", "6",
            "-vf", "scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,fps=30",
            "-q:v", "4", "-f", "mjpeg", str(target),
        ],
        check=True,
        stdin=subprocess.DEVNULL,
    )
    return target


def big_video(source: Path, workdir: Path) -> Path:
    """A ~24 MB MP4 (constant high bitrate) so the browser has to send several 8 MB chunks."""
    target = workdir / "e2e-chunked-upload.mp4"
    subprocess.run(
        # Loop the short sample and force constant bitrate (filler data), so the file is ~24 MB
        # whatever the content: 3 chunks of 8 MB.
        ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-stream_loop", "3", "-i", str(source), "-t", "24",
         "-c:v", "libx264", "-preset", "ultrafast", "-b:v", "8M", "-minrate", "8M", "-maxrate", "8M", "-bufsize", "16M",
         "-x264-params", "nal-hrd=cbr:force-cfr=1", "-an", str(target)],
        check=True,
        stdin=subprocess.DEVNULL,
    )
    return target


def runtime_running(api: Api, camera_id: str) -> bool:
    status, info = api.call("GET", f"/api/cameras/{camera_id}/status")
    return status == 200 and bool(info.get("runtime", {}).get("running"))  # type: ignore[union-attr]


def wait_until(predicate, timeout: float, interval: float = 1.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return predicate()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default=os.environ.get("RTVIS_BASE_URL", "http://127.0.0.1:3000"))
    parser.add_argument("--username", default="admin")
    parser.add_argument("--chromium", default="/usr/bin/chromium" if Path("/usr/bin/chromium").exists() else None)
    parser.add_argument("--skip-upload", action="store_true", help="skip the chunked-upload part")
    args = parser.parse_args()
    password = admin_password()
    if not password:
        print("Set RTVIS_E2E_ADMIN_PASSWORD or create .secrets/dev-credentials.txt", file=sys.stderr)
        return 2

    api = Api(args.base)
    status, body = api.call("POST", "/api/auth/login", {"username": args.username, "password": password})
    check(status == 200, f"API login as {args.username} -> {status}")
    api.token = body["token"]  # type: ignore[index]
    status, system = api.call("GET", "/api/system/status")
    vision = system.get("vision", {}) if status == 200 else {}  # type: ignore[union-attr]
    if not all(vision.get(part, {}).get("state") == "ready" for part in ("detector", "face")):
        api.call("POST", "/api/system/models/load")
        status, system = api.call("GET", "/api/system/status")
        vision = system.get("vision", {})  # type: ignore[union-attr]
    check(all(vision.get(part, {}).get("state") == "ready" for part in ("detector", "face")), "detector and face models loaded")

    stamp = datetime.now(timezone.utc).strftime("%H%M%S")
    roll = f"E2E-{stamp}"
    full_name = f"E2E Webcam Person {stamp}"
    video_name = f"E2E chunked upload {stamp}"
    person_id: str | None = None
    personal_id: str | None = None
    upload_camera_id: str | None = None
    problems: list[str] = []
    SHOTS.mkdir(parents=True, exist_ok=True)

    try:
        with tempfile.TemporaryDirectory() as tmp:
            capture = still_capture(FACE, Path(tmp))
            check(capture.stat().st_size > 0, f"fake camera prepared from {FACE.name}")
            flags = ["--no-sandbox", "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", f"--use-file-for-fake-video-capture={capture}"]
            with sync_playwright() as p:
                browser = p.chromium.launch(executable_path=args.chromium, args=flags) if args.chromium else p.chromium.launch(args=flags)
                context = browser.new_context(viewport={"width": 1440, "height": 900})
                context.add_init_script(f"localStorage.setItem('rtvis.welcome-tour.v2:' + {json.dumps(args.username)} + ':admin', 'seen')")
                page: Page = context.new_page()
                page.on("console", lambda m: m.type == "error" and problems.append(f"console: {m.text}"))
                page.on("pageerror", lambda e: problems.append(f"pageerror: {e}"))
                page.on("response", lambda r: r.status >= 500 and problems.append(f"HTTP {r.status} {r.url}"))

                # 1. sign in, find the feature
                page.goto(f"{args.base}/login")
                page.fill("#username", args.username)
                page.fill("#password", password)
                page.click("button[type=submit]")
                page.wait_for_url(lambda url: not url.endswith("/login"), timeout=20000)
                check(True, "signed in through the login form")
                card = page.get_by_test_id("task-camera")
                card.wait_for(timeout=15000)
                check("Recognise people with your camera" in card.inner_text(), "Start here shows the 'Recognise people with your camera' card")
                check(page.get_by_role("navigation", name="Main").get_by_role("link", name="Use my camera").count() == 1, "sidebar has a 'Use my camera' link")
                card.get_by_role("link", name="Use my camera").click()
                page.wait_for_url("**/camera", timeout=10000)
                check(True, "the card opens /camera")

                # 2. register a face with the webcam
                page.goto(f"{args.base}/people?register=1")
                wizard = page.get_by_test_id("register-face-wizard")
                wizard.wait_for(timeout=15000)
                page.fill("#rw-name", full_name)
                page.fill("#rw-roll", roll)
                page.fill("#rw-consent", "E2E-TEST-CONSENT")
                wizard.get_by_text("This person was told how face recognition works").click()
                wizard.get_by_role("button", name="Save and continue").click()
                take_photo_with_camera = wizard.get_by_role("button", name="Take a photo with my camera")
                take_photo_with_camera.wait_for(timeout=15000)
                check(True, f"person {roll} saved; step 2 offers 'Take a photo with my camera'")
                take_photo_with_camera.click()
                shutter = wizard.get_by_test_id("webcam-capture").get_by_role("button", name="Take photo")
                page.wait_for_function("() => { const v = document.querySelector('[data-testid=webcam-capture] video'); return v && v.readyState >= 2 && v.videoWidth > 0; }", timeout=20000)
                shutter.click()
                page.wait_for_timeout(600)
                shutter.click()
                photos = wizard.get_by_role("list", name="Selected photos").get_by_role("listitem")
                page.wait_for_function("() => document.querySelectorAll('[aria-label=\"Selected photos\"] li').length === 2", timeout=5000)
                check(photos.count() == 2, "two webcam photos are listed for registration")
                page.screenshot(path=str(SHOTS / "17-register-face-webcam.png"))
                wizard.get_by_role("button", name="Register 2 photos").click()
                page.wait_for_function("() => !document.querySelector('[data-testid=webcam-capture]')", timeout=5000)
                status, found = api.call("GET", "/api/people", params={"q": roll})
                items = found.get("items", []) if status == 200 else []  # type: ignore[union-attr]
                person = next((x for x in items if x["roll_number"] == roll), None)
                person_id = person["id"] if person else None
                ok = wait_until(lambda: (api.call("GET", f"/api/people/{person_id}")[1] or {}).get("enrollment_count", 0) >= 1, 30) if person_id else False  # type: ignore[union-attr]
                check(ok, "webcam photos were accepted as face templates (camera closed after registering)")
                page.keyboard.press("Escape")

                # 3. use my camera
                page.goto(f"{args.base}/camera")
                start = page.get_by_role("button", name="Start my camera")
                start.wait_for(timeout=20000)
                status, personal = api.call("POST", "/api/cameras/personal")
                check(status == 200 and personal.get("source_type") == "browser", f"personal browser camera {personal.get('camera_code')}")  # type: ignore[union-attr]
                personal_id = personal["id"]  # type: ignore[index]
                cam: str = str(personal_id)
                count = page.get_by_test_id("registered-count")
                count.wait_for(timeout=10000)
                check("registered" in count.inner_text(), f"page shows {count.inner_text()!r}")
                start.click()
                matched = page.get_by_test_id("in-view-matched").filter(has_text=full_name)
                matched.wait_for(timeout=120000)
                check(True, f"'In view now' shows the AI match: {matched.inner_text().splitlines()[0]!r}")
                recent = page.get_by_test_id("recent-recognitions").get_by_text(full_name)
                recent.first.wait_for(timeout=60000)
                check(True, "'Recognised on this camera' lists the recognition")
                page.wait_for_timeout(1500)
                page.screenshot(path=str(SHOTS / "16-use-my-camera.png"))
                check(runtime_running(api, cam), "camera worker is running while the camera is on")
                page.get_by_role("button", name="Stop my camera").click()
                check(wait_until(lambda: not runtime_running(api, cam), 15), "'Stop my camera' stops the camera worker")
                start = page.get_by_role("button", name="Start my camera")
                start.click()
                page.get_by_role("button", name="Stop my camera").wait_for(timeout=20000)
                check(wait_until(lambda: runtime_running(api, cam), 15), "camera restarted")
                page.get_by_role("navigation", name="Main").get_by_role("link", name="Dashboard").click()
                page.wait_for_url("**/dashboard", timeout=10000)
                check(wait_until(lambda: not runtime_running(api, cam), 15), "leaving the page stops the camera worker")

                # 4. chunked upload
                if not args.skip_upload:
                    big = big_video(VIDEO, Path(tmp))
                    size = big.stat().st_size
                    check(size > 16 * 1024 * 1024, f"test video is {size / 1048576:.1f} MB (needs {-(-size // (8 * 1048576))} chunks of 8 MB)")
                    page.goto(f"{args.base}/analyze")
                    page.fill("#video-name", video_name)
                    page.locator("input[type=file][aria-label='Drop a video here']").set_input_files(str(big))
                    page.get_by_test_id("video-upload-progress").wait_for(timeout=15000)
                    check(True, "upload progress bar is shown")
                    page.get_by_text("uploaded. Analysis started.").first.wait_for(timeout=180000)
                    check(True, "upload finished and the analysis started")
                    status, videos = api.call("GET", "/api/analyze/videos")
                    entry = next((v for v in videos if v.get("name") == video_name), None) if status == 200 else None  # type: ignore[union-attr]
                    upload_camera_id = entry["id"] if entry else None
                    check(bool(entry and entry.get("has_video")), "uploaded video is stored and attached to its entry")
                    page.wait_for_timeout(3000)
                    page.screenshot(path=str(SHOTS / "18-chunked-upload-results.png"))

                browser.close()
        check(not problems, "no console errors, page errors or HTTP 5xx" + ("" if not problems else f": {problems[:5]}"))
        print("ALL PASSED")
        return 0
    except Failed:
        if problems:
            print("      browser problems:", *problems[:10], sep="\n        ")
        return 1
    finally:
        if upload_camera_id:
            api.call("POST", f"/api/cameras/{upload_camera_id}/stop")
            status, _ = api.call("DELETE", f"/api/cameras/{upload_camera_id}")
            print(f"      cleanup: deleted uploaded video entry -> {status}")
        if personal_id:
            api.call("POST", f"/api/cameras/{personal_id}/stop")
        if person_id:
            status, _ = api.call("DELETE", f"/api/people/{person_id}", params={"delete_history": "true"})
            print(f"      cleanup: deleted test person {roll} and their history -> {status}")
        api.call("POST", "/api/auth/logout")


if __name__ == "__main__":
    raise SystemExit(main())
