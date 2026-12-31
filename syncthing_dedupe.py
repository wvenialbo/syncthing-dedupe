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

Changelog
=========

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
from collections import defaultdict
from pathlib import Path

MIN_FILE_SIZE_TO_DELETE = 1
STVERSIONS_DIRNAME = ".stversions"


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


def dedupe(folder: Path) -> int:
    """
    Run deduplication. Returns an exit code:
      0 = success (with or without deleted files)
      1 = error (missing .stversions, etc.)
    """
    stversions = folder / STVERSIONS_DIRNAME
    if not stversions.is_dir():
        print(f'Folder "{stversions}" not found!')
        print("Check that Syncthing file versioning is enabled on this device.")
        return 1

    # Sizes of all "living" files (excluding .stversions)
    sizes_to_files: dict[int, set[Path]] = defaultdict(set)
    for fpath, size in walk_paths(folder, skip_stversions=True):
        if size >= MIN_FILE_SIZE_TO_DELETE:
            sizes_to_files[size].add(fpath)

    # Find candidates to delete in .stversions
    files_to_delete: list[tuple[Path, int, Path]] = []
    bytes_to_delete = 0

    for fpath, size in walk_paths(stversions):
        if size < MIN_FILE_SIZE_TO_DELETE:
            continue
        files = sizes_to_files.get(size)
        if not files or len(files) != 1:
            # No size match, or ambiguous match (several living files of
            # the same size): we cannot tell which is the original, so
            # we leave the .stversions file alone.
            continue
        (match,) = files  # unpacking: fails if len != 1, but we checked
        if hash_file(fpath) == hash_file(match):
            files_to_delete.append((fpath, size, match))
            bytes_to_delete += size

    if not files_to_delete:
        print("No duplicate files to delete!")
        return 0

    files_to_delete.sort()
    print("Duplicate files to delete:")
    prefix_length = len(str(folder)) + 1
    for fpath, size, match in files_to_delete:
        print(f"{size:12d} bytes: {str(fpath)[prefix_length:]} "
              f"(={str(match)[prefix_length:]})")

    prompt = (f"Delete {len(files_to_delete)} files totaling "
              f"{bytes_to_delete} bytes? [y/n]: ")
    if input(prompt).strip().lower() in ("y", "yes"):
        for fpath, _size, _match in files_to_delete:
            fpath.unlink()
    print("Done.")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(
        description="Purge .stversions of duplicate files in Syncthing."
    )
    p.add_argument("folder", help="Syncthing sync folder")
    args = p.parse_args()

    folder = Path(args.folder).expanduser().resolve()
    if not folder.is_dir():
        print(f'Folder "{folder}" does not exist or is not a directory!')
        return 1
    return dedupe(folder)


if __name__ == "__main__":
    sys.exit(main())