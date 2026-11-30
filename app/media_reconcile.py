"""Bounded reconciliation of media files whose database reference is uncertain.

An upload whose PostgreSQL COMMIT acknowledgement was lost keeps its published
file on purpose: an orphan can be reconciled, while a database row pointing at a
deleted file cannot be repaired. This module is strictly report-only: it returns
candidate names and never deletes, renames or quarantines anything. It is narrow
— generated names only, inside the media root, older than a grace period, never a
referenced name, never a symlink, and bounded by lazy directory iteration.
"""
import os
import re
import time

from . import media_paths

MAX_SCAN = 10000
# A generated media reference may be a bare path (products.image) or be embedded
# in a JSON banner document, so match anywhere in the value.
_MEDIA_REFERENCE = re.compile(r'/media/([a-f0-9]{32}\.webp)')


def referenced_names(values):
    """Return generated media names referenced anywhere in any value.

    Values may be a plain ``/media/<name>`` path or a JSON document containing
    such paths (banner items), so every occurrence is extracted.
    """
    names = set()
    for value in values:
        if not isinstance(value, str):
            continue
        names.update(_MEDIA_REFERENCE.findall(value))
    return names


def find_orphans(directory, referenced, *, older_than_seconds, now=None,
                 limit=200, max_scan=MAX_SCAN):
    """Return at most ``limit`` unreferenced generated media names older than the grace period.

    Scans at most ``max_scan`` entries, skips symlinks and non-regular files, and
    never reads file contents. Raises ``MediaPathError`` if the root is unsafe.
    """
    if older_than_seconds < 0:
        raise ValueError('grace period must be non-negative')
    if limit < 1 or max_scan < 1:
        raise ValueError('bounds must be positive')
    moment = time.time() if now is None else now
    orphans = []
    scanned = 0
    with media_paths.media_root(directory) as dir_fd:
        # scandir is a lazy iterator, so a large directory is never materialized;
        # max_scan bounds how many entries are inspected.
        with os.scandir(dir_fd) as entries:
            for entry in entries:
                scanned += 1
                if scanned > max_scan or len(orphans) >= limit:
                    break
                name = entry.name
                if not media_paths.FILENAME_RE.match(name) or name in referenced:
                    continue
                try:
                    if not entry.is_file(follow_symlinks=False):
                        continue
                    info = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                if moment - info.st_mtime < older_than_seconds:
                    continue
                orphans.append(name)
    return orphans
