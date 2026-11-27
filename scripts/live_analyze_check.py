#!/usr/bin/env python3
"""Live API check for the media-analysis and weapon-alert features (run against a running RTVIS).

Uses a one-click demo session (no password). Exercises, in order:
  samples catalogue -> sample file download -> photo check (knife / car / Person C)
  -> one-click sample video analysis -> poll until finished -> per-video results
  -> weapon-summary -> cleanup (delete the VID- camera).
Writes a plain-text transcript to docs/evidence/live_analyze_check.txt and exits non-zero on failure.

    python3 scripts/live_analyze_check.py --base http://127.0.0.1:3000
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "evidence" / "live_analyze_check.txt"
LINES: list[str] = []


def log(msg: str) -> None:
    print(msg)
    LINES.append(msg)


class Api:
    def __init__(self, base: str) -> None:
        self.base = base.rstrip("/")
        self.token: str | None = None

    def call(self, method: str, path: str, body: dict | None = None, raw: bytes | None = None, ctype: str | None = None) -> tuple[int, Any]:
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        req = urllib.request.Request(self.base + path, data=data, method=method)
        if body is not None:
            req.add_header("Content-Type", "application/json")
        if ctype:
            req.add_header("Content-Type", ctype)
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                payload = resp.read()
                kind = resp.headers.get("Content-Type", "")
                return resp.status, (json.loads(payload) if payload and "json" in kind else payload)
        except urllib.error.HTTPError as err:
            text = err.read().decode(errors="replace")
            try:
                return err.code, json.loads(text)
            except ValueError:
                return err.code, text

    def upload(self, path: str, field: str, filename: str, content: bytes, mime: str) -> tuple[int, Any]:
        boundary = uuid.uuid4().hex
        body = (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{field}\"; filename=\"{filename}\"\r\n"
            f"Content-Type: {mime}\r\n\r\n"
        ).encode() + content + f"\r\n--{boundary}--\r\n".encode()
        return self.call("POST", path, raw=body, ctype=f"multipart/form-data; boundary={boundary}")


def expect(cond: bool, msg: str) -> None:
    log(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        raise SystemExit(1)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:3000")
    ap.add_argument("--timeout", type=int, default=240)
    args = ap.parse_args()
    api = Api(args.base)
    log(f"RTVIS live analyse check against {args.base} at {time.strftime('%Y-%m-%d %H:%M:%S %Z')}")

    status, login = api.call("POST", "/api/auth/demo", {"role": "admin"})
    expect(status == 200 and "token" in login, f"demo admin session (HTTP {status})")
    api.token = login["token"]

    status, samples = api.call("GET", "/api/analyze/samples")
    expect(status == 200 and isinstance(samples, list), f"samples catalogue lists {len(samples)} item(s)")
    keys = {s["key"]: s for s in samples}
    expect(all("path" not in s for s in samples), "catalogue does not expose server paths")
    for key in ("weapon-video", "knife-photo", "negative-photo", "person-c"):
        expect(keys.get(key, {}).get("available") is True, f"sample '{key}' available ({keys.get(key, {}).get('bytes')} bytes)")

    def photo(key: str):
        status, blob = api.call("GET", f"/api/analyze/samples/{key}/file")
        expect(status == 200 and isinstance(blob, bytes) and len(blob) > 1000, f"download sample '{key}' ({len(blob) if isinstance(blob, bytes) else 0} bytes)")
        status, result = api.upload("/api/analyze/photo", "file", keys[key]["filename"], blob, "image/jpeg")
        expect(status == 200, f"photo check '{key}' (HTTP {status})")
        alerts = [w for w in result["weapons"] if not w["below_threshold"]]
        log(f"     {key}: weapons={[(w['label'], round(w['confidence'], 2)) for w in alerts]} faces={result['summary']['faces']} "
            f"recognized={result['summary']['recognized']} people={result['summary']['people']} timings_ms={ {k: round(v) for k, v in result['timings_ms'].items()} }")
        return result, alerts

    _, knife = photo("knife-photo")
    expect(any(w["class"] == "knife" for w in knife), "knife photo -> knife alert")
    _, car = photo("negative-photo")
    expect(not car, "car photo -> no weapon alert")
    person_c, _ = photo("person-c")
    expect(person_c["summary"]["faces"] >= 1 and person_c["summary"]["recognized"] == 0, "unregistered Person C -> face found, not recognised")

    status, camera = api.call("POST", "/api/analyze/sample", {"key": "weapon-video"})
    cam_id = camera.get("id") if isinstance(camera, dict) else None
    try:
        expect(status in (200, 201) and camera["camera_code"].startswith("VID-"), f"one-click sample analysis started as {camera.get('camera_code')} (HTTP {status})")
        deadline = time.time() + args.timeout
        runtime = {}
        last = -1
        while time.time() < deadline:
            _, st = api.call("GET", f"/api/cameras/{cam_id}/status")
            runtime = st["runtime"]
            pct = (runtime.get("progress") or {}).get("percent")
            if pct is not None and int(pct) // 20 != last:
                last = int(pct) // 20
                log(f"     progress {pct:.0f}% state={runtime['state']} fps={runtime.get('fps')} counts={runtime.get('counts')}")
            if not runtime["running"] and runtime["state"] in ("completed", "error", "stopped", "idle"):
                break
            time.sleep(2)
        expect(runtime.get("state") == "completed", f"video analysis finished with state '{runtime.get('state')}' ({runtime.get('frames_processed')} frames)")
        status, results = api.call("GET", f"/api/analyze/videos/{cam_id}")
        expect(status == 200, "per-video results endpoint")
        classes = sorted({e["detection_class"] for e in results["weapon_alerts"]})
        log(f"     weapon alerts: {[(e['detection_class'], round(e['detection_confidence'], 2), e['source_mode'], e['person_id']) for e in results['weapon_alerts']]}")
        log(f"     counts={results['counts']} objects={results['objects']} recognized={len(results['recognized_people'])}")
        expect("knife" in classes and "handgun" in classes, f"weapon alert classes {classes} include knife and handgun")
        expect(all(e["person_id"] is None for e in results["weapon_alerts"]), "weapon alerts are not linked to any person")
        expect(all(e["source_mode"] == "live" for e in results["weapon_alerts"]), "weapon alerts are real-model (source_mode live)")
        expect(all(e["has_evidence"] for e in results["weapon_alerts"]), "every weapon alert has an evidence image")
        for key in ("camera", "counts", "people_tracked", "unidentified_people", "recognized_people", "objects", "weapon_alerts"):
            expect(key in results, f"results include '{key}' (matches client VideoResults type)")
        status, summary = api.call("GET", "/api/events/weapon-summary")
        expect(status == 200 and summary["enabled"] and summary["unreviewed"] >= len(results["weapon_alerts"]), f"weapon-summary unreviewed={summary.get('unreviewed')} model={summary.get('model', {}).get('model')}")
        status, listing = api.call("GET", "/api/analyze/videos")
        expect(status == 200 and any(v["id"] == cam_id for v in listing), "video appears in analysed-videos list")
    finally:
        if cam_id:
            status, _ = api.call("DELETE", f"/api/cameras/{cam_id}")
            log(f"     cleanup: DELETE camera -> HTTP {status}")
    api.call("POST", "/api/auth/logout")
    log("ALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    try:
        code = main()
    except SystemExit as exc:
        code = int(exc.code or 0)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(LINES) + "\n")
    print(f"transcript: {OUT}")
    sys.exit(code)
