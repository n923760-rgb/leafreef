"""Bounded banner documents in existing config storage; no schema migration."""
import hashlib
import json
import re

from fastapi import HTTPException
from pydantic import BaseModel, Field
from typing import Literal

KEY = 'storefront_banners_v1'
LIMIT = 6


class Edit(BaseModel):
    revision: str = Field(max_length=64)
    title: str = Field(min_length=1, max_length=90)
    text: str = Field(default='', max_length=220)
    alt: str = Field(default='', max_length=120)
    enabled: bool = False
    sort: int = Field(default=0, ge=0, le=99)
    fit: Literal['cover', 'contain'] = 'cover'
    position: Literal['center', 'top', 'bottom'] = 'center'


def read(conn):
    row = conn.execute('SELECT value FROM config WHERE key=?', (KEY,)).fetchone()
    raw = row['value'] if row else '[]'
    return {'revision': hashlib.sha256(raw.encode()).hexdigest(), 'items': json.loads(raw)}


def checked(conn, revision):
    doc = read(conn)
    if revision != doc['revision']:
        raise HTTPException(409, 'تغيّرت البنرات؛ حدّث القائمة قبل حفظ تعديلك')
    return doc


def find(doc, bid):
    item = next((x for x in doc['items'] if x['id'] == bid), None)
    if item is None:
        raise HTTPException(404, 'البنر غير موجود')
    return item


def save(conn, doc):
    raw = json.dumps(doc['items'], ensure_ascii=False, separators=(',', ':'))
    conn.execute('INSERT INTO config(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', (KEY, raw))
    return read(conn)


def public(conn):
    return [x for x in sorted(read(conn)['items'], key=lambda x: (x['sort'], x['id']))
            if x['enabled'] and re.fullmatch(r'/media/[a-f0-9]{32}\.webp', x.get('image', ''))]
