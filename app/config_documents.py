"""Reusable JSON config documents with immutable revision hashes (SQLite and PostgreSQL).

This module does not write configuration; callers keep their own validation,
limits, conflict messages and save behavior.
"""
import hashlib
import json


def read(conn, key):
    row = conn.execute('SELECT value FROM config WHERE key=?', (key,)).fetchone()
    raw = row['value'] if row else '[]'
    return {'revision': hashlib.sha256(raw.encode()).hexdigest(), 'items': json.loads(raw)}
