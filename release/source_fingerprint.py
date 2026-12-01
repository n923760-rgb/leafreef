#!/usr/bin/env python3
"""Deterministic source fingerprint for release identity evidence.

Algorithm ``leafreef-source-sha256/1``:

1. Walk the tree, skipping non-source directories (``.git``, caches, ``node_modules``).
2. Skip the evidence output prefix declared in ``DEFAULT_EXCLUDED_PREFIXES`` so the
   manifest that records the fingerprint never becomes part of the fingerprint
   (a self-referential identity would be circular and is rejected by the validator).
3. Reject symlinks and non-regular files (fail-closed).
4. Sort paths by their UTF-8 bytes.
5. Hash ``relpath \\0 sha256(file) \\n`` for every file, in that order.

The result is stable across machines, checkout locations and file mtimes.
It is not a git tree hash: it proves content equality of a directory tree.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path

ALGORITHM = "leafreef-source-sha256/1"

# Never hashed: build/evidence output that is derived from the tree itself.
DEFAULT_EXCLUDED_PREFIXES = ("release/evidence/",)

EXCLUDED_DIR_NAMES = frozenset(
    {
        ".git",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        "node_modules",
        ".venv",
        "venv",
    }
)


class FingerprintError(RuntimeError):
    """Raised when the tree cannot be fingerprinted unambiguously."""


def _iter_source_files(root: Path, extra_excluded_prefixes):
    prefixes = tuple(DEFAULT_EXCLUDED_PREFIXES) + tuple(extra_excluded_prefixes)
    for dirpath, dirnames, filenames in os.walk(root):
        for name in dirnames:
            if (Path(dirpath) / name).is_symlink():
                raise FingerprintError(f"directory symlink is not allowed: {name}")
        dirnames[:] = sorted(name for name in dirnames if name not in EXCLUDED_DIR_NAMES)
        for filename in sorted(filenames):
            path = Path(dirpath) / filename
            relative = path.relative_to(root).as_posix()
            if any(relative.startswith(prefix) for prefix in prefixes):
                continue
            if path.is_symlink():
                raise FingerprintError(f"symlink is not allowed in the source tree: {relative}")
            if not path.is_file():
                raise FingerprintError(f"non-regular entry in the source tree: {relative}")
            yield relative, path


def compute_fingerprint(root, extra_excluded_prefixes=(), with_files=False):
    """Return the canonical fingerprint record for ``root``."""
    root_path = Path(root).resolve()
    if not root_path.is_dir():
        raise FingerprintError(f"not a directory: {root_path}")
    digest = hashlib.sha256()
    count = 0
    files = []
    # Global ordering by UTF-8 path bytes, not per-directory traversal order.
    entries = sorted(_iter_source_files(root_path, extra_excluded_prefixes),
                     key=lambda item: item[0].encode("utf-8"))
    for relative, path in entries:
        content_hash = hashlib.sha256(path.read_bytes()).hexdigest()
        digest.update(relative.encode("utf-8") + b"\0" + content_hash.encode("ascii") + b"\n")
        count += 1
        if with_files:
            files.append({"path": relative, "sha256": content_hash, "bytes": path.stat().st_size})
    record = {
        "algorithm": ALGORITHM,
        "fileCount": count,
        "fingerprint": digest.hexdigest(),
        "excludes": list(DEFAULT_EXCLUDED_PREFIXES) + list(extra_excluded_prefixes),
        "excludedDirNames": sorted(EXCLUDED_DIR_NAMES),
    }
    if with_files:
        record["files"] = files
    return record


def main(argv=None):
    parser = argparse.ArgumentParser(description="Compute a deterministic source fingerprint.")
    parser.add_argument("root", help="directory to fingerprint")
    parser.add_argument("--exclude-prefix", action="append", default=[],
                        help="additional relative prefix to exclude (repeatable)")
    parser.add_argument("--json", action="store_true", help="print the full record as JSON")
    parser.add_argument("--files", action="store_true", help="include the per-file inventory")
    args = parser.parse_args(argv)
    try:
        record = compute_fingerprint(
            args.root, tuple(args.exclude_prefix), with_files=args.files
        )
    except FingerprintError as error:
        print(f"FAIL: {error}")
        return 1
    if args.json:
        print(json.dumps(record, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(f"algorithm: {record['algorithm']}")
        print(f"count: {record['fileCount']}")
        print(f"fingerprint: {record['fingerprint']}")
        print(f"excludes: {', '.join(record['excludes']) or '(none)'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
