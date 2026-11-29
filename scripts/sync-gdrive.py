#!/usr/bin/env python3
"""
Idempotent GitHub -> Google Drive backup mirror for zacquidel/Flag-Trainer.

Mirrors git-tracked files from this repository into the Flag Trainer/ Google Drive
folder (ID: 1mbmHuOQPZWaS_jpfywp30QSYBFPd6ehW), updating existing files in-place
to preserve Drive file IDs, share links, and revision history.

Usage:
  python3 scripts/sync-gdrive.py --changed            # Sync files changed in the latest commit (fast, ~1-2s)
  python3 scripts/sync-gdrive.py --since origin/main  # Sync files changed since a git ref
  python3 scripts/sync-gdrive.py --full               # Full recursive mirror of all git-tracked files
  python3 scripts/sync-gdrive.py --full --dry-run     # Preview without mutating Drive
  python3 scripts/sync-gdrive.py path1 path2          # Sync specific repo-relative files
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

DEFAULT_FOLDER_ID = "1mbmHuOQPZWaS_jpfywp30QSYBFPd6ehW"
FOLDER_MIME = "application/vnd.google-apps.folder"


def run_cmd(cmd, cwd=None, retries=1):
    for attempt in range(retries):
        proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
        if proc.returncode == 0:
            return proc.stdout.strip()
        err = proc.stderr.strip() or proc.stdout.strip()
        transient = any(k in err.lower() for k in ("429", "ratelimit", "500", "502", "503", "timeout"))
        if attempt < retries - 1 and transient:
            time.sleep(1.5 * (attempt + 1))
            continue
        raise RuntimeError(f"Command failed ({' '.join(cmd)}): {err}")


def get_repo_root():
    return run_cmd(["git", "rev-parse", "--show-toplevel"])


def list_drive_folder(folder_id):
    out = run_cmd(["gdrive", "readonly", "ls", folder_id, "--json"], retries=4)
    items = json.loads(out) if out else []
    return {item["name"]: item for item in items}


def ensure_drive_folder(parent_id, name, folder_cache, dry_run=False):
    key = (parent_id, name)
    if key in folder_cache:
        return folder_cache[key]

    existing = list_drive_folder(parent_id)
    if name in existing and existing[name].get("mimeType") == FOLDER_MIME:
        folder_cache[key] = existing[name]["id"]
        return existing[name]["id"]

    if dry_run:
        placeholder = f"DRY_RUN_FOLDER:{parent_id}/{name}"
        folder_cache[key] = placeholder
        print(f"[dry-run] mkdir {name} in {parent_id}")
        return placeholder

    run_cmd(["gdrive", "mutate", "mkdir", name, "--parent", parent_id], retries=4)
    refreshed = list_drive_folder(parent_id)
    folder_id = refreshed[name]["id"]
    folder_cache[key] = folder_id
    print(f"Created Drive folder: {name}")
    return folder_id


def resolve_files(repo_root, args):
    if args.files:
        rel_paths = [os.path.relpath(os.path.abspath(os.path.join(repo_root, f)), repo_root) for f in args.files]
    elif args.full:
        out = run_cmd(["git", "ls-files"], cwd=repo_root)
        rel_paths = [p for p in out.splitlines() if p.strip()]
    elif args.since:
        out = run_cmd(["git", "diff", "--name-only", "--diff-filter=ACMR", f"{args.since}..HEAD"], cwd=repo_root)
        rel_paths = [p for p in out.splitlines() if p.strip()]
    else:
        # Default / --changed: files added or modified in HEAD commit
        try:
            out = run_cmd(["git", "diff", "--name-only", "--diff-filter=ACMR", "HEAD~1..HEAD"], cwd=repo_root)
            rel_paths = [p for p in out.splitlines() if p.strip()]
        except RuntimeError:
            out = run_cmd(["git", "ls-files"], cwd=repo_root)
            rel_paths = [p for p in out.splitlines() if p.strip()]

    return sorted({p.replace("\\", "/") for p in rel_paths if os.path.isfile(os.path.join(repo_root, p))})


def main():
    parser = argparse.ArgumentParser(description="Mirror Flag-Trainer repo files to Google Drive.")
    parser.add_argument("files", nargs="*", help="Optional specific repo-relative paths to sync.")
    parser.add_argument("--folder-id", default=DEFAULT_FOLDER_ID, help="Target Google Drive root folder ID.")
    parser.add_argument("--changed", action="store_true", help="Sync only files added/modified in HEAD commit (default).")
    parser.add_argument("--since", help="Sync files added/modified since a git ref (e.g. origin/main).")
    parser.add_argument("--full", action="store_true", help="Sync all git-tracked files (skips unchanged files by size).")
    parser.add_argument("--force", action="store_true", help="Force update even if remote file size matches.")
    parser.add_argument("--workers", type=int, default=6, help="Concurrent upload workers (default: 6).")
    parser.add_argument("--dry-run", action="store_true", help="Preview actions without mutating Google Drive.")
    args = parser.parse_args()

    if not shutil.which("gdrive"):
        print("gdrive CLI not found on PATH; skipping Google Drive sync.", file=sys.stderr)
        return 1

    # Verify gdrive auth quickly (gdrive prints auth status to stderr)
    auth_proc = subprocess.run(["gdrive", "auth", "status"], capture_output=True, text=True)
    auth_out = (auth_proc.stdout or "") + "\n" + (auth_proc.stderr or "")
    if auth_proc.returncode != 0 or "logged in" not in auth_out.lower():
        print("gdrive is not authenticated; skipping Google Drive sync.", file=sys.stderr)
        return 1

    repo_root = get_repo_root()
    rel_paths = resolve_files(repo_root, args)
    if not rel_paths:
        print("No files to sync.")
        return 0

    # Group files by parent directory
    by_dir = {}
    for rel in rel_paths:
        d = os.path.dirname(rel)
        by_dir.setdefault(d, []).append(rel)

    folder_cache = {}
    dir_to_id = {"": args.folder_id}

    # Ensure all needed folders exist first (top-down)
    for d in sorted(by_dir.keys()):
        if not d:
            continue
        parts = d.split("/")
        cur_parent = args.folder_id
        acc = []
        for part in parts:
            acc.append(part)
            joined = "/".join(acc)
            if joined in dir_to_id:
                cur_parent = dir_to_id[joined]
            else:
                cur_parent = ensure_drive_folder(cur_parent, part, folder_cache, dry_run=args.dry_run)
                dir_to_id[joined] = cur_parent

    # Fetch remote listings per touched directory
    dir_listings = {}
    for d, fid in dir_to_id.items():
        if d in by_dir:
            dir_listings[d] = {} if fid.startswith("DRY_RUN_FOLDER:") else list_drive_folder(fid)

    # Skip same-size files during --full (unless --force); always update during --changed / --since / explicit files
    skip_same_size = args.full and not args.force

    def sync_one(rel_path):
        d = os.path.dirname(rel_path)
        name = os.path.basename(rel_path)
        parent_id = dir_to_id[d]
        existing_map = dir_listings[d]
        local_path = os.path.join(repo_root, rel_path)
        local_size = os.path.getsize(local_path)

        if name in existing_map:
            if skip_same_size and str(existing_map[name].get("size", "")) == str(local_size):
                return ("skipped", rel_path)
            if args.dry_run:
                return ("would-update", rel_path)
            run_cmd(["gdrive", "mutate", "update", existing_map[name]["id"], local_path], retries=4)
            return ("updated", rel_path)
        else:
            if args.dry_run:
                return ("would-upload", rel_path)
            run_cmd(["gdrive", "mutate", "upload", local_path, "--parent", parent_id], retries=4)
            return ("uploaded", rel_path)

    counts = {"uploaded": 0, "updated": 0, "skipped": 0, "would-upload": 0, "would-update": 0}
    failures = []

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = {pool.submit(sync_one, rp): rp for rp in rel_paths}
        for fut in as_completed(futs):
            rp = futs[fut]
            try:
                status, _ = fut.result()
                counts[status] = counts.get(status, 0) + 1
                if status != "skipped":
                    print(f"  [{status}] {rp}")
            except Exception as e:
                failures.append((rp, str(e)))

    summary = ", ".join(f"{k}: {v}" for k, v in counts.items() if v > 0) or "no changes"
    print(f"Google Drive sync complete ({len(rel_paths)} checked) -> {summary} | failed: {len(failures)}")
    if failures:
        for rp, err in failures[:10]:
            print(f"  ERROR {rp}: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
