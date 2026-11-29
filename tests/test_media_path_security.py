#!/usr/bin/env python3
"""Behavioral media-path hardening tests (LEAFREEF-SECURITY-005-R2).

Standard-library only: these run wherever Python runs, with no FastAPI, PIL or
PostgreSQL. They exercise the real guard against planted symlinks at every
ancestor level, traversal names, non-regular entries, and a symlink swapped in
after a successful validation (the check-then-use race). No exploit is
developed here: each case is a local filesystem input the guard must refuse.
"""
import os
import stat
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import media_paths  # noqa: E402

NAME = "a" * 32 + ".webp"
OTHER = "b" * 32 + ".webp"


def make_root(tmp_path) -> Path:
    root = tmp_path / "data" / "media"
    root.mkdir(parents=True)
    return root


def test_generated_name_accepted_and_other_names_rejected(tmp_path):
    root = make_root(tmp_path)
    assert media_paths.safe_media_path(root, NAME) == (root / NAME).resolve()
    for bad in ("../escape.webp", "/etc/passwd", "sub/" + NAME, "A" * 32 + ".webp",
                "a" * 31 + ".webp", "a" * 32 + ".jpg", "", ".webp", "a" * 32 + ".webp\0"):
        with pytest.raises(media_paths.MediaPathError):
            media_paths.safe_media_path(root, bad)
        with pytest.raises(media_paths.MediaPathError):
            media_paths.read_media_bytes(root, bad)


def test_non_string_filename_rejected(tmp_path):
    root = make_root(tmp_path)
    for bad in (None, 123, b"a" * 32 + b".webp", ["x"]):
        with pytest.raises(media_paths.MediaPathError):
            media_paths.checked_filename(bad)


@pytest.mark.parametrize("depth", [0, 1, 2])
def test_symlinked_ancestor_directory_rejected(tmp_path, depth):
    parts = ("real", "data", "media")
    elsewhere = tmp_path / "elsewhere" / "media"
    elsewhere.mkdir(parents=True)
    current = tmp_path
    for index, part in enumerate(parts):
        if index == depth:
            (current / part).symlink_to(elsewhere, target_is_directory=True)
            break
        current = current / part
        current.mkdir()
    media = tmp_path / Path(*parts[: depth + 1])
    with pytest.raises(media_paths.MediaPathError):
        media_paths.open_media_dir(media)
    with pytest.raises(media_paths.MediaPathError):
        media_paths.safe_media_path(media, NAME)
    with pytest.raises(media_paths.MediaPathError):
        media_paths.read_media_bytes(media, NAME)


def test_symlinked_media_root_rejected(tmp_path):
    root = make_root(tmp_path)
    link = tmp_path / "media-link"
    link.symlink_to(root, target_is_directory=True)
    with pytest.raises(media_paths.MediaPathError):
        media_paths.safe_media_path(link, NAME)


def test_symlinked_leaf_rejected_by_read_and_path_check(tmp_path):
    root = make_root(tmp_path)
    secret = tmp_path / "secret.txt"
    secret.write_bytes(b"secret")
    (root / NAME).symlink_to(secret)
    with pytest.raises(media_paths.MediaPathError):
        media_paths.safe_media_path(root, NAME)
    with pytest.raises(media_paths.MediaPathError):
        media_paths.read_media_bytes(root, NAME)


def test_symlink_swapped_after_validation_is_refused(tmp_path):
    """The open is authoritative: a race cannot redirect the read."""
    root = make_root(tmp_path)
    (root / NAME).write_bytes(b"legitimate")
    media_paths.safe_media_path(root, NAME)  # validation passes
    secret = tmp_path / "secret.txt"
    secret.write_bytes(b"secret")
    (root / NAME).unlink()
    (root / NAME).symlink_to(secret)
    with pytest.raises(media_paths.MediaPathError):
        media_paths.read_media_bytes(root, NAME)


def test_non_regular_entry_rejected(tmp_path):
    root = make_root(tmp_path)
    os.mkfifo(root / NAME)
    with pytest.raises(media_paths.MediaPathError):
        media_paths.read_media_bytes(root, NAME)


def test_read_enforces_size_bound(tmp_path):
    root = make_root(tmp_path)
    (root / NAME).write_bytes(b"x" * 64)
    assert media_paths.read_media_bytes(root, NAME, max_bytes=64) == b"x" * 64
    with pytest.raises(media_paths.MediaPathError):
        media_paths.read_media_bytes(root, NAME, max_bytes=63)


def test_atomic_write_publishes_exact_bytes_and_leaves_no_temp(tmp_path):
    root = make_root(tmp_path)
    media_paths.atomic_write(root, NAME, lambda handle: handle.write(b"payload"))
    assert (root / NAME).read_bytes() == b"payload"
    assert media_paths.read_media_bytes(root, NAME) == b"payload"
    assert not [path for path in root.iterdir() if path.name.startswith(".tmp-")]


