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
    return []


def check_static_regressions(html: str, js_code: str) -> list[str]:
    """Static hard-fail regression checks."""
    import json

    failures = []
    # VEX-36: No synchronous render-blocking MapLibre tags
    if re.search(r'<script\s+src="[^"]*maplibre-gl[^"]*"[^>]*>', html):
        failures.append("VEX-36 regression: synchronous MapLibre <script> tag present in index.html")
    if re.search(r'<link\s+[^>]*maplibre-gl[^>]*>', html):
        failures.append("VEX-36 regression: render-blocking MapLibre <link> tag present in index.html")

    # VEX-38: Bundled lossless 195-nation countries.geo.json + LICENSES.md
    geo_path = REPO_ROOT / "countries.geo.json"
    if not geo_path.is_file():
        failures.append("VEX-38 regression: countries.geo.json missing from repo root")
    else:
        geo = json.loads(geo_path.read_text(encoding="utf-8"))
        if len(geo.get("features", [])) != 195:
            failures.append(f"VEX-38 regression: countries.geo.json has {len(geo.get('features', []))} features (expected 195)")
    if not (REPO_ROOT / "LICENSES.md").is_file():
        failures.append("VEX-38 regression: LICENSES.md missing from repo root")

    # VEX-40: Mobile GPU compositing guardrails
    if re.search(r"\.flag-action-row\s*\{[^}]*backdrop-filter\s*:", html, flags=re.S):
        failures.append("VEX-40 regression: Mobile .flag-action-row uses backdrop-filter over WebGL map")
    if re.search(r"#flag-img\s*\{[^}]*transition:[^;]*\bfilter\b", html, flags=re.S):
        failures.append("VEX-40 regression: #flag-img animates CSS filter during zoom transition")
    if re.search(r"transition:\s*all\b", html):
        failures.append("VEX-40 regression: transition: all found in CSS")

    # VEX-49: Zero unused top-level JS helpers & single document click listener
    unused = find_unreferenced_top_level_functions(js_code, html)
    if unused:
        failures.append(f"VEX-49 regression: Unused top-level JS function(s): {', '.join(unused)}")
    doc_clicks = len(re.findall(r'document\.addEventListener\(\s*["\']click["\']', js_code))
    if doc_clicks > 1:
        failures.append(f"VEX-49 regression: Expected 1 consolidated document click listener, found {doc_clicks}")

    # AGENTS.md negative constraint #3: Keep legacy Linear credential cleanup in confirmClearHistory()
    if "flag_trainer_linear_api_key_v1" not in js_code or "flag_trainer_linear_prefs_v1" not in js_code:
        failures.append("AGENTS.md regression: legacy flag_trainer_linear_* cleanup keys removed from confirmClearHistory()")

    return failures


