#!/usr/bin/env python3
"""End-to-end smoke test for live weapon advisories on the personal ``/camera`` page.

This is deliberately self-contained and local-only:

* starts a fresh RTVIS backend on an ephemeral ``127.0.0.1`` port;
* uses a temporary SQLite database and temporary runtime data directory;
* creates a random local admin password in memory (it never reads an exported secret);
* converts the bundled Open Images knife photograph into an MJPEG fake camera source;
* launches Chromium with fake media-capture flags, so no webcam hardware is opened;
* drives the real ``/camera`` UI, where ``getUserMedia`` pushes frames to the browser-camera
  WebSocket and the real detector/weapon model processes them;
* checks the named visible advisory, the reviewable live object-only alert and evidence, clean
  camera/media shutdown, and the absence of page/console/HTTP-5xx errors;
* stops the worker, deletes the temporary camera, terminates the local server, and removes all
  temporary files in a ``finally`` block.

The parent/client build must be complete before running this script because the backend serves the
existing ``client/dist`` tree; this script never builds or overwrites it.

Usage::

    python3 scripts/test_live_weapon_camera.py \
        --report docs/evidence/live_weapon_camera_2026-12-01.txt

Requirements: the repository backend virtualenv, ffmpeg, Playwright for the invoking Python,
Chromium (``/usr/bin/chromium`` by default), the bundled real model weights, and a built
``client/dist``. No network publishing or managed/dev/production database is used.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import select
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from playwright.sync_api import Page, TimeoutError as PlaywrightTimeoutError, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
KNIFE_PHOTO = ROOT / "data" / "samples" / "weapons" / "openimages_knife_4b00a3af.jpg"
DEFAULT_REPORT = ROOT / "docs" / "evidence" / "live_weapon_camera_2026-12-01.txt"


class Failed(RuntimeError):
    """A smoke assertion failed."""


REPORT_LINES: list[str] = []


def log(message: str) -> None:
    print(message, flush=True)
    REPORT_LINES.append(message)


def check(condition: bool, message: str) -> None:
    log(("PASS  " if condition else "FAIL  ") + message)
    if not condition:
        raise Failed(message)


def reserve_loopback_port() -> int:
    """Ask the OS for an ephemeral loopback port, then release it for uvicorn."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class Api:
    def __init__(self, base: str) -> None:
        self.base = base.rstrip("/")
        self.token: str | None = None

    def call(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        timeout: float = 60,
    ) -> tuple[int, Any]:
        query = urllib.parse.urlencode(params or {}, doseq=True)
        url = f"{self.base}{path}" + (f"?{query}" if query else "")
        request = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8") if body is not None else None,
            method=method,
        )
        if body is not None:
            request.add_header("Content-Type", "application/json")
        if self.token:
            request.add_header("Authorization", f"Bearer {self.token}")
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read()
                content_type = response.headers.get("Content-Type", "")
                if "json" in content_type:
                    return response.status, (json.loads(raw) if raw else {})
                return response.status, raw
        except urllib.error.HTTPError as error:
            raw = error.read()
            try:
                return error.code, json.loads(raw)
            except (ValueError, UnicodeDecodeError):
                return error.code, raw.decode("utf-8", errors="replace")
        except urllib.error.URLError as error:
            # Startup polling intentionally treats a not-yet-listening loopback socket as a
            # normal false result. Other calls still get a compact diagnostic instead of a
            # traceback that hides the isolated server's own startup log.
            return 0, {"detail": str(error)}


def wait_until(
    predicate: Callable[[], Any],
    timeout: float,
    interval: float = 0.5,
    description: str = "condition",
) -> Any:
    deadline = time.monotonic() + timeout
    last: Any = None
    while time.monotonic() < deadline:
        last = predicate()
        if last:
            return last
        time.sleep(interval)
    raise Failed(f"timed out waiting for {description}; last={last!r}")


