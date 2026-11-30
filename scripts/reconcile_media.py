#!/usr/bin/env python3
"""Report-only reconciliation of media files with no database reference.

Prints candidate orphan names. It never deletes, renames, quarantines or moves a
file, and it never creates or modifies a database: SQLite is opened read-only and
PostgreSQL runs in a read-only transaction that is rolled back.

Usage:
  LEAFREEF_DB=/srv/app/data/leafreef.db python3 scripts/reconcile_media.py

Exit codes: 0 report produced, 1 bad usage, 2 refused (unsupported backend or the
removed ``--apply`` flag), 3 database or media unavailable.
"""
import argparse
import os
import re
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import database, media_paths, media_reconcile  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
BACKENDS = ('sqlite', 'postgres-preview', 'postgres-manual')
SCHEMA_RE = re.compile(r'leafreef_[a-z][a-z0-9_]{0,53}\Z')


def db_path():
    return Path(os.getenv('LEAFREEF_DB', str(ROOT.parent / 'data' / 'leafreef.db')))


def media_path():
    return Path(os.getenv('LEAFREEF_MEDIA', str(db_path().parent / 'media')))


def read_sqlite(path):
    """Open an existing SQLite database read-only; never create or modify it."""
    if not path.is_file():
        raise FileNotFoundError(path)
    connection = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=5)
    connection.row_factory = sqlite3.Row
    return connection


def read_postgres(url, schema):
    """Open a read-only PostgreSQL transaction; never create or modify anything."""
    if not SCHEMA_RE.match(schema):
        raise ValueError('unsafe schema')
    connection = database.connect_postgres(url)  # sanitized errors, never echoes a DSN
    connection.execute('SET TRANSACTION READ ONLY')
    connection.execute("SELECT set_config('search_path',%s,true)", ('"' + schema + '",pg_catalog',))
    return connection


def collect_references(conn):
    values = [row['image'] for row in conn.execute('SELECT image FROM products WHERE image IS NOT NULL')]
    # Banner images live inside a JSON config document, so scan config values.
    values.extend(row['value'] for row in conn.execute('SELECT value FROM config'))
    return media_reconcile.referenced_names(values)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='Report unreferenced media (read-only, no deletion)')
    parser.add_argument('--apply', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--grace-seconds', type=int, default=3600)
    parser.add_argument('--limit', type=int, default=200)
    args = parser.parse_args(argv)
    if args.apply:
        print('reconciliation is report-only; --apply is not supported', file=sys.stderr)
        return 2
    if args.grace_seconds < 0 or args.limit < 1:
        print('grace-seconds must be >= 0 and limit >= 1', file=sys.stderr)
        return 1
    backend = os.getenv('LEAFREEF_DB_BACKEND', 'sqlite')
    if backend not in BACKENDS:
        print('unsupported database backend; reconciliation not run', file=sys.stderr)
        return 2
    connection = None
    try:
        if backend == 'sqlite':
            connection = read_sqlite(db_path())
        else:
            connection = read_postgres(
                os.getenv('LEAFREEF_DATABASE_URL', ''),
                os.getenv('LEAFREEF_PG_SCHEMA', 'leafreef_import'),
            )
        referenced = collect_references(connection)
    except Exception:
        print('database unavailable; reconciliation not run', file=sys.stderr)
        return 3
    finally:
        if connection is not None:
            try:
                connection.rollback()  # read-only snapshot; discard it
            except Exception:
                pass
            try:
                connection.close()
            except Exception:
                pass
    try:
        orphans = media_reconcile.find_orphans(
            media_path(), referenced,
            older_than_seconds=args.grace_seconds, limit=args.limit,
        )
    except media_paths.MediaPathError:
        print('media directory unavailable or unsafe; reconciliation not run', file=sys.stderr)
        return 3
    for name in orphans:
        print(name)
    print(f'report_only=1 orphans={len(orphans)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
