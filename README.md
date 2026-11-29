# Flag Trainer & Geography Study Suite

Interactive single-file web app for learning all 195 national flags with spaced repetition, multiple choice, look-alike twin clusters, progressive hints, and interactive MapLibre country-pinning.

## Features
- **5 Study Modes:** Smart Study (Spaced Repetition), Flag-to-Map Pinning, 4-Way Multiple Choice, Look-Alike Twins & Clusters, and Classic Deck Sweep.
- **Decks:** All World (195), Street View Majors (90), My Missed / Weakest Flags, and regional decks for every continent.
- **Interactive Map:** OpenFreeMap (Liberty, Dark, Positron) via MapLibre GL with country border highlighting on reveal.
- **Keyboard Shortcuts:** `Space`/`Enter` (Reveal / Next), `H` (Progressive Hint), `R` (Study Again), `1–4` (Multiple Choice).
- **In-App Linear Task Tracker:** Click **Linear Tasks** in the header to report bugs, create issues with auto-attached study context, and update issue statuses directly in Linear.
- **Commercial-Safe Local Assets:** All 195 official flag SVGs (`flags/*.svg`, MIT `flag-icons` v7.6.0, SVGO-optimized) and 195 country border polygons (`countries.geo.json`, Public Domain Natural Earth) are bundled locally—see [LICENSES.md](LICENSES.md).

## Running Locally
Open `index.html` directly in a browser, or serve locally:

```bash
python3 -m http.server 8000
```

Then visit `http://localhost:8000`.

## Linear Integration
- **Project:** [Flag Trainer (Linear)](https://linear.app/zacquidel/project/flag-trainer-29c1ec2d1f32) (workspace `zacquidel`, team `ZAC`).
- **In-App Reporter:** Click **Linear Tasks → ⚙ Settings** and enter your Linear Personal API Key. The key is stored **only in your browser's `localStorage`** and sent directly to `api.linear.app`—never committed to this repository.
- **GitHub ↔ Linear Workflow:** Name branches with the Linear issue ID (e.g. `zac-6-border-cdn-fallback`) and include `Closes ZAC-6` in PR descriptions to auto-link PRs and transition issue states on merge.
