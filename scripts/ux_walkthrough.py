#!/usr/bin/env python3
"""Browser walkthrough of the "easy to use" flows, as a first-time user would do them.

No password needed: it uses the one-click demo Admin session, then switches to Viewer.
Steps: first-open tour -> Start here -> Watch the demo -> check a sample knife photo ->
guided face registration with sample Person A -> recognise a different photo of Person A ->
analyse the sample weapon video to completion -> review list + alert drawer -> dashboard ->
settings/system -> Viewer sees a clear "Admin role needed" message.

Screenshots go to docs/screenshots/ux-*.png and a transcript to docs/evidence/ux_walkthrough.txt.
Any browser console error, page error or HTTP 5xx fails the run. The uploaded VID- camera is
deleted at the end; the SYN-A001 sample person is kept so the demo stays useful.

    python3 scripts/ux_walkthrough.py --base http://127.0.0.1:3000
"""
from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import Page, expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = ROOT / "docs" / "screenshots"
OUT = ROOT / "docs" / "evidence" / "ux_walkthrough.txt"
LINES: list[str] = []


def log(msg: str) -> None:
    print(msg, flush=True)
    LINES.append(msg)


def shot(page: Page, name: str, full: bool = True) -> None:
    page.screenshot(path=str(SHOTS / f"{name}.png"), full_page=full)
    log(f"      screenshot docs/screenshots/{name}.png")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:3000")
    ap.add_argument("--chromium", default="/usr/bin/chromium" if Path("/usr/bin/chromium").exists() else None)
    ap.add_argument("--video-timeout", type=int, default=180)
    args = ap.parse_args()
    SHOTS.mkdir(parents=True, exist_ok=True)
    problems: list[str] = []
    video_id: str | None = None
    log(f"RTVIS UX walkthrough against {args.base} at {time.strftime('%Y-%m-%d %H:%M:%S %Z')}")

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=args.chromium, args=["--no-sandbox"]) if args.chromium else p.chromium.launch()
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        # Start with every "How this page works" panel in its default (open) state.
        page = context.new_page()
        # Chromium logs every non-2xx fetch as a console error. A 409 from POST /api/people is the
        # deliberate "already registered" path the wizard handles, so it is recorded, not failed.
        def on_console(m) -> None:
            if m.type != "error":
                return
            if "status of 409" in m.text:
                log("      note: expected HTTP 409 (roll number already registered) handled by the wizard")
                return
            problems.append(f"console: {m.text}")

        page.on("console", on_console)
        page.on("pageerror", lambda e: problems.append(f"pageerror: {e}"))
        page.on("response", lambda r: r.status >= 500 and problems.append(f"HTTP {r.status} {r.url}"))
        try:
            # 1. Sign-in-free entry and the first-open tour
            page.goto(f"{args.base}/login")
            page.get_by_role("button", name="Try").nth(0).click()  # roles are ordered admin, operator, viewer
            page.get_by_role("heading", name="Welcome to RTVIS").wait_for()
            shot(page, "ux-01-welcome-tour", full=False)
            page.get_by_role("button", name="Skip tour").click()
            log("PASS  1 demo Admin session opens with the plain-language welcome tour")

            # 2. Start here
            for testid in ("task-demo", "task-video", "task-photo", "task-register", "task-camera", "task-review", "task-search"):
                page.locator(f"[data-testid={testid}]").wait_for()
            shot(page, "ux-02-start-here")
            log("PASS  2 Start here shows the 5-step explanation and seven task cards")

            # 3. Watch the demo (loads demo data if needed, starts DEMO-CAM, opens Live)
            page.locator("[data-testid=task-demo]").get_by_role("button").first.click()
            page.wait_for_url(re.compile(r"/live\?camera="), timeout=30000)
            page.wait_for_timeout(9000)
            shot(page, "ux-03-live-demo", full=False)
            expect(page.locator("[aria-label='Overlay legend']")).to_contain_text("red box")
            log("PASS  3 'Watch the demo' starts the DEMO camera and opens Live monitoring with the colour legend")

            # 4. Check a sample photo (knife)
            page.goto(f"{args.base}/analyze?tab=photo")
            page.locator("[data-testid=sample-knife-photo]").get_by_role("button", name="Check").click()
            findings = page.locator("[data-testid=photo-findings]")
            findings.wait_for(timeout=60000)
            expect(findings).to_contain_text("possible weapon-class object")
            expect(findings).to_contain_text("Knife")
            shot(page, "ux-04-photo-knife")
            log(f"PASS  4 sample knife photo -> '{findings.locator('li').first.inner_text()}'")

            # 5. Guided face registration with sample Person A
            page.goto(f"{args.base}/people?register=1")
            wizard = page.locator("[data-testid=register-face-wizard]")
            wizard.wait_for()
            wizard.get_by_role("button", name="Use sample Person A").click()
            shot(page, "ux-05-register-step1", full=False)
            wizard.get_by_role("button", name="Save and continue").click()
            existing = wizard.get_by_role("button", name="Add photos to this person")
            step2 = wizard.get_by_text("Add 1–10 clear photos of")
            for _ in range(100):
                if step2.is_visible() or existing.is_visible():
                    break
                page.wait_for_timeout(100)
            if existing.is_visible():
                log("      SYN-A001 already registered: wizard offered 'Add photos to this person' (409 path)")
                existing.click()
            step2.wait_for()
            wizard.locator("img[alt^='Selected photo']").first.wait_for(timeout=15000)
            shot(page, "ux-06-register-step2", full=False)
            wizard.get_by_role("button", name=re.compile(r"^Register 1 photo")).click()
            wizard.get_by_text(re.compile(r"is (already )?registered$")).wait_for(timeout=60000)
            shot(page, "ux-07-register-result", full=False)
            log(f"PASS  5 guided registration: {wizard.get_by_role('list', name='Photo check results').inner_text().splitlines()[0:2]}")

            # 6. Test with a different photo of Person A -> recognised
            wizard.get_by_role("link", name="Test with a different photo").click()
            page.wait_for_url(re.compile(r"/analyze\?tab=photo"))
            page.locator("[data-testid=sample-person-a-alt]").get_by_role("button", name="Check").click()
            findings.wait_for(timeout=60000)
            expect(findings).to_contain_text("AI match:")
            expect(findings).to_contain_text("SYN-A001")
            shot(page, "ux-08-photo-recognised")
            match_line = findings.get_by_text("AI match:").inner_text()
            log(f"PASS  6 different photo of Person A -> '{match_line}'")

            # 7. Analyse the sample weapon video end to end
            page.goto(f"{args.base}/analyze")
            page.locator("[data-testid=sample-weapon-video]").get_by_role("button", name="Analyse this sample").click()
            page.wait_for_url(re.compile(r"/analyze\?video="), timeout=30000)
            video_id = page.url.split("video=")[1].split("&")[0]
            page.wait_for_timeout(6000)
            shot(page, "ux-09-video-running", full=False)
            deadline = time.time() + args.video_timeout
            while time.time() < deadline and not page.get_by_text("Finished", exact=False).first.is_visible():
                page.wait_for_timeout(1000)
            expect(page.get_by_text(re.compile(r"^Finished"))).to_be_visible()
            heading = page.get_by_text(re.compile(r"^Weapon-class alerts \(\d+\)"))
            expect(heading).to_be_visible(timeout=15000)
            page.wait_for_timeout(1500)
            shot(page, "ux-10-video-results")
            log(f"PASS  7 sample weapon video analysed to completion -> '{heading.inner_text()}'")

            # 8. Review list and alert drawer
            page.goto(f"{args.base}/sightings?tab=weapons")
            page.locator("table tbody tr").first.wait_for(timeout=15000)
            shot(page, "ux-11-weapon-review-list")
            page.locator("table tbody tr").first.click()
            page.get_by_role("button", name="Confirm weapon present").wait_for(timeout=10000)
            expect(page.get_by_role("button", name="False alarm")).to_be_visible()
            shot(page, "ux-12-weapon-alert-drawer", full=False)
            log("PASS  8 Weapon alerts tab lists alerts; drawer offers 'Confirm weapon present' / 'False alarm'")
            page.keyboard.press("Escape")

            # 9. Dashboard and model status
            page.goto(f"{args.base}/dashboard")
            page.get_by_text("Recent sightings").first.wait_for(timeout=15000)
            page.wait_for_timeout(1200)
            shot(page, "ux-13-dashboard")
            page.goto(f"{args.base}/settings?tab=system")
            page.get_by_text("AI models").first.wait_for(timeout=15000)
            page.wait_for_timeout(1200)
            shot(page, "ux-14-settings-system")
            log("PASS  9 dashboard and Settings > System render")

            # 10. Viewer role gets a clear explanation instead of a broken button
            page.get_by_role("combobox", name="Viewing as role").select_option("viewer")
            page.wait_for_function("document.querySelector('[aria-label=\"Viewing as role\"]')?.value === 'viewer'")
            skip = page.get_by_role("button", name="Skip tour")
            skip.wait_for(timeout=10000)
            skip.click()
            page.goto(f"{args.base}/analyze")
            page.get_by_text("Admin role needed").wait_for(timeout=10000)
            shot(page, "ux-15-viewer-analyze", full=False)
            log("PASS 10 Viewer sees 'Admin role needed' with how to switch role, on Analyse")
        finally:
            if video_id:
                status = page.evaluate(
                    """async (id) => { const r = await fetch('/api/auth/demo', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({role:'admin'})});
                       const t = (await r.json()).token; const d = await fetch('/api/cameras/' + id, {method:'DELETE', headers:{Authorization:'Bearer ' + t}});
                       await fetch('/api/auth/logout', {method:'POST', headers:{Authorization:'Bearer ' + t}}); return d.status; }""",
                    video_id,
                )
                log(f"      cleanup: deleted uploaded sample camera -> HTTP {status}")
            browser.close()

    if problems:
        for prob in problems:
            log(f"FAIL  {prob}")
        return 1
    log("ALL STEPS PASSED (0 console errors, 0 page errors, 0 HTTP 5xx)")
    return 0


if __name__ == "__main__":
    try:
        code = main()
    except Exception as exc:  # record the failing step in the transcript
        log(f"FAIL  {exc.__class__.__name__}: {str(exc).splitlines()[0] if str(exc) else ''}")
        code = 1
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(LINES) + "\n")
    print(f"transcript: {OUT}")
    sys.exit(code)
