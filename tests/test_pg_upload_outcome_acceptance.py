#!/usr/bin/env python3
"""Real PostgreSQL acceptance for ambiguous commit outcomes during an upload.

Uses a disposable bundled PostgreSQL engine (``pgserver``). The commit boundary
is forced through the ``database._commit`` seam so both directions are
deterministic: an acknowledgement lost *after* the server committed, and a
disconnect *before* the server received COMMIT. Skipped when psycopg/pgserver
are unavailable (NOT_RUN).
"""
import os
import sys
import time
import uuid
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import database, media_paths  # noqa: E402

NAME = "d" * 32 + ".webp"
SCHEMA = "leafreef_r3"


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    psycopg = pytest.importorskip("psycopg", reason="real PostgreSQL acceptance requires psycopg")
    if os.environ.get("LEAFREEF_PG_TEST_ENGINE") == "native":
        from native_postgres_harness import native_database
        schema = "leafreef_qa_" + uuid.uuid4().hex
        source = tmp_path_factory.mktemp("upload-outcome") / "probe.sql"
        source.write_text(f'CREATE SCHEMA "{schema}";\nCREATE TABLE "{schema}".probe (id integer);\n')
        with native_database(source, schema) as url:
            yield {"url": url, "schema": schema, "psycopg": psycopg}
        return
    pgserver = pytest.importorskip("pgserver", reason="bundled disposable PostgreSQL unavailable")
    from test_postgres_export import temporary_postgres

    with temporary_postgres(pgserver) as options:
        url = "postgresql://{user}@/{dbname}?host={host}".format(**options)
        with psycopg.connect(**options) as admin:
            admin.execute(f'CREATE SCHEMA "{SCHEMA}"')
            admin.execute(f'CREATE TABLE "{SCHEMA}".probe (id integer)')
        yield {"url": url, "schema": SCHEMA, "psycopg": psycopg}


def rows(engine):
    with engine["psycopg"].connect(engine["url"]) as check:
        return check.execute(f'SELECT count(*) FROM "{engine["schema"]}".probe').fetchone()[0]


def clear(engine):
    with engine["psycopg"].connect(engine["url"]) as check:
        check.execute(f'TRUNCATE "{engine["schema"]}".probe')


def test_acknowledgement_lost_after_commit_keeps_row_and_media(engine, tmp_path, monkeypatch):
    clear(engine)
    psycopg = engine["psycopg"]

    def committed_then_lost(connection):
        connection.commit()
        raise psycopg.OperationalError("simulated lost COMMIT acknowledgement")

    monkeypatch.setattr(database, "_commit", committed_then_lost)
    media = tmp_path / "media"
    with pytest.raises(database.TransactionOutcomeUnknown):
        with media_paths.staged_write(
            media, NAME, lambda handle: handle.write(b"webp"),
            retain=database.commit_outcome_is_unknown,
        ):
            with database.postgres_database(engine["url"], engine["schema"]) as conn:
                conn.execute("INSERT INTO probe VALUES (?)", (1,))
    # The server committed, so the file must survive to match the committed row.
    assert rows(engine) == 1
    assert (media / NAME).read_bytes() == b"webp"


def test_disconnect_before_commit_keeps_orphan_not_broken_row(engine, tmp_path, monkeypatch):
    clear(engine)
    psycopg = engine["psycopg"]

    def lost_before_commit(connection):
        raise psycopg.OperationalError("simulated disconnect before COMMIT")

    monkeypatch.setattr(database, "_commit", lost_before_commit)
    media = tmp_path / "media"
    with pytest.raises(database.TransactionOutcomeUnknown):
        with media_paths.staged_write(
            media, NAME, lambda handle: handle.write(b"webp"),
            retain=database.commit_outcome_is_unknown,
        ):
            with database.postgres_database(engine["url"], engine["schema"]) as conn:
                conn.execute("INSERT INTO probe VALUES (?)", (2,))
    # No committed row; the file is retained as a reconcilable orphan.
    assert rows(engine) == 0
    assert (media / NAME).exists()


def test_confirmed_rollback_removes_media(engine, tmp_path, monkeypatch):
    clear(engine)
    psycopg = engine["psycopg"]
    media = tmp_path / "media"
    with pytest.raises(RuntimeError, match="transaction rolled back"):
        with media_paths.staged_write(
            media, NAME, lambda handle: handle.write(b"webp"),
            retain=database.commit_outcome_is_unknown,
        ):
            with database.postgres_database(engine["url"], engine["schema"]) as conn:
                conn.execute("INSERT INTO probe VALUES (?)", (3,))
                raise psycopg.Error("simulated statement failure")
    assert rows(engine) == 0
    assert not (media / NAME).exists()


def test_reconciliation_finds_only_unreferenced_media(tmp_path):
    media = tmp_path / "media"
    with media_paths.staged_write(media, NAME, lambda handle: handle.write(b"webp")):
        pass
    from app import media_reconcile

    # A referenced file is never an orphan; the unreferenced one is old enough.
    moment = time.time() + 5
    assert media_reconcile.find_orphans(media, {NAME}, older_than_seconds=1, now=moment) == []
    assert media_reconcile.find_orphans(media, set(), older_than_seconds=1, now=moment) == [NAME]
