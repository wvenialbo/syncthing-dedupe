#!/usr/bin/env python3
"""
syncthing-dedupe — purge .stversions of files that still exist in the
Syncthing folder.

When you move or rename files in a versioned Syncthing folder, they get
copied to .stversions (Syncthing sees renames as delete + create).
This script removes from .stversions the files whose content (size +
SHA-256) matches a single "living" file in the folder.

Usage:
    python syncthing_dedupe.py /path/to/sync/folder
    python syncthing_dedupe.py /path/to/sync/folder --dry-run
    python syncthing_dedupe.py /path/to/sync/folder -v

Changelog
=========

v2.2.0 — 2027-01-01
    - Add reporting of ambiguous duplicates: when the hash of a
      .stversions file matches two or more living files, the
      .stversions file is spared (as before), but the living files
      are now listed so the user can decide whether to clean them up
      manually.
    - --verbose now also reports ambiguous matches during hashing
      ("[?] ambiguous: ...").
    - --dry-run now also reports how many ambiguous files would be
      spared.

v2.1.1 — 2027-01-01
    - Fix: when multiple living files share the same size as a
      .stversions file, hash all of them and delete the .stversions
      file if the hash matches exactly one living file. Previously,
      the file was spared without hashing whenever more than one
      living file had the same size, even if only one of them
      actually matched by hash. This was a discrepancy between the
      documented behavior (README) and the implementation, inherited
      from the original script.

v2.1.0 — 2026-12-31
    - Add --dry-run / -n: simulate without deleting anything.
    - Add --verbose / -v: list each duplicate detected during hashing.
    - Add progress bar with ETA during the hashing phase (TTY only;
      does not pollute pipes or logs).
    - Explicit phase separation: (1) sizes of living files,
      (2) candidates from .stversions filtered by size/ambiguity,
      (3) hashing with progress, (4) listing + confirmation + delete.
    - Tolerate FileNotFoundError during hashing as well.
    - Permissive confirmation prompt (y / Y / yes / YES).

v2.0.0 — 2026-12-31
    - Rewrite for Python 3.13: pathlib.Path, hashlib.file_digest,
      argparse, type hints, f-strings.
    - Fix: skip_stversions no longer matches substrings (uses
      Path.parts) — avoids skipping folders like "foo.stversions".
    - Fix: tolerate FileNotFoundError in walk/stat if Syncthing
      moves/deletes files concurrently.
    - stat(follow_symlinks=False) to avoid counting symlinks as files.
    - main() returns int; sys.exit(main()) centralizes exit code.
    - dedupe() no longer calls sys.exit() directly.
    - (match,) = files instead of next(iter(files)).
    - fpath.unlink() instead of os.remove().
    - Drop @lru_cache from hash_file: each file is hashed at most twice
      and the cache could go stale if the file changed between phases.

v1.0.0 — pre-fork
    - Original version this fork is based on. No changelog available;
      kept here only as a reference point.

Credits
=======

This fork is based on syncthing-dedupe by Art Chaidarun:
    https://github.com/artnc/syncthing-dedupe

The original design (deduplication strategy, walk_paths, hash_file,
dedupe structure) is theirs. Changes since v2.0.0 are the
responsibility of this fork. The original project's changelog is not
available, so v1.0.0 is documented only as a starting point.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
import time
from collections import defaultdict
from pathlib import Path

MIN_FILE_SIZE_TO_DELETE = 1
STVERSIONS_DIRNAME = ".stversions"


# ---------------------------------------------------------------------------
# Presentation helpers (progress + ETA)
# ---------------------------------------------------------------------------

def fmt_time(seg: float) -> str:
    """Format a number of seconds as 'XhYYmZZs', 'YmZZs' or 'Zs'."""
    seg = int(seg)
    h, r = divmod(seg, 3600)
    m, s = divmod(r, 60)
    if h:
        return f"{h}h{m:02d}m{s:02d}s"
    if m:
        return f"{m}m{s:02d}s"
    return f"{s}s"


def is_tty() -> bool:
    """Return True if stdout is an interactive terminal (allows '\\r')."""
    return sys.stdout.isatty()


def draw_progress(actual: int, total: int, start: float, width: int = 30) -> None:
    """
    Draw/update a single-line progress bar with:
      - completion percentage
      - elapsed time
      - estimated time of arrival (linear extrapolation from start)

    Only writes if stdout is a TTY; if redirected to a file, does nothing.
    """
    if not is_tty():
        return
    elapsed = time.time() - start
    fraction = actual / total if total else 1.0
    eta = (elapsed / actual) * (total - actual) if actual > 0 else 0.0
    filled = int(width * fraction)
    bar = "█" * filled + "░" * (width - filled)
    sys.stdout.write(
        f"\r[{bar}] {actual:>4}/{total} ({fraction*100:5.1f}%) "
        f"| elapsed: {fmt_time(elapsed)} | ETA: {fmt_time(eta)} "
    )
    sys.stdout.flush()


def clear_line() -> None:
    """Overwrite the current line with spaces to erase the progress bar."""
    if is_tty():
        sys.stdout.write("\r" + " " * 100 + "\r")
        sys.stdout.flush()


# ---------------------------------------------------------------------------
# Scanning and hashing
# ---------------------------------------------------------------------------

def walk_paths(top: Path, skip_stversions: bool = False):
    """
    Yield (path, size) for every regular file under `top`.

    If skip_stversions is True, skip any path containing a component
    named exactly '.stversions' (not a substring match).
    """
    for root, _dirs, fnames in top.walk():
        if skip_stversions and STVERSIONS_DIRNAME in root.parts:
            continue
        for fname in fnames:
            fpath = root / fname
            try:
                # follow_symlinks=False avoids counting symlinks as files
                size = fpath.stat(follow_symlinks=False).st_size
            except FileNotFoundError:
                # The file disappeared between walk and stat (Syncthing
                # may be syncing concurrently). Skip it.
                continue
            yield fpath, size


def hash_file(path: Path) -> bytes:
    """
    Return the SHA-256 digest of the file at `path`.

    Uses hashlib.file_digest (3.11+), which reads in blocks efficiently
    without a manual loop.
    """
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").digest()


# ---------------------------------------------------------------------------
# Deduplication
# ---------------------------------------------------------------------------

def dedupe(folder: Path, dry_run: bool, verbose: bool) -> int:
    """
    Run deduplication. Returns an exit code:
      0 = success (with or without deleted files)
      1 = error (missing .stversions, etc.)

    Args:
        folder:  Syncthing sync folder.
        dry_run: If True, do not delete anything; only report.
        verbose: If True, print each duplicate and ambiguous match during hashing.
    """
    stversions = folder / STVERSIONS_DIRNAME
    if not stversions.is_dir():
        print(f'Folder "{stversions}" not found!')
        print("Check that Syncthing file versioning is enabled on this device.")
        return 1

    # 1) Sizes of all "living" files (excluding .stversions)
    sizes_to_files: dict[int, set[Path]] = defaultdict(set)
    for fpath, size in walk_paths(folder, skip_stversions=True):
        if size >= MIN_FILE_SIZE_TO_DELETE:
            sizes_to_files[size].add(fpath)

    # 2) Candidates in .stversions: filter by size first (cheap).
    #    If there is at least one living file of the same size, hash
    #    and compare. Delete if the hash matches exactly one living
    #    file (unambiguous duplicate). Spare and report if it matches
    #    two or more (ambiguous: several living files with the same
    #    content; the user may want to clean them up manually).
    candidates: list[tuple[Path, int, list[Path]]] = []
    for fpath, size in walk_paths(stversions):
        if size < MIN_FILE_SIZE_TO_DELETE:
            continue
        files = sizes_to_files.get(size)
        if not files:
            continue
        candidates.append((fpath, size, list(files)))

    total = len(candidates)
    if total == 0:
        print("No duplicate files to delete!")
        return 0

    # 3) Hashing phase: this is where time is spent, so show progress + ETA.
    start = time.time()
    files_to_delete: list[tuple[Path, int, Path]] = []
    ambiguous: list[tuple[Path, int, list[Path]]] = []
    bytes_to_delete = 0

    for i, (fpath, size, living_files) in enumerate(candidates, start=1):
        try:
            h_stv = hash_file(fpath)
            matches = [f for f in living_files if hash_file(f) == h_stv]
            if len(matches) == 1:
                files_to_delete.append((fpath, size, matches[0]))
                bytes_to_delete += size
                if verbose:
                    clear_line()
                    print(f"[✓] duplicate: {fpath} (={matches[0]})")
            elif len(matches) > 1:
                ambiguous.append((fpath, size, matches))
                if verbose:
                    clear_line()
                    print(f"[?] ambiguous: {fpath} matches {len(matches)} living files")
                    for m in matches:
                        print(f"      {m}")
            # len(matches) == 0: no duplicate, spare
        except FileNotFoundError:
            # File disappeared during hashing (Syncthing running concurrently).
            if verbose:
                clear_line()
                print(f"[!] disappeared during hashing: {fpath}")
        draw_progress(i, total, start)

    draw_progress(total, total, start)
    if is_tty():
        sys.stdout.write("\n")

    # 4) Result
    if not files_to_delete and not ambiguous:
        print("No duplicate files to delete!")
        return 0

    prefix_length = len(str(folder)) + 1

    if files_to_delete:
        files_to_delete.sort()
        print("Duplicate files to delete:")
        for fpath, size, match in files_to_delete:
            print(f"{size:12d} bytes: {str(fpath)[prefix_length:]} "
                  f"(={str(match)[prefix_length:]})")

    if ambiguous:
        print("\nAmbiguous duplicates (hash matches 2+ living files; "
              ".stversions file spared):")
        for fpath, size, matches in ambiguous:
            print(f"{size:12d} bytes: {str(fpath)[prefix_length:]}")
            for m in matches:
                print(f"    matches: {str(m)[prefix_length:]}")

    if dry_run:
        print(f"\nDRY-RUN: would delete {len(files_to_delete)} files "
              f"({bytes_to_delete} bytes). Nothing was modified.")
        if ambiguous:
            print(f"DRY-RUN: {len(ambiguous)} ambiguous files would be "
                  f"spared (reported above).")
        return 0

    if files_to_delete:
        prompt = (f"Delete {len(files_to_delete)} files totaling "
                  f"{bytes_to_delete} bytes? [y/n]: ")
        if input(prompt).strip().lower() in ("y", "yes"):
            for fpath, _size, _match in files_to_delete:
                fpath.unlink()
        print("Done.")
    else:
        print("No duplicate files to delete (only ambiguous files, "
              "reported above).")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(
        description="Purge .stversions of duplicate files in Syncthing."
    )
    p.add_argument("folder", help="Syncthing sync folder")
    p.add_argument("-n", "--dry-run", action="store_true",
                   help="Simulate without deleting anything")
    p.add_argument("-v", "--verbose", action="store_true",
                   help="List each duplicate and ambiguous match during hashing")
    args = p.parse_args()

    folder = Path(args.folder).expanduser().resolve()
    if not folder.is_dir():
        print(f'Folder "{folder}" does not exist or is not a directory!')
        return 1
    return dedupe(folder, args.dry_run, args.verbose)


if __name__ == "__main__":
    sys.exit(main())