def run_browser_checks(port: int) -> tuple[list[str], list[tuple[str, str]]]:
    """Run Playwright desktop & mobile checks. Returns (hard_failures, audit_warnings)."""
    hard_failures: list[str] = []
    audit_warnings: list[tuple[str, str]] = []
    page_errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        # ------------------------------------------------------------------
        # 0. VEX-36 / VEX-37: Cold boot with Map on Reveal OFF fetches 0 map/border/local-flag assets
        # ------------------------------------------------------------------
        lazy_page = browser.new_page(viewport={"width": 1280, "height": 860})
        lazy_page.on("pageerror", lambda err: page_errors.append(f"Lazy-boot pageerror: {err}"))
        lazy_reqs: list[str] = []
        lazy_page.on("request", lambda req: lazy_reqs.append(req.url))
        lazy_page.add_init_script(
            'localStorage.setItem("flag_trainer_prefs_v1", JSON.stringify({ showMapOnReveal: false }));'
        )
        lazy_page.goto(f"http://127.0.0.1:{port}/index.html", wait_until="load")
        lazy_page.wait_for_timeout(900)
        if any("maplibre-gl" in u for u in lazy_reqs):
            hard_failures.append("VEX-36 regression: MapLibre fetched on boot even with Map on Reveal OFF")
        if any("countries.geo.json" in u or "ne_50m" in u for u in lazy_reqs):
            hard_failures.append("VEX-37 regression: GeoJSON borders fetched on boot even with Map on Reveal OFF")
        if any("/flags/" in u for u in lazy_reqs):
            hard_failures.append("VEX-36 regression: Unexpected local /flags/ 404 request on cold boot")
        # Toggling Map on Reveal ON must load MapLibre + local ./countries.geo.json on demand
        lazy_page.evaluate("toggleFlagMapOnReveal()")
        lazy_page.wait_for_timeout(1200)
        if not any("maplibre-gl" in u for u in lazy_reqs):
            hard_failures.append("VEX-36 regression: MapLibre did not lazy-load when Map on Reveal toggled ON")
        if not any(f"127.0.0.1:{port}/countries.geo.json" in u for u in lazy_reqs):
            hard_failures.append("VEX-38 regression: Local ./countries.geo.json was not loaded when Map toggled ON")
        lazy_page.close()

        # ------------------------------------------------------------------
        # 1. Desktop (1280x860): core flows, VEX-22/23/28/30..38 regressions
        # ------------------------------------------------------------------
        page = browser.new_page(viewport={"width": 1280, "height": 860})
        page.on("pageerror", lambda err: page_errors.append(f"Desktop pageerror: {err}"))
        page.goto(f"http://127.0.0.1:{port}/index.html", wait_until="load")
        page.wait_for_timeout(1200)

        # Ensure borders + MapLibre load for geometry & map checks
        page.evaluate("() => Promise.all([ensureMapLibreLoaded(), loadStaticCountryBorders()])")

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

        # VEX-50: Missing an MC guess renders yellow (#facc15) overlay; correct MC guess renders green (#22c55e)
        mc_color = page.evaluate("""async () => {
          flagShowMapOnReveal = true;
          startFlagTrainerRun("multiple_choice");
          const wrongIdx = flagMcChoices.findIndex(c => c.name !== currentFlagItem.name);
          submitFlagMcChoice(wrongIdx);
          await new Promise(r => setTimeout(r, 80));
          const missColor = currentOverlayData && currentOverlayData.borderFc.features[0]
            ? currentOverlayData.borderFc.features[0].properties.color : null;
          const missLabel = document.getElementById("flag-map-status-right").textContent;

          loadNextFlagCard();
          const rightIdx = flagMcChoices.findIndex(c => c.name === currentFlagItem.name);
          submitFlagMcChoice(rightIdx);
          await new Promise(r => setTimeout(r, 80));
          const hitColor = currentOverlayData && currentOverlayData.borderFc.features[0]
            ? currentOverlayData.borderFc.features[0].properties.color : null;
          const hitLabel = document.getElementById("flag-map-status-right").textContent;
          return {
            missYellow: missColor === "#facc15",
            missLabelOk: missLabel.includes("Yellow"),
            hitGreen: hitColor === "#22c55e",
            hitLabelOk: hitLabel.includes("Green"),
          };
        }""")
        if not all(mc_color.values()):
            hard_failures.append(f"VEX-50 regression: MC map overlay color check failed: {mc_color}")

        # VEX-46 / VEX-47 / VEX-48: Pre-normalized index, missedFlagsCache clear, end-of-deck precache skip
        hygiene_check = page.evaluate("""() => {
          const idxOk = (NATIONS.length === 195 && NATIONS_BY_NAME["Cyprus"] && NATIONS_BY_NAME["Cyprus"].iso2 === "cy");
          const mcDistinct = new Set(flagMcChoices.map(c => c && c.name)).size === 4;
          recordFlagOutcome("France", false);
          const missedBeforeClear = getMissedFlagsCount();
          confirmClearHistory();
          const missedAfterClear = getMissedFlagsCount();
          // At end of deck (flagCursor === flagDeck.length), precacheNextFlagImage should be a no-op
          const prevRef = activePreloadImg;
          flagCursor = flagDeck.length;
          precacheNextFlagImage();
          const skippedEndPrecache = (activePreloadImg === prevRef);
          return { idxOk, mcDistinct, missedBeforeClear: missedBeforeClear >= 1, missedAfterClear: missedAfterClear === 0, skippedEndPrecache };
        }""")
        if not all(hygiene_check.values()):
            hard_failures.append(f"VEX-45 regression: hygiene/cache checks failed: {hygiene_check}")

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

    # 2. Static regressions & audits
    hard_failures = check_static_regressions(html, js_code)
    audit_warnings = check_static_audits(html, js_code)

    # 3. Local HTTP server + Playwright checks
    httpd = socketserver.TCPServer(("127.0.0.1", 0), QuietHandler)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        browser_failures, browser_warnings = run_browser_checks(port)
        hard_failures.extend(browser_failures)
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
