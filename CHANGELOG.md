# Changelog

All notable changes to this fork are documented here.
Format based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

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
