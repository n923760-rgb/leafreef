"""Private appearance media document; publication is a separate operation."""
import re
from typing import Literal

from fastapi import HTTPException

from . import config_documents

KEY = 'storefront_appearance_v1'
Slot = Literal['desktop', 'mobile', 'journey-1', 'journey-2', 'journey-3', 'journey-4']
JOURNEY_SLOTS = ('journey-1', 'journey-2', 'journey-3', 'journey-4')
HERO_SLOTS = ('desktop', 'mobile')
DRAFT_FIELDS = ('hidden_sections', 'sections', 'reading_size', 'palette', 'button')


def _images(snapshot, slots):
    return {slot: value for slot in slots
            if isinstance(value := snapshot.get(slot), str)
            and re.fullmatch(r'/media/[a-f0-9]{32}\.webp', value)}


def read(conn):
    doc = config_documents.read(conn, KEY)
    hero = doc['items'][0] if doc['items'] else {}
    return {'revision': doc['revision'], 'published': hero.get('published'), 'previous': hero.get('previous'), 'hero': {
        'desktop': hero.get('desktop', ''),
        'mobile': hero.get('mobile', ''),
        **{key: hero[key] for key in (*JOURNEY_SLOTS, *DRAFT_FIELDS) if key in hero},
    }}


def checked(conn, revision):
    doc = read(conn)
    if doc['revision'] != revision:
        raise HTTPException(409, 'تغيّر التصميم؛ حدّث الإعدادات قبل الحفظ')
    return doc


def save(conn, doc):
    config_documents.write_items(conn, KEY, [{**doc['hero'], 'published': doc['published'], 'previous': doc['previous']}])
    return read(conn)


def public(conn):
    published = read(conn)['published']
    if not isinstance(published, dict):
        return None
    return _images(published, HERO_SLOTS)


def publish(conn, doc, restore=False):
    if restore:
        if doc['previous'] is None:
            raise HTTPException(409, 'لا يوجد إصدار سابق')
        target = doc['previous']
    else:
        target = dict(doc['hero'])
        if not any(target.get(slot) for slot in ('desktop', 'mobile', *JOURNEY_SLOTS)) and 'button' not in target and 'sections' not in target and 'palette' not in target and 'reading_size' not in target:
            raise HTTPException(400, 'ارفع صورة قبل النشر')
    if target != doc['published']:
        doc['previous'] = doc['published'] if doc['published'] is not None else {}
        doc['published'] = target
    return save(conn, doc)


def public_button(conn):
    published = read(conn)['published']
    return published.get('button') if isinstance(published, dict) else None


def public_journey(conn):
    published = read(conn)['published']
    if not isinstance(published, dict):
        return {}
    return _images(published, JOURNEY_SLOTS)


def public_sections(conn):
    published = read(conn)['published']
    return published.get('sections') if isinstance(published, dict) else None


def public_hidden_sections(conn):
    published = read(conn)['published']
    return published.get('hidden_sections', []) if isinstance(published, dict) else []


def public_snapshot(conn):
    """Read the published document once per catalog request."""
    published = read(conn)['published']
    if not isinstance(published, dict):
        return {}
    result = {'hero_images': _images(published, HERO_SLOTS)}
    journey = _images(published, JOURNEY_SLOTS)
    if journey:
        result['journey_images'] = journey
    for source, target in (('button', 'hero_button'), ('sections', 'sections')):
        if published.get(source) is not None:
            result[target] = published[source]
    if published.get('hidden_sections'):
        result['hidden_sections'] = published['hidden_sections']
    if published.get('palette') in ('fresh', 'olive'):
        result['palette'] = published['palette']
    if published.get('reading_size') in ('standard', 'large'):
        result['reading_size'] = published['reading_size']
    return result
