"""Coupon definitions in config; immutable redemption snapshots in order_events.

All amounts are integer halalas. Call quote/record inside the order transaction.
SQLite BEGIN IMMEDIATE / PostgreSQL advisory locks serialize capacity checks.
Quoting does not reserve usage; successful order creation consumes one use.
Cancelling or expiring an unpaid order returns its use through release():
an explicit coupon_released event, keeping both events auditable. Paid
uses keep counting, including toward the per-phone limit.
Disable codes instead of deleting them.
"""
import json
import re
from datetime import datetime, timezone
from typing import Literal

from fastapi import HTTPException
from . import config_documents
from . import admin_auth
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
    # Owner-approved default: once per phone. None means unlimited per phone.
    maximum_uses_per_phone: int | None = Field(default=1, ge=1, le=1000000, strict=True)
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


RELEASE_EVENT = 'coupon_released'


def used(conn, cid):
    row = conn.execute(
        'SELECT SUM(CASE WHEN event_type=? THEN 1 ELSE -1 END) FROM order_events '
        'WHERE event_type IN (?,?) AND current=?', (EVENT, EVENT, RELEASE_EVENT, cid)).fetchone()
    return max(0, row[0] or 0)


def admin(conn):
    doc = read(conn)
    ids = [item['id'] for item in doc['items']]
    counts = {}
    if ids:
        placeholders = ','.join('?' for _ in ids)
        rows = conn.execute(
            'SELECT current, SUM(CASE WHEN event_type=? THEN 1 ELSE -1 END) AS n FROM order_events '
            'WHERE event_type IN (?,?) AND current IN (' + placeholders + ') GROUP BY current',
            (EVENT, EVENT, RELEASE_EVENT, *ids)
        )
        counts = {row['current']: max(0, row['n'] or 0) for row in rows}
    # Coupons saved before the per-phone limit existed default to once
    # per phone, matching the owner-approved rule.
    return {**doc, 'items': [{**item, 'maximum_uses_per_phone': item.get('maximum_uses_per_phone', 1),
                              'used': counts.get(item['id'], 0)} for item in doc['items']]}


def save(conn, doc):
    config_documents.write_items(conn, KEY, doc['items'])
    return admin(conn)


def used_by_phone(conn, cid, phone_normalized):
    """Active/paid uses by one phone; cancelled/expired/released excluded."""
    row = conn.execute(
        'SELECT COUNT(*) FROM order_events e JOIN orders o ON o.id=e.order_id '
        'WHERE e.event_type=? AND e.current=? AND o.phone_normalized=? '
        "AND o.fulfilment_status!='canceled' "
        "AND o.payment_status NOT IN ('canceled','expired') "
        'AND NOT EXISTS (SELECT 1 FROM order_events r WHERE r.order_id=e.order_id '
        'AND r.event_type=? AND r.current=e.current)',
        (EVENT, cid, phone_normalized, RELEASE_EVENT)).fetchone()
    return row[0] or 0


def quote(conn, code, subtotal, shipping, now=None, phone_normalized=None):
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
    per_phone = item.get('maximum_uses_per_phone', 1)
    if (phone_normalized and per_phone is not None
            and used_by_phone(conn, item['id'], phone_normalized) >= per_phone):
        raise HTTPException(409, 'استُخدم كود الخصم بالحد المسموح لهذا الرقم')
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
    result['coupon']['maximum_uses_per_phone'] = per_phone
    return result


def record(conn, oid, values):
    item = values['coupon']
    if item is None:
        return
    snapshot = {**item, **{k: values[k] for k in
                ('discount_halalas', 'shipping_discount_halalas', 'original_shipping')}}
    actor, ip = admin_auth.current_actor()
    conn.execute('''INSERT INTO order_events(order_id,created,event_type,previous,current,note,actor,ip)
                    VALUES (?,?,?,?,?,?,?,?)''', (oid, datetime.now(timezone.utc).isoformat(),
                    EVENT, '', item['id'], json.dumps(snapshot, separators=(',', ':')), actor, ip))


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


def release(conn, oid):
    """Return one coupon use for a cancelled/expired unpaid order; idempotent.

    Appends a coupon_released event instead of deleting the redemption
    snapshot, so the audit trail keeps both facts. Returns True when a use
    was actually returned by this call.
    """
    applied = conn.execute(
        'SELECT current FROM order_events WHERE order_id=? AND event_type=? ORDER BY id LIMIT 1',
        (oid, EVENT)).fetchone()
    if not applied:
        return False
    cid = applied['current']
    already = conn.execute(
        'SELECT 1 FROM order_events WHERE order_id=? AND event_type=? AND current=?',
        (oid, RELEASE_EVENT, cid)).fetchone()
    if already:
        return False
    actor, ip = admin_auth.current_actor()
    conn.execute(
        'INSERT INTO order_events(order_id,created,event_type,previous,current,note,actor,ip) VALUES (?,?,?,?,?,?,?,?)',
        (oid, datetime.now(timezone.utc).isoformat(), RELEASE_EVENT, EVENT, cid,
         'أُعيد استخدام الكود بعد إلغاء الطلب أو انتهاء حجزه دون دفع مؤكد', actor, ip))
    return True
