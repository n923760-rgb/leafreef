#!/usr/bin/env python3
"""Behavioral retention and reconciliation tests (LEAFREEF-SECURITY-005-R3).

Standard-library only. Proves that a published media file survives an ambiguous
database outcome, is still removed on a confirmed failure, and that reconciliation
touches only unreferenced, expired, generated regular files. No exploit and no
network.
"""
import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import database, media_paths, media_reconcile  # noqa: E402

NAME = "a" * 32 + ".webp"
OTHER = "b" * 32 + ".webp"


def root(tmp_path):
    directory = tmp_path / "media"
    directory.mkdir()
    return directory


def test_unknown_outcome_predicate_is_narrow():
    assert database.commit_outcome_is_unknown(database.TransactionOutcomeUnknown("x")) is True
    assert database.commit_outcome_is_unknown(RuntimeError("x")) is False
    assert database.commit_outcome_is_unknown(OSError("x")) is False


def test_published_file_is_retained_on_unknown_commit_outcome(tmp_path):
    directory = root(tmp_path)
    with pytest.raises(database.TransactionOutcomeUnknown):
        with media_paths.staged_write(
            directory, NAME, lambda handle: handle.write(b"webp"),
            retain=database.commit_outcome_is_unknown,
        ):
            raise database.TransactionOutcomeUnknown("simulated lost acknowledgement")
    assert (directory / NAME).read_bytes() == b"webp"


def test_published_file_is_removed_on_confirmed_failure(tmp_path):
    directory = root(tmp_path)
    with pytest.raises(RuntimeError):
        with media_paths.staged_write(
            directory, NAME, lambda handle: handle.write(b"webp"),
            retain=database.commit_outcome_is_unknown,
        ):
            raise RuntimeError("confirmed rollback")
    assert not (directory / NAME).exists()


def test_published_file_is_kept_on_success(tmp_path):
    directory = root(tmp_path)
    with media_paths.staged_write(
        directory, NAME, lambda handle: handle.write(b"webp"),
        retain=database.commit_outcome_is_unknown,
    ):
        pass
    assert (directory / NAME).read_bytes() == b"webp"


def test_staged_write_without_retain_still_cleans_up(tmp_path):
    directory = root(tmp_path)
    with pytest.raises(RuntimeError):
        with media_paths.staged_write(directory, NAME, lambda handle: handle.write(b"webp")):
            raise RuntimeError("failure")
    assert not (directory / NAME).exists()


def test_referenced_names_extracts_generated_names_anywhere(tmp_path):
    json_document = '{"items":[{"image":"/media/' + OTHER + '"}]}'
    names = media_reconcile.referenced_names([
        "/media/" + NAME,
        "/media/" + OTHER + "?v=1",
        json_document,
        "/media/not-a-generated-name.webp",
        "/media/" + "c" * 32 + ".webp#fragment",
        None,
        12,
        "",
    ])
    assert names == {NAME, OTHER, "c" * 32 + ".webp"}
    # A JSON banner document must protect its embedded reference from reconciliation.
    directory = root(tmp_path)
    (directory / OTHER).write_bytes(b"banner")
    assert media_reconcile.find_orphans(directory, names, older_than_seconds=0) == []


def test_find_orphans_respects_references_and_grace(tmp_path):
    directory = root(tmp_path)
    (directory / NAME).write_bytes(b"referenced")
    (directory / OTHER).write_bytes(b"orphan")
    _age(directory / OTHER, 10_000)
    now = time.time()
    orphans = media_reconcile.find_orphans(
        directory, {NAME}, older_than_seconds=1000, now=now,
    )
    assert orphans == [OTHER]
    # A file within the grace period is not an orphan yet.
    assert media_reconcile.find_orphans(directory, {NAME}, older_than_seconds=10**9, now=now) == []


def test_find_orphans_is_bounded(tmp_path):
    directory = root(tmp_path)
    for index in range(5):
        name = f"{index:032x}.webp"
        (directory / name).write_bytes(b"x")
        _age(directory / name, 10_000)
    now = time.time()
    assert len(media_reconcile.find_orphans(directory, set(), older_than_seconds=1, now=now, limit=2)) == 2
    # max_scan caps the number of inspected entries, so it also caps the result.
    assert len(media_reconcile.find_orphans(directory, set(), older_than_seconds=1, now=now, limit=5, max_scan=3)) <= 3


def test_find_orphans_skips_symlinks_and_non_generated_names(tmp_path):
    directory = root(tmp_path)
    outside = tmp_path / "outside.txt"
    outside.write_text("keep", encoding="utf-8")
    (directory / NAME).symlink_to(outside)
    (directory / "notes.txt").write_text("x", encoding="utf-8")
    os.mkfifo(directory / OTHER)
    assert media_reconcile.find_orphans(directory, set(), older_than_seconds=0) == []
    assert outside.read_text(encoding="utf-8") == "keep"


def test_find_orphans_rejects_negative_grace(tmp_path):
    with pytest.raises(ValueError):
        media_reconcile.find_orphans(root(tmp_path), set(), older_than_seconds=-1)


def test_find_orphans_is_report_only_and_deletes_nothing(tmp_path):
    directory = root(tmp_path)
    (directory / NAME).write_bytes(b"keep")
    (directory / OTHER).write_bytes(b"also-keep")
    _age(directory / NAME, 10_000)
    _age(directory / OTHER, 10_000)
    assert media_reconcile.find_orphans(directory, set(), older_than_seconds=1) == [NAME, OTHER] or set(
        media_reconcile.find_orphans(directory, set(), older_than_seconds=1)) == {NAME, OTHER}
    # The scanner only reports; every file must still exist afterwards.
    assert sorted(path.name for path in directory.iterdir()) == sorted([NAME, OTHER])


def _age(path, seconds):
    stamp = time.time() - seconds
    os.utime(path, (stamp, stamp))
