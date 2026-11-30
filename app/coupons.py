"""Coupon definitions in config; immutable redemption snapshots in order_events.

All amounts are integer halalas. Call quote/record inside the order transaction.
SQLite BEGIN IMMEDIATE / PostgreSQL advisory locks serialize capacity checks.
Quoting does not reserve usage; successful order creation consumes one use.
Cancellation never silently resets usage. Disable codes instead of deleting them.
"""
import json
import re
from datetime import datetime, timezone
from typing import Literal

from fastapi import HTTPException
from . import config_documents
from pydantic import BaseModel, Field, field_validator, model_validator

KEY = 'discount_codes_v1'
EVENT = 'coupon_applied'
LIMIT = 100


def normalize(value):
    code = str(value or '').strip().upper()
    if code and not re.fullmatch(r'[A-Z0-9_-]{3,32}', code):
        raise ValueError('الكود من 3 إلى 32 حرفًا إنجليزيًا أو رقمًا أو - أو _')
    return code


class Edit(BaseModel):
    revision: str = Field(max_length=64)
    code: str = Field(min_length=3, max_length=32)
    kind: Literal['percent', 'free_shipping']
    percent: int = Field(default=0, ge=0, le=100, strict=True)
    enabled: bool = False
    minimum_halalas: int = Field(default=0, ge=0, le=10000000, strict=True)
    maximum_discount_halalas: int | None = Field(default=None, ge=1, le=10000000, strict=True)
    maximum_uses: int | None = Field(default=None, ge=1, le=1000000, strict=True)
    expires_at: datetime | None = None

    @field_validator('code')
    @classmethod
    def code_value(cls, value):
        code=normalize(value)
        if not code:raise ValueError('اكتب كود الخصم')
        return code

    @field_validator('expires_at')
    @classmethod
    def aware_expiry(cls, value):
        if value is not None:
            if value.tzinfo is None or value.utcoffset() is None:
                raise ValueError('تاريخ الانتهاء يحتاج منطقة زمنية')
            return value.astimezone(timezone.utc)
        return value

    @model_validator(mode='after')
    def discount_kind(self):
        if self.kind == 'percent' and self.percent < 1:
            raise ValueError('نسبة الخصم من 1 إلى 100')
        if self.kind == 'free_shipping' and (self.percent or self.maximum_discount_halalas is not None):
            raise ValueError('التوصيل المجاني لا يجمع مع خصم المنتجات')
        return self


def read(conn):
    return config_documents.read(conn, KEY)


def checked(conn, revision):
    doc = read(conn)
    if doc['revision'] != revision:
        raise HTTPException(409, 'تغيرت أكواد الخصم؛ حدّث القائمة قبل الحفظ')
    return doc


def used(conn, cid):
    return conn.execute('SELECT COUNT(*) FROM order_events WHERE event_type=? AND current=?', (EVENT, cid)).fetchone()[0]


def admin(conn):
    doc = read(conn)
    ids = [item['id'] for item in doc['items']]
    counts = {}
    if ids:
        placeholders = ','.join('?' for _ in ids)
        rows = conn.execute(
            'SELECT current, COUNT(*) AS n FROM order_events WHERE event_type=? AND current IN (' + placeholders + ') GROUP BY current',
            (EVENT, *ids)
        )
        counts = {row['current']: row['n'] for row in rows}
    return {**doc, 'items': [{**item, 'used': counts.get(item['id'], 0)} for item in doc['items']]}


def save(conn, doc):
    config_documents.write_items(conn, KEY, doc['items'])
    return admin(conn)


def quote(conn, code, subtotal, shipping, now=None):
    result = {'subtotal': subtotal, 'original_shipping': shipping, 'shipping': shipping,
              'discount_halalas': 0, 'shipping_discount_halalas': 0,
              'total': subtotal + shipping, 'coupon': None}
    if not code:
        return result
    code = normalize(code)
    item = next((x for x in read(conn)['items'] if x['code'] == code), None)
    if not item or not item['enabled']:
        raise HTTPException(409, 'كود الخصم غير صالح أو غير مفعّل')
    now = now or datetime.now(timezone.utc)
    if item['expires_at'] and datetime.fromisoformat(item['expires_at']) <= now:
        raise HTTPException(409, 'انتهت صلاحية كود الخصم')
    if subtotal < item['minimum_halalas']:
        raise HTTPException(409, 'لم تصل قيمة المنتجات إلى الحد الأدنى لهذا الكود')
    if item['maximum_uses'] is not None and used(conn, item['id']) >= item['maximum_uses']:
        raise HTTPException(409, 'وصل كود الخصم إلى الحد الأقصى للاستخدام')
    if item['kind'] == 'percent':
        discount = (subtotal * item['percent'] + 50) // 100
        if item['maximum_discount_halalas'] is not None:
            discount = min(discount, item['maximum_discount_halalas'])
        result['discount_halalas'] = min(discount, subtotal)
    else:
        result['shipping_discount_halalas'] = shipping
        result['shipping'] = 0
    result['total'] = subtotal - result['discount_halalas'] + result['shipping']
    result['coupon'] = {k: item[k] for k in ('id', 'code', 'kind', 'percent')}
    return result


def record(conn, oid, values):
    item = values['coupon']
    if item is None:
        return
    snapshot = {**item, **{k: values[k] for k in
                ('discount_halalas', 'shipping_discount_halalas', 'original_shipping')}}
    conn.execute('''INSERT INTO order_events(order_id,created,event_type,previous,current,note)
                    VALUES (?,?,?,?,?,?)''', (oid, datetime.now(timezone.utc).isoformat(),
                    EVENT, '', item['id'], json.dumps(snapshot, separators=(',', ':'))))


def order_discount(conn, oid):
    row = conn.execute('SELECT note FROM order_events WHERE order_id=? AND event_type=? ORDER BY id LIMIT 1', (oid, EVENT)).fetchone()
    return json.loads(row['note']) if row else None


def order_discounts(conn, order_ids):
    if not order_ids:return {}
    placeholders=','.join('?' for _ in order_ids)
    rows=conn.execute('SELECT order_id,note FROM order_events WHERE event_type=? AND order_id IN ('+placeholders+') ORDER BY id', (EVENT,*order_ids))
    result={}
    for row in rows:
        if row['order_id'] not in result:result[row['order_id']]=json.loads(row['note'])
    return result