def test_atomic_write_failure_leaves_no_partial_file(tmp_path):
    root = make_root(tmp_path)

    def failing_writer(handle):
        handle.write(b"partial")
        raise OSError("simulated storage failure")

    with pytest.raises(OSError):
        media_paths.atomic_write(root, NAME, failing_writer)
    assert not (root / NAME).exists()
    assert not [path for path in root.iterdir() if path.name.startswith(".tmp-")]


def test_atomic_write_keeps_previous_content_on_failure(tmp_path):
    root = make_root(tmp_path)
    (root / NAME).write_bytes(b"previous")

    def failing_writer(handle):
        raise OSError("simulated storage failure")

    with pytest.raises(OSError):
        media_paths.atomic_write(root, NAME, failing_writer)
    assert (root / NAME).read_bytes() == b"previous"


def test_atomic_write_replaces_a_planted_symlink_instead_of_following_it(tmp_path):
    root = make_root(tmp_path)
    outside = tmp_path / "outside.webp"
    outside.write_bytes(b"outside")
    (root / NAME).symlink_to(outside)
    media_paths.atomic_write(root, NAME, lambda handle: handle.write(b"new"))
    assert not (root / NAME).is_symlink()
    assert (root / NAME).read_bytes() == b"new"
    assert outside.read_bytes() == b"outside"


def test_atomic_write_creates_missing_root_but_refuses_symlinked_one(tmp_path):
    root = tmp_path / "fresh" / "media"
    media_paths.atomic_write(root, NAME, lambda handle: handle.write(b"ok"))
    assert (root / NAME).read_bytes() == b"ok"

    linked = tmp_path / "fresh-link"
    linked.symlink_to(root, target_is_directory=True)
    with pytest.raises(media_paths.MediaPathError):
        media_paths.atomic_write(linked, OTHER, lambda handle: handle.write(b"no"))


def test_remove_media_file_never_follows_the_entry(tmp_path):
    root = make_root(tmp_path)
    outside = tmp_path / "outside.webp"
    outside.write_bytes(b"keep")
    (root / NAME).symlink_to(outside)
    assert media_paths.remove_media_file(root, NAME) is True
    assert not (root / NAME).exists()
    assert outside.read_bytes() == b"keep"


def test_remove_media_file_is_idempotent_and_safe_on_missing_root(tmp_path):
    root = make_root(tmp_path)
    assert media_paths.remove_media_file(root, NAME) is False
    assert media_paths.remove_media_file(tmp_path / "absent", NAME) is False


@pytest.mark.parametrize("existing", [False, True])
def test_failed_directory_sync_rolls_back_publication(tmp_path, monkeypatch, existing):
    media = tmp_path / NAME
    if existing:
        media.write_bytes(b"previous")
    fsync = os.fsync
    failed_once = False

    def fail_directory(fd):
        nonlocal failed_once
        if stat.S_ISDIR(os.fstat(fd).st_mode) and not failed_once:
            failed_once = True
            raise OSError("directory flush failed")
        fsync(fd)

    monkeypatch.setattr(os, "fsync", fail_directory)
    with pytest.raises(OSError):
        media_paths.atomic_write(tmp_path, NAME, lambda handle: handle.write(b"new"))
    if existing:
        assert media.read_bytes() == b"previous"
        assert set(tmp_path.iterdir()) == {media}
    else:
        assert not list(tmp_path.iterdir())


def test_staged_upload_rolls_back_in_the_original_directory(tmp_path):
    root = tmp_path / "media"
    moved = tmp_path / "original"
    with pytest.raises(RuntimeError):
        with media_paths.staged_write(root, NAME, lambda handle: handle.write(b"new")):
            root.rename(moved)
            root.mkdir()
            (root / NAME).write_bytes(b"unrelated")
            raise RuntimeError("transaction failed")
    assert not list(moved.iterdir())
    assert (root / NAME).read_bytes() == b"unrelated"


def test_staged_upload_never_replaces_an_existing_name(tmp_path):
    target = tmp_path / NAME
    target.write_bytes(b"previous")
    with pytest.raises(FileExistsError):
        with media_paths.staged_write(tmp_path, NAME, lambda handle: handle.write(b"new")):
            pytest.fail("upload should have refused the collision")
    assert target.read_bytes() == b"previous"
    assert set(tmp_path.iterdir()) == {target}


def test_staged_publish_rolls_back_on_failed_directory_sync(tmp_path, monkeypatch):
    fsync = os.fsync
    failed_once = False

    def fail_directory(fd):
        nonlocal failed_once
        if stat.S_ISDIR(os.fstat(fd).st_mode) and not failed_once:
            failed_once = True
            raise OSError("directory flush failed")
        fsync(fd)

    monkeypatch.setattr(os, "fsync", fail_directory)
    with pytest.raises(OSError):
        with media_paths.staged_write(tmp_path, NAME, lambda handle: handle.write(b"new")):
            pytest.fail("file failed directory flush")
    assert not list(tmp_path.iterdir())
