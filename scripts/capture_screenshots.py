#!/usr/bin/env python3
"""Capture screenshots of every RTVIS page and report browser console errors.

Signs in through the real login form, visits each route of the running application and saves
full-page PNGs to docs/screenshots/. Also acts as a UI smoke test: any console error, uncaught
page error or failed API request (HTTP >= 500) is printed and makes the script exit non-zero.
It also checks that a roll-number search with no matches shows the guided empty state.

Usage:
    RTVIS_ADMIN_PASSWORD=... python scripts/capture_screenshots.py [--base http://127.0.0.1:3000]
Requires: pip install playwright (uses a system Chromium when --chromium is given).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "screenshots"


def _call(base: str, method: str, path: str, token: str | None = None, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"{base}{path}", data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = resp.read()
    return json.loads(raw) if raw else {}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default=os.environ.get("RTVIS_BASE_URL", "http://127.0.0.1:3000"))
    parser.add_argument("--username", default="admin")
    parser.add_argument("--chromium", default="/usr/bin/chromium" if Path("/usr/bin/chromium").exists() else None)
    args = parser.parse_args()
    password = os.environ.get("RTVIS_ADMIN_PASSWORD", "")
    if not password:
        print("Set RTVIS_ADMIN_PASSWORD", file=sys.stderr)
        return 2

    # Resolve a real person ID (prefer an enrolled live identity) for the profile page.
    token = _call(args.base, "POST", "/api/auth/login", body={"username": args.username, "password": password})["token"]
    people = _call(args.base, "GET", "/api/people?" + urllib.parse.urlencode({"q": "SYN-A001"}), token)["items"] or _call(args.base, "GET", "/api/people", token)["items"]
    person_id = people[0]["id"] if people else None
    _call(args.base, "POST", "/api/auth/logout", token)

    pages = [
        ("01-login", "/login", None),
        ("02-start-here", "/", "[data-testid=task-demo]"),
        ("03-dashboard", "/dashboard", "text=Recent sightings"),
        ("04-live-monitoring", "/live", "text=In frame now"),
        ("05-analyse-video", "/analyze", "text=Or try a sample video"),
        ("06-analyse-photo", "/analyze?tab=photo", "text=Check one photo"),
        ("07-people-and-faces", "/people", "text=SYN-A001"),
        ("08-individual-profile", f"/people/{person_id}" if person_id else "/people", "text=Movement history"),
        ("09-sightings", "/sightings", "table"),
        ("10-weapon-alerts", "/sightings?tab=weapons", "text=Weapon alerts"),
        ("11-search-trace", "/trace?go=1&mode=roll_number&term=SYN-A001&order=asc", "table"),
        ("12-reports", "/reports", "text=Generate"),
        ("13-camera-management", "/cameras", "text=SAMPLE-WALK"),
        ("14-settings-processing", "/settings?tab=processing", "text=Face recognition threshold"),
        ("15-settings-system", "/settings?tab=system", "text=AI models"),
        ("16-settings-audit", "/settings?tab=audit", "table"),
        ("17-settings-admins", "/settings?tab=admins", "table"),
        ("18-usage-guide", "/guide", "text=RTVIS usage guide"),
    ]
    OUT.mkdir(parents=True, exist_ok=True)
    problems: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=args.chromium, args=["--no-sandbox"]) if args.chromium else p.chromium.launch()
        context = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        context.add_init_script(f"localStorage.setItem('rtvis.welcome-tour.v2:' + {json.dumps(args.username)} + ':admin', 'seen')")
        page = context.new_page()
        page.on("console", lambda m: m.type == "error" and problems.append(f"console: {m.text}"))
        page.on("pageerror", lambda e: problems.append(f"pageerror: {e}"))
        page.on("response", lambda r: r.status >= 500 and problems.append(f"HTTP {r.status} {r.url}"))

        page.goto(f"{args.base}/login")
        page.wait_for_selector("#username")
        page.screenshot(path=str(OUT / "01-login.png"))
        page.fill("#username", args.username)
        page.fill("#password", password)
        page.click("button[type=submit]")
        page.wait_for_url(lambda url: not url.endswith("/login"), timeout=15000)

        for name, path, ready in pages[1:]:
            page.goto(f"{args.base}{path}")
            try:
                if ready:
                    page.wait_for_selector(ready, timeout=15000)
            except Exception as exc:  # keep going; record the issue
                problems.append(f"{name}: ready selector {ready!r} not found ({exc.__class__.__name__})")
            page.wait_for_timeout(2500 if "live" in path else 1200)
            page.screenshot(path=str(OUT / f"{name}.png"), full_page=name != "04-live-monitoring")
            print(f"saved {name}.png")

        # Empty-state check: a roll number with no sightings must show the guided empty state, not a blank table.
        page.goto(f"{args.base}/trace?go=1&mode=roll_number&term=NO-SUCH-ROLL-000")
        try:
            page.wait_for_selector("text=No sightings found", timeout=15000)
            page.wait_for_selector("text=Check the roll number spelling", timeout=5000)
            rows = page.locator("table tbody tr").count()
            if rows:
                problems.append(f"empty-state: {rows} result rows rendered for an unknown roll number")
            else:
                print("empty-state check: /trace roll_number=NO-SUCH-ROLL-000 shows 'No sightings found' with guidance, 0 rows")
        except Exception as exc:
            problems.append(f"empty-state: guided empty state not shown ({exc.__class__.__name__})")

        # Tablet layout check.
        tablet = browser.new_context(viewport={"width": 1024, "height": 768})
        tablet.add_init_script(f"localStorage.setItem('rtvis.welcome-tour.v2:' + {json.dumps(args.username)} + ':admin', 'seen')")
        tpage = tablet.new_page()
        tpage.goto(f"{args.base}/login")
        tpage.fill("#username", args.username)
        tpage.fill("#password", password)
        tpage.click("button[type=submit]")
        tpage.wait_for_url(lambda url: not url.endswith("/login"), timeout=15000)
        tpage.wait_for_timeout(1500)
        tpage.screenshot(path=str(OUT / "14-dashboard-tablet.png"))
        print("saved 14-dashboard-tablet.png")
        browser.close()

    if problems:
        print("\nProblems detected:")
        for item in problems:
            print(" -", item)
        return 1
    print("\nNo console errors, page errors or server errors.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
