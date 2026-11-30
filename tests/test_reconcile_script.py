#!/usr/bin/env python3
"""Reconciliation CLI is strictly report-only (LEAFREEF-SECURITY-005-R3.1).

Drives the real ``scripts.reconcile_media`` entry point against a synthetic
SQLite database and media directory. No deletion, no database creation or
modification, and destructive flags are refused.
"""
import sqlite3
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import reconcile_media  # noqa: E402

PRODUCT = "a" * 32 + ".webp"
BANNER = "c" * 32 + ".webp"
ORPHAN = "b" * 32 + ".webp"


def age(path, seconds=10_000):
    stamp = time.time() - seconds
    path.touch()
    import os
    os.utime(path, (stamp, stamp))


def make_database(tmp_path):
    database = tmp_path / "leafreef.db"
    connection = sqlite3.connect(database)
    connection.execute("CREATE TABLE products (id TEXT PRIMARY KEY, image TEXT)")
    connection.execute("CREATE TABLE config (key TEXT PRIMARY KEY, value TEXT)")
    connection.execute("INSERT INTO products VALUES (?, ?)", ("P1", "/media/" + PRODUCT))
    connection.execute("INSERT INTO config VALUES (?, ?)", (
        "storefront_banners_v1", '{"items":[{"image":"/media/' + BANNER + '"}]}',
    ))
    connection.commit()
    connection.close()
    return database


def make_media(tmp_path):
    media = tmp_path / "media"
    media.mkdir()
    for name in (PRODUCT, BANNER, ORPHAN):
        age(media / name)
    return media


def names(media):
    return sorted(path.name for path in media.iterdir())


def test_report_only_lists_the_orphan_and_deletes_nothing(tmp_path, monkeypatch, capsys):
    database = make_database(tmp_path)
    media = make_media(tmp_path)
    monkeypatch.setenv("LEAFREEF_DB", str(database))
    monkeypatch.setenv("LEAFREEF_MEDIA", str(media))
    before = names(media)
    assert reconcile_media.main([]) == 0
    output = capsys.readouterr().out
    assert ORPHAN in output and PRODUCT not in output and BANNER not in output
    assert "report_only=1 orphans=1" in output
    assert names(media) == before


def test_apply_flag_is_refused_and_deletes_nothing(tmp_path, monkeypatch, capsys):
    database = make_database(tmp_path)
    media = make_media(tmp_path)
    monkeypatch.setenv("LEAFREEF_DB", str(database))
    monkeypatch.setenv("LEAFREEF_MEDIA", str(media))
    before = names(media)
    assert reconcile_media.main(["--apply"]) == 2
    assert "report-only" in capsys.readouterr().err
    assert names(media) == before


def test_unsupported_backend_is_rejected(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("LEAFREEF_DB_BACKEND", "mysql")
    assert reconcile_media.main([]) == 2
    assert "unsupported database backend" in capsys.readouterr().err


def test_missing_database_is_not_created(tmp_path, monkeypatch, capsys):
    missing = tmp_path / "absent.db"
    monkeypatch.setenv("LEAFREEF_DB", str(missing))
    monkeypatch.setenv("LEAFREEF_MEDIA", str(tmp_path))
    assert reconcile_media.main([]) == 3
    assert not missing.exists()
    assert "database unavailable" in capsys.readouterr().err


def test_database_is_opened_read_only(tmp_path, monkeypatch):
    database = make_database(tmp_path)
    media = make_media(tmp_path)
    monkeypatch.setenv("LEAFREEF_DB", str(database))
    monkeypatch.setenv("LEAFREEF_MEDIA", str(media))
    before = database.read_bytes()
    assert reconcile_media.main([]) == 0
    assert database.read_bytes() == before


def test_script_source_contains_no_destructive_media_calls():
    source = Path(reconcile_media.__file__).read_text(encoding="utf-8")
    for forbidden in ("remove_media_file", "os.unlink", "os.remove", "os.rename",
                      "os.replace", "shutil.", "send2trash"):
        assert forbidden not in source, forbidden
