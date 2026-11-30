#!/usr/bin/env python3
"""
Flag Trainer — Automated Regression & Adversarial Smoke Test Suite.

Runs static checks + real Playwright Chromium checks against index.html across
desktop and mobile viewports.

Usage:
  python3 scripts/smoke-test.py           # Fail on regressions; warn on tracked open audit items
  python3 scripts/smoke-test.py --strict  # Fail on BOTH regressions and open audit items
"""

import argparse
import http.server
import re
import socketserver
import subprocess
import sys
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

REPO_ROOT = Path(__file__).resolve().parent.parent
INDEX_HTML = REPO_ROOT / "index.html"


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(REPO_ROOT), **kwargs)

    def log_message(self, *args):
        pass


def extract_inline_script(html: str) -> str:
    m = re.findall(r"<script>([\s\S]*?)</script>", html)
    if not m:
        raise RuntimeError("No inline <script> block found in index.html")
    return m[-1]


def check_js_syntax(js_code: str) -> None:
    tmp_js = Path("/tmp/flag_trainer_smoke_check.js")
    tmp_js.write_text(js_code, encoding="utf-8")
    proc = subprocess.run(["node", "--check", str(tmp_js)], capture_output=True, text=True)
    if proc.returncode != 0:
        raise AssertionError(f"JavaScript syntax error:\n{proc.stderr}")


def find_unreferenced_top_level_functions(js_code: str, html: str) -> list[str]:
    """Detect top-level `function foo(...)` declarations with zero call sites in HTML or JS."""
    # Strip single-line and block comments before counting references
    js_no_comments = re.sub(r"/\*[\s\S]*?\*/", "", js_code)
    js_no_comments = re.sub(r"//.*", "", js_no_comments)
    html_no_script = html[: html.rfind("<script>")]

    decls = re.findall(r"^  function\s+([A-Za-z0-9_$]+)\s*\(", js_no_comments, flags=re.MULTILINE)
    unused = []
    for name in decls:
        pattern = r"\b" + re.escape(name) + r"\b"
        js_refs = len(re.findall(pattern, js_no_comments))
        html_refs = len(re.findall(pattern, html_no_script))
        # 1 occurrence in JS is the declaration itself
        if js_refs <= 1 and html_refs == 0:
            unused.append(name)
    return unused


def check_static_audits(html: str, js_code: str) -> list[tuple[str, str]]:
    """Return list of (ticket, description) warnings for tracked perf/hygiene audits."""
    warnings = []

    # VEX-36: Synchronous render-blocking MapLibre <script>
    if re.search(r'<script\s+src="[^"]*maplibre-gl[^"]*"(?![^>]*\b(?:defer|async)\b)[^>]*>', html):
        warnings.append(("VEX-36", "MapLibre GL <script> is synchronous (missing defer/lazy load)"))

    # VEX-40: backdrop-filter on mobile sticky .flag-action-row or animated filter on #flag-img
    if re.search(r"\.flag-action-row\s*\{[^}]*backdrop-filter\s*:", html, flags=re.S):
        warnings.append(("VEX-40", "Mobile .flag-action-row uses backdrop-filter over WebGL map"))
    if re.search(r"#flag-img\s*\{[^}]*transition:[^;]*\bfilter\b", html, flags=re.S):
        warnings.append(("VEX-40", "#flag-img animates CSS filter during zoom transition"))

    # VEX-49: Unused top-level helper functions
    unused = find_unreferenced_top_level_functions(js_code, html)
    if unused:
        warnings.append(("VEX-49", f"Unused top-level JS function(s): {', '.join(unused)}"))

    return warnings


