"""Bounded banner documents in existing config storage; no schema migration."""
from datetime import datetime, timedelta, timezone
import re

from fastapi import HTTPException
from . import config_documents
from pydantic import BaseModel, Field, field_validator
from typing import Literal

KEY = 'storefront_banners_v1'
LIMIT = 6
STORAGE_LIMIT = 30
RIYADH = timezone(timedelta(hours=3))
LOCAL_MINUTE = r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}"
SCHEDULE_FIELDS = ("starts_at", "ends_at")


class ArchiveEdit(BaseModel):
    revision: str = Field(max_length=64)
    archived: bool


class VisibilityEdit(BaseModel):
    revision: str = Field(max_length=64)
    enabled: bool


class Edit(VisibilityEdit):
    title: str = Field(min_length=1, max_length=90)
    text: str = Field(default='', max_length=220)
    alt: str = Field(default='', max_length=120)
    enabled: bool = False
    sort: int = Field(default=0, ge=0, le=99)
    fit: Literal['cover', 'contain'] = 'cover'
    position: Literal['center', 'top', 'bottom'] = 'center'
    action_category_id: str | None = Field(default=None, min_length=1, max_length=25)
    action_label: str | None = Field(default=None, max_length=40)
    starts_at: str | None = None
    ends_at: str | None = None

    @field_validator('action_label')
    @classmethod
    def clean_action_label(cls, value: str | None) -> str | None:
        return (value or '').strip() or None

    @field_validator(*SCHEDULE_FIELDS)
    @classmethod
    def check_local_minute(cls, value: str | None) -> str | None:
        if value is not None:
            try:
                if not re.fullmatch(LOCAL_MINUTE, value):
                    raise ValueError
                datetime.fromisoformat(value)
            except ValueError:
                raise ValueError('أدخل تاريخًا ووقتًا صحيحين بتوقيت الرياض') from None
        return value


def validate_schedule(item):
    start, end = (item.get(field) for field in SCHEDULE_FIELDS)
    if start and end and start >= end:
        raise HTTPException(400, 'وقت انتهاء البنر يجب أن يكون بعد وقت بدايته')


def current_riyadh_minute():
    return datetime.now(RIYADH).isoformat(timespec='minutes')[:16]



def read(conn):
    return config_documents.read(conn, KEY)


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


def require_editable(item):
    if item.get('archived'):
        raise HTTPException(409, 'استعد البنر من الأرشيف قبل تعديله')
    return item


def active_count(doc):
    return sum(not item.get('archived') for item in doc['items'])


def require_slot(doc, *, adding=False):
    if active_count(doc) >= LIMIT:
        raise HTTPException(409, 'الحد الأقصى ستة بنرات خارج الأرشيف')
    if adding and len(doc['items']) >= STORAGE_LIMIT:
        raise HTTPException(409, 'الحد الأقصى 30 بنرًا بما فيها الأرشيف')


def save(conn, doc):
    config_documents.write_items(conn, KEY, doc['items'])
    return read(conn)


def has_banner_image(item):
    return bool(re.fullmatch(r'/media/[a-f0-9]{32}\.webp', item.get('image') or ''))


def validate_activation(enabled, item):
    if enabled and not has_banner_image(item):
        raise HTTPException(400, 'ارفع صورة قبل إظهار البنر')


def visibility_state(item, now):
    if item.get('archived'):
        return 'archived'
    if not item['enabled'] or not has_banner_image(item):
        return 'hidden'
    if item.get('ends_at') and now >= item['ends_at']:
        return 'ended'
    if item.get('starts_at') and now < item['starts_at']:
        return 'scheduled'
    return 'visible'


def admin_view(doc):
    now = current_riyadh_minute()
    return {**doc, 'can_add': active_count(doc) < LIMIT and len(doc['items']) < STORAGE_LIMIT, 'items': [
        {**item, 'visibility_state': visibility_state(item, now)} for item in doc['items']
    ]}


def public(conn):
    now = current_riyadh_minute()
    items = sorted(read(conn)['items'], key=lambda item: (item['sort'], item['id']))
    return [
        {key: value for key, value in item.items() if key not in (*SCHEDULE_FIELDS, 'archived')}
        for item in items if visibility_state(item, now) == 'visible'
    ]
