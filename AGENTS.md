# Agent Instructions — Flag Trainer (`zacquidel/Flag-Trainer`)

This file defines the engineering conventions, non-negotiable guardrails, and verification workflow for **Flag Trainer**. Every contributor and AI agent working in this repository must follow these rules.

---

## 1. Project Conventions & Workflow
- **Official flags only:** Keep all flag imagery (`flagcdn.com` SVGs and any bundled `flags/*.svg`) aligned with current official national flags (MIT-licensed `flag-icons`) and keep `RAW_FLAG_NATIONS` Visual ID notes accurate to those designs.
- **Commercial-safe assets:** Only add third-party assets with permissive, commercial-friendly licenses (MIT, BSD, Public Domain, CC0) and document them in `LICENSES.md` if bundled.
- **Linear ↔ GitHub workflow:** Track work in Linear (`zacquidel`, team `Flag Trainer` / key `VEX`, project `Flag Trainer`) using the `linear-tasks` skill. Prefix branches with the issue key when applicable (e.g., `vex-30-...`) and include `Closes VEX-<N>` in PR descriptions.
- **Section comments:** Maintain the consistent `===...===` section banner comments across `<style>`, `<body>`, and `<script>` in `index.html`.
- **Mandatory Google Drive backup mirror (every push):** After every `git push` when the `gdrive` plugin is connected, automatically mirror pushed git-tracked files to `Flag Trainer/` (`1mbmHuOQPZWaS_jpfywp30QSYBFPd6ehW`) in-place (`gdrive mutate update`) using `flag-trainer-gdrive-sync`. Never delete remote Drive files automatically without user approval.
- **Pre-release tagging:** After merging user-verified work into `main`, tag a semantic pre-release (`v0.x.y`) and publish a GitHub Release via `flag-trainer-releases`.

---

## 2. Hard-Won Negative Constraints ("Do Not Break")
Before modifying or removing any of the following, inspect `git log -S <symbol>` — each exists to prevent a verified browser or UX regression:

1. **Keep `fitFlagImageToStage()` for flag sizing:** Do **not** replace it with pure CSS `aspect-ratio` + `max-width/max-height`. SVGs in flex containers size inconsistently across Chrome, Firefox, and Safari, breaking tight `border-radius`, `drop-shadow`, and click-to-zoom hitboxes (`1a732cf`, `60107dc`). Optimizing *when* it runs (rAF-throttled `resize`, deduplicated calls) is good; removing it is not.
2. **Keep `collapseMapAttributionControl()` guarded across `resize` / `idle` / `style.load`:** MapLibre's compact `AttributionControl` automatically re-expands on narrow mobile viewports after resize or style updates (`438e7cf`, VEX-25). Keep the listener (with a cheap class check) so attribution never covers the mobile map.
3. **Keep `localStorage.removeItem("flag_trainer_linear_api_key_v1")` and `"flag_trainer_linear_prefs_v1"` in `confirmClearHistory()`:** Pre-PR #15 builds stored user Linear credentials in `localStorage`. Retaining those cleanup lines guarantees returning users can scrub old credentials via **Clear History**.
4. **Keep `COUNTRY_BORDER_OVERRIDES` authoritative over GeoJSON feeds:** Overrides (`"va"` Vatican City, `"cy"` full-island Cyprus) fix real Natural Earth 1:50m omissions/misalignments and must always take precedence in `getCountryGeometry()`.
5. **Keep mobile `.flag-stage.flag-zoomed` rules AFTER all `@media (max-height: ...)` blocks:** Prevents Firefox Android height media queries from squishing the post-reveal zoom lightbox (`60107dc`, VEX-27).
6. **Never pan/move the map during progressive hints:** Hints in `map_pin` mode must reveal text clues only (`VEX-23`). Only post-guess reveal (`renderCountryOnStudyMap`) and new-card reset (`loadNextFlagCard`) may move the map camera.

---

## 3. Quality, Performance & Edge-Case Guardrails
Run the `web-quality-and-perf-gate` skill checklist before committing or opening any PR:

- **Boot & network:** Avoid adding render-blocking `<script>`/`<link>` tags or eager multi-MB fetches when features are inactive. Prefer `defer`/lazy-loading and compact GeoJSON payloads.
- **Async & timer safety:** Guard `Next` / `Submit` buttons until async callbacks (like `loadStaticCountryBorders().then(...)`) settle, and cancel pending camera/reveal timers whenever a new card loads.
- **Cross-mode invariants:** Any change to shared state (`flagDeck`, `flagState`, dropdown option labels, `handleFlagMainButton`) must be checked across all 5 modes (`smart_study`, `map_pin`, `multiple_choice`, `look_alikes`, `no_repeats_endless`).
- **Map & mobile GPU:** Always normalize user map clicks with `e.lngLat.wrap()`. Never place `backdrop-filter` over a live MapLibre WebGL canvas, avoid animating `filter` (`drop-shadow`) during zoom, avoid `transition: all`, and throttle `window.resize` with `requestAnimationFrame`.
- **Clean code:** Avoid re-parsing `localStorage` or rescanning full GeoJSON polygons on hot paths, and delete any helper functions orphaned by refactors.

---

## 4. Required Pre-PR Verification
Run the automated smoke & adversarial test suite before every push/PR:

```bash
# Standard regression gate (exits non-zero on any regression; prints [AUDIT WARN] for open perf/bug tickets)
python3 scripts/smoke-test.py

# Strict gate (also fails on open audit items — use to verify VEX-30/35/39/45 fixes)
python3 scripts/smoke-test.py --strict
```