def make_fake_capture(photo: Path, destination: Path) -> None:
    """Encode one bundled photograph as a one-second MJPEG that Chromium loops as fake camera input."""
    check(photo.is_file(), f"bundled knife photograph exists: {photo.relative_to(ROOT)}")
    check(shutil.which("ffmpeg") is not None, "ffmpeg is installed")
    subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-loop",
            "1",
            "-framerate",
            "8",
            "-i",
            str(photo),
            "-t",
            "1",
            "-vf",
            "scale=min(1280\\,iw):-2",
            "-q:v",
            "5",
            "-f",
            "mjpeg",
            str(destination),
        ],
        check=True,
    )
    check(destination.is_file() and destination.stat().st_size > 10_000, f"one-second looping fake camera MJPEG prepared ({destination.stat().st_size / 1_000_000:.1f} MB)")


class LocalServer:
    """Own an isolated uvicorn process and capture its short diagnostic log."""

    def __init__(self, temp_root: Path, admin_password: str) -> None:
        self.temp_root = temp_root
        self.port = reserve_loopback_port()
        self.base = f"http://127.0.0.1:{self.port}"
        self.admin_username = "smoke-admin"
        self.admin_password = admin_password
        self.process: subprocess.Popen[str] | None = None
        self.output: list[str] = []
        self._reader: threading.Thread | None = None

    def start(self) -> None:
        python = BACKEND / ".venv" / "bin" / "python"
        if not python.exists():
            python = Path(sys.executable)
        data_dir = self.temp_root / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        # Start from a scrubbed copy: no inherited DSN, deployment keys, admin password or
        # hosted-runtime setting can redirect this process away from the temp SQLite file.
        environment = {
            key: value
            for key, value in os.environ.items()
            if key not in {
                "DATABASE_URL",
                "RTVIS_MASTER_KEY",
                "MASTER_KEY",
                "SECRET_KEY",
                "DATA_ENCRYPTION_KEY",
                "RTVIS_ADMIN_PASSWORD",
                "RTVIS_ADMIN_USERNAME",
                "BOOTSTRAP_ADMIN_PASSWORD",
                "BOOTSTRAP_ADMIN_USERNAME",
                "DATA_DIR",
                "MODEL_DIR",
                "STATIC_DIR",
            }
        }
        environment.update(
            {
                "RTVIS_ENV": "testing",
                "DATABASE_URL": f"sqlite:///{self.temp_root / 'rtvis.db'}",
                "ALLOW_EXTERNAL_DATABASE": "false",
                "DATA_DIR": str(data_dir),
                "MODEL_DIR": str(BACKEND / "models"),
                "STATIC_DIR": str(ROOT / "client" / "dist"),
                "SERVE_FRONTEND": "true",
                "REQUIRE_AUTH": "true",
                "DEMO_ACCESS": "false",
                "DEMO_MODE": "false",
                "ENABLE_VISION": "true",
                "ENABLE_WEAPON_DETECTION": "true",
                "PRELOAD_MODELS": "false",
                "INFERENCE_DEVICE": "cpu",
                "WEAPON_MODEL_PATH": "models/yolov8s-oiv7.pt",
                "WEAPON_CONFIDENCE": "0.25",
                "WEAPON_IMGSZ": "640",
                "FRONTEND_ORIGIN": self.base,
                "RTVIS_ADMIN_USERNAME": self.admin_username,
                "RTVIS_ADMIN_PASSWORD": self.admin_password,
                "SECRET_KEY": "",
                "DATA_ENCRYPTION_KEY": "",
                "RTVIS_MASTER_KEY": "",
                "LOG_LEVEL": "WARNING",
                "PYTHONUNBUFFERED": "1",
            }
        )
        self.process = subprocess.Popen(
            [str(python), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(self.port), "--log-level", "warning"],
            cwd=BACKEND,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )

        def drain() -> None:
            assert self.process is not None and self.process.stdout is not None
            for line in self.process.stdout:
                self.output.append(line.rstrip())

        self._reader = threading.Thread(target=drain, name="rtvis-smoke-server-log", daemon=True)
        self._reader.start()

    def wait_ready(self, timeout: float) -> None:
        api = Api(self.base)

        def healthy() -> bool:
            if self.process is not None and self.process.poll() is not None:
                return False
            status, payload = api.call("GET", "/api/health", timeout=3)
            return status == 200 and isinstance(payload, dict) and payload.get("status") == "ok"

        try:
            wait_until(healthy, timeout, 0.5, "isolated backend health")
        except Failed as error:
            details = "\\n".join(self.output[-40:])
            raise Failed(f"{error}\nserver output:\n{details}") from error
        log(f"PASS  isolated backend ready at {self.base} (temporary SQLite, loopback only)")

    def stop(self) -> None:
        if self.process is None or self.process.poll() is not None:
            return
        self.process.terminate()
        try:
            self.process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=10)


