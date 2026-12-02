"""Private appearance media document; publication is a separate operation."""
from typing import Literal

from fastapi import HTTPException

from . import config_documents

KEY = 'storefront_appearance_v1'
Slot = Literal['desktop', 'mobile']


def read(conn):
    doc = config_documents.read(conn, KEY)
    hero = doc['items'][0] if doc['items'] else {}
    return {'revision': doc['revision'], 'hero': {
        'desktop': hero.get('desktop', ''),
        'mobile': hero.get('mobile', ''),
    }}


def checked(conn, revision):
    doc = read(conn)
    if doc['revision'] != revision:
        raise HTTPException(409, 'تغيّر التصميم؛ حدّث الإعدادات قبل الحفظ')
    return doc


def save(conn, doc):
    config_documents.write_items(conn, KEY, [doc['hero']])
    return read(conn)
