# Changelog

All notable changes to this fork are documented here.
Format based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [v2.2.0] — 2027-01-01

### Added
- Report ambiguous duplicates: when the hash of a `.stversions` file
  matches two or more living files, the `.stversions` file is spared
  (as before), but the matching living files are now listed so the
  user can decide whether to clean them up manually.
- `--verbose` now also reports ambiguous matches during hashing
  (`[?] ambiguous: ...`).
- `--dry-run` now also reports how many ambiguous files would be
  spared.

## [v2.1.1] — 2027-01-01

### Fixed
- When multiple living files share the same size as an `.stversions`
  file, the script now hashes all of them and deletes the `.stversions`
  file if the hash matches **exactly one** living file. Previously, the
  script skipped the file without hashing whenever more than one living
  file had the same size, even if only one of them actually matched by
  hash. This was a discrepancy between the documented behavior (README)
  and the implementation, inherited from the original script.

## [v2.1.0] — 2026-12-31

### Added
- `--dry-run` / `-n`: simulate without deleting anything.
- `--verbose` / `-v`: list each duplicate detected during hashing.
- Progress bar with ETA during the hashing phase (TTY only; does not
  pollute pipes or logs).
- Explicit phase separation: sizes of living files, candidates from
  `.stversions` filtered by size/ambiguity, hashing with progress,
  listing + confirmation + delete.
- Tolerate `FileNotFoundError` during hashing.
- Permissive confirmation prompt (`y` / `Y` / `yes` / `YES`).

### Changed
- Main loop restructured to separate phases (better ETA, clearer output).

## [v2.0.0] — 2026-12-31

### Added
- Rewrite for Python 3.13: `pathlib.Path`, `hashlib.file_digest`,
  `argparse`, type hints, f-strings.
- `main()` returns `int`; `sys.exit(main())` centralizes exit code.
- `stat(follow_symlinks=False)` to avoid counting symlinks as files.

### Fixed
- `skip_stversions` no longer matches substrings (`Path.parts`),
  avoiding skipping folders like `foo.stversions`.
- Tolerate `FileNotFoundError` in `walk`/`stat` when Syncthing moves
  or deletes files concurrently.
- `(match,) = files` instead of `next(iter(files))`.
- `fpath.unlink()` instead of `os.remove()`.

### Removed
- `@lru_cache` from `hash_file`: each file is hashed at most twice and
  the cache could go stale if the file changed between phases.

## [v1.0.0] — pre-fork

- Original version this fork is based on. No changelog available.
  See credits in README.
