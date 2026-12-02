"""Private appearance media document; publication is a separate operation."""
import re
from typing import Literal

from fastapi import HTTPException

from . import config_documents

KEY = 'storefront_appearance_v1'
Slot = Literal['desktop', 'mobile', 'journey-1', 'journey-2', 'journey-3', 'journey-4']
JOURNEY_SLOTS = ('journey-1', 'journey-2', 'journey-3', 'journey-4')


def read(conn):
    doc = config_documents.read(conn, KEY)
    hero = doc['items'][0] if doc['items'] else {}
    return {'revision': doc['revision'], 'published': hero.get('published'), 'previous': hero.get('previous'), 'hero': {
        'desktop': hero.get('desktop', ''),
        'mobile': hero.get('mobile', ''),
        **{slot: hero[slot] for slot in JOURNEY_SLOTS if slot in hero},
        **({'hidden_sections': hero['hidden_sections']} if 'hidden_sections' in hero else {}),
        **({'sections': hero['sections']} if 'sections' in hero else {}),
        **({'reading_size': hero['reading_size']} if 'reading_size' in hero else {}),
        **({'palette': hero['palette']} if 'palette' in hero else {}),
        **({'button': hero['button']} if 'button' in hero else {}),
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
    return {slot: value for slot in ('desktop', 'mobile')
            if isinstance(value := published.get(slot), str)
            and re.fullmatch(r'/media/[a-f0-9]{32}\.webp', value)}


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
    return {slot: value for slot in JOURNEY_SLOTS
            if isinstance(value := published.get(slot), str)
            and re.fullmatch(r'/media/[a-f0-9]{32}\.webp', value)}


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
    def images(slots):
        return {slot: value for slot in slots
                if isinstance(value := published.get(slot), str)
                and re.fullmatch(r'/media/[a-f0-9]{32}\.webp', value)}
    result = {'hero_images': images(('desktop', 'mobile'))}
    journey = images(JOURNEY_SLOTS)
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