def run_browser_checks(port: int) -> tuple[list[str], list[tuple[str, str]]]:
    """Run Playwright desktop & mobile checks. Returns (hard_failures, audit_warnings)."""
    hard_failures: list[str] = []
    audit_warnings: list[tuple[str, str]] = []
    page_errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        # ------------------------------------------------------------------
        # 1. Desktop (1280x860): core flows, VEX-22/23/28 regressions & audits
        # ------------------------------------------------------------------
        page = browser.new_page(viewport={"width": 1280, "height": 860})
        page.on("pageerror", lambda err: page_errors.append(f"Desktop pageerror: {err}"))
        page.goto(f"http://127.0.0.1:{port}/index.html", wait_until="load")
        page.wait_for_timeout(1200)

        # Ensure borders load for geometry checks
        page.evaluate("() => loadStaticCountryBorders()")

        # Check zero desktop horizontal overflow
        desk_overflow = page.evaluate(
            "() => ({ sw: document.documentElement.scrollWidth, iw: window.innerWidth })"
        )
        if desk_overflow["sw"] > desk_overflow["iw"] + 1:
            hard_failures.append(f"Desktop horizontal overflow: {desk_overflow}")

        # Negative constraint: Vatican City override intact (VEX-22)
        va_ok = page.evaluate("""() => {
          const va = findFlagItemByName("Vatican City");
          const g = getCountryGeometry(va);
          return !!(g && isLatLngInsideGeoJson(41.9029, 12.4534, g));
        }""")
        if not va_ok:
            hard_failures.append("VEX-22 regression: Vatican City border override or hit-test failed")

        # Negative constraint: Cyprus full-island override (VEX-28)
        cy_check = page.evaluate("""() => {
          const cy = findFlagItemByName("Cyprus");
          const g = getCountryGeometry(cy);
          if (!g) return { ok: false, hasOverride: false };
          return {
            hasOverride: !!(typeof COUNTRY_BORDER_OVERRIDES !== "undefined" && COUNTRY_BORDER_OVERRIDES.cy),
            south: isLatLngInsideGeoJson(34.70, 33.044, g),
            north: isLatLngInsideGeoJson(35.330, 33.319, g),
            karpas: isLatLngInsideGeoJson(35.55, 34.30, g),
          };
        }""")
        if not (cy_check.get("hasOverride") and cy_check["south"] and cy_check["north"] and cy_check["karpas"]):
            hard_failures.append(f"VEX-28 regression: Cyprus full-island override/hit-test failed: {cy_check}")

        # Check map_pin mode: Hint 2 map movement (VEX-23) + post-guess auto-move + antimeridian wrap (VEX-31)
        page.evaluate('changeFlagTrainerMode("map_pin")')
        page.wait_for_timeout(1600)

        before = page.evaluate("""() => {
          flagStudyMap.jumpTo({ center: [-100, -10], zoom: 2 });
          const c = flagStudyMap.getCenter();
          return { lng: c.lng, lat: c.lat, zoom: flagStudyMap.getZoom() };
        }""")
        page.evaluate("triggerProgressiveFlagHint(); triggerProgressiveFlagHint();")
        page.wait_for_timeout(700)
        after_hint2 = page.evaluate("""() => {
          const c = flagStudyMap.getCenter();
          return { lng: c.lng, lat: c.lat, zoom: flagStudyMap.getZoom() };
        }""")
        hint2_delta = abs(after_hint2["lng"] - before["lng"]) + abs(after_hint2["lat"] - before["lat"])
        if hint2_delta > 0.01:
            hard_failures.append(f"VEX-23 regression: Hint 2 moved map camera in map_pin mode (delta={hint2_delta:.2f} deg)")

        # Post-guess reveal must still move the map
        page.evaluate("""() => {
          flagUserPinCoords = { lat: 0, lng: 0 };
          const btn = document.getElementById("btn-flag-action");
          btn.disabled = false;
          handleFlagMainButton();
        }""")
        page.wait_for_timeout(1200)
        post_reveal = page.evaluate("""() => {
          const c = flagStudyMap.getCenter();
          return { lng: c.lng, lat: c.lat, state: flagState };
        }""")
        reveal_delta = abs(post_reveal["lng"] - before["lng"]) + abs(post_reveal["lat"] - before["lat"])
        if post_reveal["state"] != "revealed" or reveal_delta < 1.0:
            hard_failures.append(f"Post-guess auto map move broken: before={before}, post={post_reveal}")

        # VEX-31: wrapped longitude click on map_pin
        wrap_ok = page.evaluate("""() => {
          const jp = findFlagItemByName("Japan");
          const g = getCountryGeometry(jp);
          const fakeLngLat = new maplibregl.LngLat(138.25 + 360, 36.2);
          flagState = "guessing";
          flagUserPinCoords = null;
          flagStudyMap.fire("click", {
            lngLat: fakeLngLat,
            originalEvent: { target: flagStudyMap.getCanvas() }
          });
          return !!(flagUserPinCoords && isLatLngInsideGeoJson(flagUserPinCoords.lat, flagUserPinCoords.lng, g));
        }""")
        if not wrap_ok:
            hard_failures.append("VEX-31 regression: map_pin click handler failed to wrap longitudes (lng + 360)")

        # VEX-33: async race guard keeps Next disabled until border evaluation promise resolves
        race_check = page.evaluate("""async () => {
          const origPromise = countryBordersPromise;
          let releaseBorders;
          countryBordersPromise = new Promise(resolve => { releaseBorders = resolve; });
          const answeredBefore = flagTotalAnswered;
          const cardBefore = currentFlagItem ? currentFlagItem.name : null;
          flagState = "guessing";
          flagUserPinCoords = { lat: 0, lng: 0 };
          handleFlagMainButton();
          const btn = document.getElementById("btn-flag-action");
          const disabledWhilePending = btn.disabled && flagPinEvaluating === true;
          // Attempt premature Space/Next click while border promise is still pending
          handleFlagMainButton();
          const stayedOnSameCard = currentFlagItem && currentFlagItem.name === cardBefore;
          releaseBorders();
          await countryBordersPromise;
          await new Promise(r => setTimeout(r, 30));
          countryBordersPromise = origPromise;
          return {
            disabledWhilePending,
            stayedOnSameCard,
            enabledAfterResolve: !btn.disabled && flagPinEvaluating === false,
            gradedAfterResolve: flagTotalAnswered === answeredBefore + 1,
          };
        }""")
        if not all(race_check.values()):
            hard_failures.append(f"VEX-33 regression: map_pin async grading guard failed: {race_check}")

        # VEX-32: Look-Alikes must not corrupt Classic Deck Sweep count
        la_check = page.evaluate("""() => {
          startFlagTrainerRun("look_alikes");
          const opt = document.getElementById("opt-flag-endless-nr").textContent;
          const expected = getFilteredFlagNations().length;
          return { opt, expected, ok: opt.includes("(" + expected + " ") };
        }""")
        if not la_check["ok"]:
            hard_failures.append(f"VEX-32 regression: Look-Alikes corrupted Classic Deck Sweep label: {la_check['opt']!r} (expected {la_check['expected']})")

        # VEX-34: Multiple Choice disables main button while guessing (no Skip); picking a choice locks/highlights/enables Next
        mc_check = page.evaluate("""() => {
          startFlagTrainerRun("multiple_choice");
          const btn = document.getElementById("btn-flag-action");
          const disabledWhileGuessing = btn.disabled;
          handleFlagMainButton();
          const blockedSpaceSkip = (flagState === "guessing");
          const answeredBefore = flagTotalAnswered;
          submitFlagMcChoice(0);
          const btns = [0, 1, 2, 3].map(i => document.getElementById("mc-btn-" + i));
          return {
            disabledWhileGuessing,
            blockedSpaceSkip,
            revealedAfterChoice: flagState === "revealed",
            nextEnabledAfterChoice: !btn.disabled,
            gradedAfterChoice: flagTotalAnswered === answeredBefore + 1,
            allDisabled: btns.every(b => b.disabled),
            hasCorrectHighlight: btns.some(b => b.classList.contains("mc-correct")),
          };
        }""")
        if not all(mc_check.values()):
            hard_failures.append(f"VEX-34 regression: Multiple Choice flow failed: {mc_check}")

        page.close()

        # ------------------------------------------------------------------
        # 2. Mobile viewports (360x740 and 390x844): overflow & Deck/Mode drawer
        # ------------------------------------------------------------------
        for vw, vh in [(360, 740), (390, 844)]:
            mpage = browser.new_page(viewport={"width": vw, "height": vh}, has_touch=True, is_mobile=True)
            mpage.on("pageerror", lambda err, dims=f"{vw}x{vh}": page_errors.append(f"Mobile {dims} pageerror: {err}"))
            mpage.goto(f"http://127.0.0.1:{port}/index.html", wait_until="load")
            mpage.wait_for_timeout(800)

            ov = mpage.evaluate("""() => {
              const row = document.getElementById("flag-controls-row");
              return {
                docSW: document.documentElement.scrollWidth,
                winIW: window.innerWidth,
                rowSW: row ? row.scrollWidth : 0,
                rowCW: row ? row.clientWidth : 0,
              };
            }""")
            if ov["docSW"] > ov["winIW"] + 1 or ov["rowSW"] > ov["rowCW"] + 1:
                hard_failures.append(f"Mobile {vw}x{vh} horizontal overflow: {ov}")

            # Verify Deck & Mode drawer toggles open and closed (VEX-18 / VEX-24)
            drawer_ok = mpage.evaluate("""() => {
              const btn = document.getElementById("btn-mobile-options");
              const row = document.getElementById("flag-controls-row");
              if (!btn || !row) return false;
              btn.click();
              const opened = row.classList.contains("options-open");
              btn.click();
              const closed = !row.classList.contains("options-open");
              return opened && closed;
            }""")
            if not drawer_ok:
                hard_failures.append(f"Mobile {vw}x{vh}: Deck & Mode drawer failed to toggle")

            mpage.close()

        browser.close()

    for err in page_errors:
        hard_failures.append(err)

    return hard_failures, audit_warnings


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Flag Trainer regression & adversarial smoke tests.")
    parser.add_argument("--strict", action="store_true", help="Fail if any tracked [AUDIT WARN] check fails.")
    args = parser.parse_args()

    html = INDEX_HTML.read_text(encoding="utf-8")
    js_code = extract_inline_script(html)

    # 1. JS syntax check
    try:
        check_js_syntax(js_code)
        print("[PASS] Inline JS syntax check (node --check)")
    except AssertionError as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 1

    # 2. Static audits
    audit_warnings = check_static_audits(html, js_code)

    # 3. Local HTTP server + Playwright checks
    httpd = socketserver.TCPServer(("127.0.0.1", 0), QuietHandler)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        hard_failures, browser_warnings = run_browser_checks(port)
        audit_warnings.extend(browser_warnings)
    finally:
        httpd.shutdown()

    if not hard_failures:
        print("[PASS] All regression checks passed (desktop, mobile 360x740 & 390x844, 0 page errors)")
    else:
        for f in hard_failures:
            print(f"[FAIL] {f}", file=sys.stderr)

    if audit_warnings:
        print(f"\nTracked audit items ({len(audit_warnings)}):")
        for ticket, msg in audit_warnings:
            level = "FAIL" if args.strict else "AUDIT WARN"
            print(f"  [{level}] {ticket}: {msg}")
    else:
        print("[PASS] Zero tracked audit warnings!")

    if hard_failures or (args.strict and audit_warnings):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
