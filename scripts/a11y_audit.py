#!/usr/bin/env python3
"""Automated accessibility audit of every RTVIS page with axe-core (WCAG 2.0/2.1 A and AA rules).

Signs in through the login form, opens each page of the running application, waits for it to
render and runs axe-core in the page. Violations are grouped by rule with their impact, and the
number of affected elements is shown. The script exits non-zero if any *critical* or *serious*
violation is found (use --fail-on to change this).

Automated rules catch roughly a third to a half of WCAG issues; a manual review with a screen
reader and keyboard is still needed before claiming conformance.

Usage:
    RTVIS_ADMIN_PASSWORD=... python3 scripts/a11y_audit.py [--base http://127.0.0.1:3000] [--axe /path/axe.min.js]
Without --axe, axe-core 4.10.2 is downloaded from cdnjs into a temporary cache.
"""
from __future__ import annotations
import argparse
import json
import os
import sys
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright
AXE_URL = "https://cdnjs.cloudflare.com/ajax/libs/axe-core/4.10.2/axe.min.js"
IMPACT_ORDER = ["critical", "serious", "moderate", "minor"]
def _call(base: str, method: str, path: str, token: str | None = None, body: dict | None = None) -> dict:
    req = urllib.request.Request(f"{base}{path}", data=json.dumps(body).encode() if body is not None else None, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = resp.read()
    return json.loads(raw) if raw else {}
def _axe_source(path: str | None) -> str:
    if path:
        return Path(path).read_text()
    cache = Path(tempfile.gettempdir()) / "rtvis-axe-4.10.2.min.js"
    if not cache.exists():
        urllib.request.urlretrieve(AXE_URL, cache)
    return cache.read_text()
def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default=os.environ.get("RTVIS_BASE_URL", "http://127.0.0.1:3000"))
    parser.add_argument("--username", default="admin")
    parser.add_argument("--axe", default=None, help="path to axe.min.js (default: download axe-core 4.10.2)")
    parser.add_argument("--fail-on", default="serious", choices=IMPACT_ORDER, help="lowest impact that fails the run")
    parser.add_argument("--chromium", default="/usr/bin/chromium" if Path("/usr/bin/chromium").exists() else None)
    args = parser.parse_args()
    password = os.environ.get("RTVIS_ADMIN_PASSWORD", "")
    if not password:
        print("Set RTVIS_ADMIN_PASSWORD", file=sys.stderr)
        return 2
    axe = _axe_source(args.axe)
    token = _call(args.base, "POST", "/api/auth/login", body={"username": args.username, "password": password})["token"]
    people = _call(args.base, "GET", "/api/people?" + urllib.parse.urlencode({"q": "SYN-A001"}), token)["items"] or _call(args.base, "GET", "/api/people", token)["items"]
    person = f"/people/{people[0]['id']}" if people else "/people"
    _call(args.base, "POST", "/api/auth/logout", token)
    pages = [
        ("Login", "/login", "#username"),
        ("Start here", "/", "[data-testid=task-demo]"),
        ("Main dashboard", "/dashboard", "text=Recent sightings"),
        ("Live monitoring", "/live", "text=In frame now"),
        ("Analyse video", "/analyze", "text=Or try a sample video"),
        ("Analyse photo", "/analyze?tab=photo", "text=Check one photo"),
        ("People and faces", "/people", "table"),
        ("Individual profile", person, "text=Movement history"),
        ("Sightings", "/sightings", "table"),
        ("Weapon alerts", "/sightings?tab=weapons", "text=Weapon alerts"),
        ("Search and trace", "/trace?go=1&mode=roll_number&term=SYN-A001", "table"),
        ("Reports", "/reports", "text=Generate"),
        ("Camera management", "/cameras", "[aria-label^=\"Edit \"]"),
        ("Settings: processing", "/settings?tab=processing", "text=Face recognition threshold"),
        ("Settings: system", "/settings?tab=system", "text=AI models"),
        ("Settings: audit", "/settings?tab=audit", "table"),
        ("Settings: administrators", "/settings?tab=admins", "table"),
        ("Usage guide", "/guide", "text=RTVIS usage guide"),
    ]
    fail_rank = IMPACT_ORDER.index(args.fail_on)
    totals = {impact: 0 for impact in IMPACT_ORDER}
    failing = 0
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=args.chromium, args=["--no-sandbox"]) if args.chromium else p.chromium.launch()
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        context.add_init_script(f"localStorage.setItem('rtvis.welcome-tour.v2:' + {json.dumps(args.username)} + ':admin', 'seen')")
        page = context.new_page()
        for index, (name, path, ready) in enumerate(pages):
            if index == 1:  # sign in after auditing the login page
                page.fill("#username", args.username)
                page.fill("#password", password)
                page.click("button[type=submit]")
                page.wait_for_url(lambda url: not url.endswith("/login"), timeout=15000)
            page.goto(f"{args.base}{path}")
            try:
                page.wait_for_selector(ready, timeout=15000)
            except Exception:
                print(f"[{name}] ready selector {ready!r} not found; auditing what rendered")
            page.wait_for_timeout(1200)
            page.add_script_tag(content=axe)
            result = page.evaluate(
                """async () => {
                    const r = await axe.run(document, {runOnly: {type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']}});
                    return {violations: r.violations.map(v => ({id: v.id, impact: v.impact, help: v.help, nodes: v.nodes.length,
                                                                 sample: v.nodes.slice(0, 2).map(n => n.target.join(' ')) })),
                            passes: r.passes.length};
                }"""
            )
            violations = sorted(result["violations"], key=lambda v: IMPACT_ORDER.index(v["impact"] or "minor"))
            print(f"[{name}] {path.split('?')[0]}: {result['passes']} rules passed, {len(violations)} rule(s) violated")
            for v in violations:
                impact = v["impact"] or "minor"
                totals[impact] += 1
                if IMPACT_ORDER.index(impact) <= fail_rank:
                    failing += 1
                print(f"    {impact:<8} {v['id']}: {v['help']} ({v['nodes']} element(s), e.g. {', '.join(v['sample'])})")
        browser.close()
    print("\nViolated rules by impact (summed over pages):", ", ".join(f"{k} {v}" for k, v in totals.items()))
    if failing:
        print(f"A11Y AUDIT: FAILED ({failing} rule violation(s) at '{args.fail_on}' impact or worse)")
        return 1
    print(f"A11Y AUDIT: PASSED (no violations at '{args.fail_on}' impact or worse)")
    return 0
if __name__ == "__main__":
    raise SystemExit(main())
