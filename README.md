# Flag Trainer & Geography Study Suite

Interactive single-file web app for learning all 195 national flags with spaced repetition, multiple choice, look-alike twin clusters, progressive hints, and interactive MapLibre country-pinning.

**Play Live:** https://zacquidel.github.io/Flag-Trainer/

## Features
- **5 Study Modes:** Smart Study (Spaced Repetition), Flag-to-Map Pinning, 4-Way Multiple Choice, Look-Alike Twins & Clusters, and Classic Deck Sweep.
- **Decks:** All World (195), Street View Majors (90), My Missed / Weakest Flags, and regional decks for every continent.
- **Interactive Map:** CARTO (Voyager, Dark, Positron) via MapLibre GL (with OpenFreeMap fallback) and country border highlighting on reveal.
- **Keyboard Shortcuts:** `Space`/`Enter` (Reveal / Next), `H` (Progressive Hint), `R` (Study Again), `1–4` (Multiple Choice).
- **Saved Progress & Clear History:** Streaks, accuracy, missed flags, and preferences are persisted locally in your browser; click **🗑️ Clear History** in the header anytime to reset your study stats and missed flags.

## Running Locally
Open `index.html` directly in a browser, or serve locally:

```bash
python3 -m http.server 8000
```

Then visit `http://localhost:8000`.

## Project Tracking
- **Linear Project:** [Flag Trainer (Linear)](https://linear.app/zacquidel/project/flag-trainer-29c1ec2d1f32) (team `Flag Trainer` / `VEX`).
- **GitHub ↔ Linear Workflow:** Name branches with the Linear issue ID (e.g. `vex-8-flag-map-status-and-keydown-guards`) and include `Closes VEX-8` in PR descriptions to auto-link PRs and transition issue states on merge.
