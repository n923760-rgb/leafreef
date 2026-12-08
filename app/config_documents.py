"""Reusable JSON config documents with immutable revision hashes (SQLite and PostgreSQL).

Callers own validation, limits, conflict checks and transaction boundaries.
The shared writer preserves the existing UTF-8 JSON and revision format.
"""
import hashlib
import json


def read(conn, key):
    row = conn.execute('SELECT value FROM config WHERE key=?', (key,)).fetchone()
    raw = row['value'] if row else '[]'
    return {'revision': hashlib.sha256(raw.encode()).hexdigest(), 'items': json.loads(raw)}


def write_items(conn, key, items):
    """Store the document without committing or changing domain validation."""
    raw = json.dumps(items, ensure_ascii=False, separators=(',', ':'))
    conn.execute('INSERT INTO config(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', (key, raw))


def replace_items(conn, key, items, revision):
    """Write only if the stored document still matches revision; return success.

    The revision check and the write are one conditional SQL statement, so a
    concurrent writer that already changed the row can never be overwritten.
    The caller owns the transaction boundary and any audit record.
    """
    row = conn.execute('SELECT value FROM config WHERE key=?', (key,)).fetchone()
    current = row['value'] if row else '[]'
    if hashlib.sha256(current.encode()).hexdigest() != revision:
        return False
    raw = json.dumps(items, ensure_ascii=False, separators=(',', ':'))
    if row is None:
        cursor = conn.execute('INSERT INTO config(key,value) VALUES (?,?) ON CONFLICT(key) DO NOTHING', (key, raw))
    else:
        cursor = conn.execute('UPDATE config SET value=? WHERE key=? AND value=?', (raw, key, current))
    return cursor.rowcount == 1