def advisory_text(page: Page) -> str | None:
    """Return the visible panel/advisory text, supporting the new test id and semantic fallback."""
    panel = page.get_by_test_id("weapon-camera-panel")
    if panel.count() > 0 and panel.first.is_visible():
        text = panel.first.inner_text()
        if re.search(r"possible\s+(?:kitchen\s+)?knife", text, re.IGNORECASE):
            return text
    semantic = page.get_by_text(re.compile(r"possible\s+(?:kitchen\s+)?knife", re.IGNORECASE))
    for index in range(semantic.count()):
        item = semantic.nth(index)
        if item.is_visible():
            return item.inner_text()
    return None


def media_track_states(page: Page) -> list[str]:
    return page.evaluate(
        """() => {
          const video = document.querySelector('video[aria-label="Live camera preview"]');
          const stream = video && video.srcObject;
          return stream ? stream.getTracks().map((track) => track.readyState) : [];
        }"""
    )


def run(args: argparse.Namespace) -> int:
    if not KNIFE_PHOTO.is_file():
        raise Failed(f"missing bundled input: {KNIFE_PHOTO}")
    if not (ROOT / "client" / "dist" / "index.html").is_file():
        raise Failed("client/dist/index.html is missing; build the client before running this script (the script will not build it)")

    chromium = Path(args.chromium) if args.chromium else Path("/usr/bin/chromium")
    if not chromium.is_file():
        raise Failed(f"Chromium executable not found: {chromium}")
    generated_password = f"SmokeLocal{secrets.token_urlsafe(18)}9"
    REPORT_LINES.clear()
    log(f"RTVIS live weapon camera smoke at {datetime.now(timezone.utc).isoformat()}")
    log("Safety scope: bundled Open Images knife photograph only; no webcam hardware, no exported secret, no managed database")

    with tempfile.TemporaryDirectory(prefix="rtvis-live-weapon-camera-") as raw_temp:
        temp_root = Path(raw_temp)
        capture = temp_root / "openimages-knife.mjpeg"
        server = LocalServer(temp_root, generated_password)
        camera_id: str | None = None
        api = Api(server.base)
        problems: list[str] = []
        browser = None
        context = None
        page: Page | None = None
        try:
            make_fake_capture(KNIFE_PHOTO, capture)
            server.start()
            server.wait_ready(args.startup_timeout)

            status, login = api.call(
                "POST",
                "/api/auth/login",
                {"username": server.admin_username, "password": server.admin_password},
            )
            check(status == 200 and isinstance(login, dict) and "token" in login, f"local-only generated admin login -> HTTP {status}")
            api.token = login["token"]
            status, health = api.call("GET", "/api/health")
            check(status == 200 and health.get("database") == "ok", "isolated SQLite health is ok")
            status, system = api.call("GET", "/api/system/status")
            vision = system.get("vision", {}) if status == 200 else {}
            check(status == 200 and system.get("database") == "sqlite", "server reports SQLite, not a managed database")
            check(vision.get("weapon", {}).get("primary_weights_present") is True, "Open Images weapon weights are present")

            status, personal = api.call("POST", "/api/cameras/personal")
            check(status == 200 and personal.get("source_type") == "browser", "personal browser camera is created before UI navigation")
            camera_id = personal["id"]
            status, _ = api.call("POST", f"/api/cameras/{camera_id}/start")
            check(status == 200, f"personal camera worker start before /camera navigation -> HTTP {status}")

            def worker_waiting_for_browser() -> bool:
                code, payload = api.call("GET", f"/api/cameras/{camera_id}/status")
                runtime = payload.get("runtime", {}) if code == 200 and isinstance(payload, dict) else {}
                return runtime.get("state") in {"waiting_for_browser", "running"}

            wait_until(worker_waiting_for_browser, min(120, args.startup_timeout + 30), 0.5, "camera worker ready before UI navigation")
            check(True, "camera runtime is ready before /camera navigation")

            def on_console(message: Any) -> None:
                if message.type == "error":
                    problems.append(f"console error: {message.text}")

            def on_page_error(error: Exception) -> None:
                problems.append(f"pageerror: {error}")

            def on_response(response: Any) -> None:
                if response.status >= 400:
                    problems.append(f"HTTP {response.status}: {response.url}")

            flags = [
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--use-fake-ui-for-media-stream",
                "--use-fake-device-for-media-stream",
                f"--use-file-for-fake-video-capture={capture}",
                "--autoplay-policy=no-user-gesture-required",
            ]
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(executable_path=str(chromium), args=flags)
                context = browser.new_context(viewport={"width": 1440, "height": 1000})
                context.set_default_timeout(20_000)
                page = context.new_page()
                page.on("console", on_console)
                page.on("pageerror", on_page_error)
                page.on("response", on_response)
                context.add_init_script(
                    "sessionStorage.setItem('rtvis.token', "
                    + json.dumps(api.token)
                    + "); localStorage.setItem('rtvis.welcome-tour.v2:' + 'smoke-admin' + ':admin', 'seen')"
                )

                started_at = datetime.now(timezone.utc).isoformat()
                page.goto(f"{server.base}/camera", wait_until="domcontentloaded", timeout=30_000)
                panel = page.get_by_test_id("weapon-camera-panel")
                panel.wait_for(state="visible", timeout=30_000)
                check(True, "personal /camera page renders weapon-camera-panel")
                start_button = page.get_by_role("button", name="Start my camera", exact=True)
                start_button.wait_for(state="visible", timeout=20_000)
                start_button.click()
                relay = page.get_by_text(re.compile(r"Relaying\s+·\s+\d+\s+sent", re.IGNORECASE))
                relay.wait_for(state="visible", timeout=30_000)
                check(True, f"getUserMedia fake capture started ({relay.inner_text()!r})")

                advisory = wait_until(
                    lambda: advisory_text(page),
                    args.timeout,
                    1.0,
                    "visible Possible knife advisory from the real model",
                )
                check(bool(re.search(r"possible\s+(?:kitchen\s+)?knife", advisory, re.IGNORECASE)), f"visible named advisory: {advisory!r}")

                cameras_status, cameras = api.call("GET", "/api/cameras")
                check(cameras_status == 200 and any(item.get("id") == camera_id and item.get("source_type") == "browser" for item in cameras), "personal browser camera remains present in the isolated database")

                def live_event() -> dict[str, Any] | None:
                    code, payload = api.call(
                        "GET",
                        "/api/events",
                        params={"camera_id": [camera_id], "event_type": ["weapon_detected"], "start": started_at, "page_size": 200},
                    )
                    if code != 200 or not isinstance(payload, dict):
                        return None
                    items = payload.get("items") or []
                    return items[0] if items else None

                event = wait_until(live_event, args.timeout, 1.0, "stored live weapon alert")
                check(event.get("event_type") == "weapon_detected", "stored record is a weapon_detected alert")
                check(event.get("source_mode") == "live", "stored alert is marked LIVE model output")
                check(event.get("detection_class") in {"knife", "kitchen knife"}, f"stored class is knife-family: {event.get('detection_class')!r}")
                check(
                    event.get("person_id") is None
                    and event.get("person") is None
                    and event.get("sighting_id") is None
                    and event.get("tracking_session_id") is None,
                    "stored alert is object-only (no person, sighting, or tracking-session link)",
                )
                check(event.get("human_review_status") == "unreviewed", "stored alert remains reviewable/unreviewed")
                check(event.get("has_evidence") is True, "stored alert has review evidence")
                metadata = event.get("metadata") or {}
                check(metadata.get("model_source") == "oiv7", f"stored alert came from the Open Images model: {metadata.get('model_source')!r}")
                check(metadata.get("hits", 0) >= 2, f"stored alert passed multi-frame confirmation ({metadata.get('hits')} hits)")

                status, detail = api.call("GET", f"/api/events/{event['id']}")
                check(status == 200 and detail.get("id") == event["id"], "stored alert is available through the review detail endpoint")
                status, summary = api.call("GET", "/api/events/weapon-summary")
                check(status == 200 and summary.get("unreviewed", 0) >= 1, "weapon review queue exposes the unreviewed alert")
                review_link = panel.get_by_role("link", name="Review camera alerts")
                check(review_link.is_visible() and "tab=weapons" in (review_link.get_attribute("href") or "") and camera_id in (review_link.get_attribute("href") or ""), "camera panel exposes a review-camera-alerts link")

                status, system = api.call("GET", "/api/system/status")
                vision = system.get("vision", {}) if status == 200 else {}
                check(vision.get("detector", {}).get("state") == "ready", f"real person/object detector is ready ({vision.get('detector', {}).get('state')!r})")
                check(vision.get("weapon", {}).get("state") == "ready" and vision.get("weapon", {}).get("source") == "oiv7", f"real Open Images weapon model is ready ({vision.get('weapon', {}).get('source')!r})")

                final_relay_text = relay.inner_text()
                stop_button = page.get_by_role("button", name="Stop my camera", exact=True)
                stop_button.click()
                page.get_by_role("button", name="Start my camera", exact=True).wait_for(state="visible", timeout=20_000)
                track_states = media_track_states(page)
                check(not track_states or all(state == "ended" for state in track_states), f"getUserMedia tracks stopped cleanly ({track_states or ['detached']})")

                def stopped() -> bool:
                    code, payload = api.call("GET", f"/api/cameras/{camera_id}/status")
                    if code != 200 or not isinstance(payload, dict):
                        return False
                    runtime = payload.get("runtime") or {}
                    return not runtime.get("running") and runtime.get("state") in {"stopped", "offline", "idle", "error"}

                wait_until(stopped, 20, 0.5, "backend camera worker stop")
                check(True, "camera worker stopped after the UI Stop my camera action")
                page.reload(wait_until="domcontentloaded", timeout=30_000)
                camera_state = page.get_by_test_id("camera-state")
                camera_state.wait_for(state="visible", timeout=20_000)
                check(bool(re.search(r"\bOff\b", camera_state.inner_text())), f"/camera UI shows camera off after settled stop ({camera_state.inner_text()!r})")

                check(not problems, "no console errors, page errors, or HTTP errors" + (f": {problems}" if problems else ""))
                log(f"DETAIL  relay badge before stop: {final_relay_text!r}")
                log(f"DETAIL  event id={event['id']} class={event.get('detection_class')} confidence={event.get('detection_confidence')} evidence={event.get('has_evidence')}")
                log("LIVE WEAPON CAMERA SMOKE: ALL CHECKS PASSED")
            return 0
        except (Failed, PlaywrightTimeoutError) as error:
            log(f"FAIL  {error}")
            if problems:
                log("Browser problems:")
                for problem in problems:
                    log(f"  - {problem}")
            return 1
        finally:
            if camera_id:
                try:
                    stop_status, _ = api.call("POST", f"/api/cameras/{camera_id}/stop")
                    delete_status, deleted = api.call("DELETE", f"/api/cameras/{camera_id}")
                    log(f"CLEANUP  temporary camera stop HTTP {stop_status}; delete HTTP {delete_status} {deleted}")
                except Exception as error:  # cleanup must not hide the original assertion
                    log(f"CLEANUP  camera cleanup error: {error}")
            try:
                api.call("POST", "/api/auth/logout")
            except Exception:
                pass
            if context is not None:
                try:
                    context.close()
                except Exception:
                    pass
            if browser is not None:
                try:
                    browser.close()
                except Exception:
                    pass
            server.stop()
            if server.output and args.show_server_log:
                log("SERVER LOG (tail):")
                REPORT_LINES.extend(server.output[-40:])
                print("\n".join(server.output[-40:]), flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeout", type=int, default=240, help="seconds to wait for the named advisory and stored alert")
    parser.add_argument("--startup-timeout", type=int, default=90, help="seconds to wait for the isolated backend")
    parser.add_argument("--chromium", default="/usr/bin/chromium", help="Chromium executable path")
    parser.add_argument("--report", type=Path, default=None, help=f"optional transcript path (for example {DEFAULT_REPORT})")
    parser.add_argument("--show-server-log", action="store_true", help="include the isolated server log tail on failure/debug")
    args = parser.parse_args()
    exit_code = 1
    try:
        exit_code = run(args)
    except Exception as error:
        log(f"FAIL  {type(error).__name__}: {error}")
        exit_code = 1
    finally:
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text("\n".join(REPORT_LINES) + "\n", encoding="utf-8")
            print(f"transcript: {args.report}", flush=True)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
