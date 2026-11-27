#!/usr/bin/env python3
"""Exercise sign-in-free demo entry, first-open tour, navbar role switching and exit.

Usage: python scripts/demo_access_smoke.py [--base http://127.0.0.1:3000]
Requires a running RTVIS instance and Playwright; uses system Chromium when available.
"""
from __future__ import annotations

import argparse
from pathlib import Path
from playwright.sync_api import sync_playwright


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:3000")
    parser.add_argument("--chromium", default="/usr/bin/chromium" if Path("/usr/bin/chromium").exists() else None)
    args = parser.parse_args()

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=args.chromium, args=["--no-sandbox"]) if args.chromium else p.chromium.launch()
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.goto(f"{args.base}/login")
        page.get_by_role("heading", name="Explore without signing in").wait_for()
        print("PASS  public login offers password-free demo roles")

        page.get_by_role("button", name="Try").nth(2).click()
        page.get_by_role("heading", name="Welcome to RTVIS").wait_for()
        page.get_by_text("DEMO", exact=True).wait_for()
        page.get_by_role("button", name="Skip tour").click()
        print("PASS  Viewer demo session starts and first-open tour appears")

        for testid in ("task-demo", "task-video", "task-photo", "task-register", "task-review", "task-search"):
            page.locator(f"[data-testid={testid}]").wait_for()
        print("PASS  Start here shows all six task cards (demo, video, photo, register, review, search)")

        role_switcher = page.get_by_role("combobox", name="Viewing as role")
        if not role_switcher.is_visible():
            raise AssertionError("Demo role switcher is not visible at mobile width")
        role_switcher.select_option("operator")
        page.wait_for_function("document.querySelector('[aria-label=\\\"Viewing as role\\\"]')?.value === 'operator'")
        page.get_by_role("heading", name="Welcome to RTVIS").wait_for()
        page.get_by_role("button", name="Skip tour").click()
        print("PASS  navbar switches role to Operator and shows its first-open tour")

        page.get_by_role("button", name="Open welcome tour").click()
        page.get_by_role("heading", name="Welcome to RTVIS").wait_for()
        page.get_by_role("button", name="Skip tour").click()
        print("PASS  navbar tour launcher reopens the guide on mobile")

        page.get_by_role("button", name="Exit", exact=True).click()
        page.wait_for_url("**/login")
        page.get_by_role("heading", name="Explore without signing in").wait_for()
        print("PASS  exit ends the demo session and returns to sign-in-free entry")
        browser.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
