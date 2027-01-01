# syncthing-dedupe

When you move or otherwise rename files in a versioned Syncthing folder, they get copied to `.stversions`. That's because Syncthing [sees renames](https://forum.syncthing.net/t/why-does-rename-move-put-file-s-in-stversions-dir/2757) as separate delete and create operations.

syncthing-dedupe is a quick and dirty script for purging `.stversions` of all files that actually still exist in the Syncthing folder.

> **This fork** modernizes the original script for Python 3.13, fixes a few edge cases, and adds `--dry-run`, `--verbose`, a progress bar with ETA, and reporting of ambiguous duplicates. See [Changelog](#changelog) and [Credits](#credits).

## Requirements

- Python **3.12+** (uses `pathlib.Path.walk()` and `hashlib.file_digest()`).
  Tested on Python 3.13.
- No external dependencies: stdlib only.

## Usage

```shell
$ python syncthing_dedupe.py /path/to/sync/folder
```

or, if the executable bit is preserved:

```shell
$ ./syncthing_dedupe.py /path/to/sync/folder
```

Options:

| Flag              | Description                                                      |
| ----------------- | ---------------------------------------------------------------- |
| `-n`, `--dry-run` | Simulate: show what would be deleted without deleting anything.  |
| `-v`, `--verbose` | List each duplicate and ambiguous match detected during hashing. |

Examples:

```shell
# Simulate (recommended before deleting)
$ python syncthing_dedupe.py /storage/emulated/0/Sync --dry-run

# Real run with interactive confirmation
$ python syncthing_dedupe.py /storage/emulated/0/Sync

# Real run + list each duplicate and ambiguous match
$ python syncthing_dedupe.py /storage/emulated/0/Sync -v
```

The progress bar is only drawn when `stdout` is a terminal (TTY). When `stdout` is redirected to a file or a pipe, the script prints only the summary, so log files stay clean:

```shell
# Redirect to a log file (no progress bar, summary only)
$ python syncthing_dedupe.py /storage/emulated/0/Sync > dedupe.log 2>&1
```

You will be asked for confirmation before deleting files (unless `--dry-run` is used).

Ambiguous duplicates (hash matches 2+ living files) are spared and reported with their matching living files, so you can review them manually. Use `-v` to see them during hashing as well.

## Deduplication strategy

File equivalence is based on byte size and SHA-256 checksum.

For each file in `.stversions` (with size ≥ 1 byte):

1. Look for "living" files (outside `.stversions`) with the same size. If there are none, the `.stversions` file is spared (it is the only copy).
2. Otherwise, hash the `.stversions` file and compare it against all living files of the same size.
3. If the hash matches **exactly one** living file, the `.stversions` file is deleted (it is a redundant duplicate of that living file).
4. If the hash matches **two or more** living files, it is impossible to determine which (if any) of the living files is the true original. In that case, the `.stversions` file is spared, **and the matching living files are reported** so you can decide whether to clean them up manually (two living copies of the same content may be a mistake on your side, and this report helps you spot it).
5. If the hash matches **none** of the living files, the `.stversions` file is spared (it is not a duplicate; the living file may have changed since the version was saved).

Files with size 0 are also spared.

## Changelog

See [`CHANGELOG.md`](CHANGELOG.md). Summary:

- **v2.2.0** — Report ambiguous duplicates (hash matches 2+ living files) with their matching living files; `--verbose` and `--dry-run` report ambiguous matches.
- **v2.1.1** — Fix deduplication when multiple living files share the same size (hash all of them; delete if the hash matches exactly one).
- **v2.1.0** — `--dry-run`, `--verbose`, progress bar with ETA, explicit phase separation.
- **v2.0.0** — Python 3.13 rewrite, fixes for `skip_stversions` and concurrent file changes, `argparse`, type hints.
- **v1.0.0** — Original version (pre-fork), no changelog available.

## Credits

This fork is based on **syncthing-dedupe**:

- Original repository: https://github.com/artnc/syncthing-dedupe
- Original author: Art Chaidarun

The original design (deduplication strategy, `walk_paths`, `hash_file`, `dedupe` structure) is theirs. Changes since v2.0.0 are the responsibility of this fork.

## License

No license was included in the original repository. This fork inherits that situation: **do not redistribute publicly without permission from the original author**. If you are the original author and want to add a license, please open an issue or a pull request.

See also: [issue #1](https://github.com/artnc/syncthing-dedupe/issues/1) in the original repository (license question + offer to send a PR).
