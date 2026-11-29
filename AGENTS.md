# Agent Instructions — Flag Trainer (`zacquidel/Flag-Trainer`)

## Project Conventions
- **Official flags only:** Keep all bundled SVGs in `flags/*.svg` aligned with current official national flags (MIT-licensed `flag-icons`; see `LICENSES.md`) and keep `RAW_FLAG_NATIONS` TwinNotes accurate to those designs.
- **Commercial-safe assets:** Only add third-party assets with permissive, commercial-friendly licenses (MIT, BSD, Public Domain, CC0) and document them in `LICENSES.md`.
- **Linear ↔ GitHub workflow:** Track work in Linear (`zacquidel`, team `ZAC`, project `Flag Trainer`) using the `linear-tasks` skill. Name branches with the issue ID when available (e.g. `zac-6-...`) and include `Closes ZAC-<N>` in PR descriptions.

## Mandatory Google Drive Backup Mirror (Every Push)
Whenever you push commits to `zacquidel/Flag-Trainer` and the `gdrive` plugin is connected, **automatically mirror the pushed changes to the `Flag Trainer/` Google Drive backup folder** (`1mbmHuOQPZWaS_jpfywp30QSYBFPd6ehW`) without waiting to be reminded:

```bash
# Fast sync for files changed in the latest commit(s)
python3 scripts/sync-gdrive.py --changed

# Or sync everything changed since main
python3 scripts/sync-gdrive.py --since origin/main

# Full verification mirror (skips unchanged files by size)
python3 scripts/sync-gdrive.py --full
```

- Always update existing Drive files in-place (`gdrive mutate update`) so file IDs, share links (including `index.html` `1Dic7L4VJHKwIEde4-WiaPkdFr4iaEaIm`), and revision history are preserved.
- Never delete files in Google Drive automatically without explicit user approval.
