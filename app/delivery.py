"""Delivery schedule model: dates, windows, cutoff and daily capacity per city.

One clear cutoff model, documented for owner and customer alike: orders for
a delivery date close at ``cutoff_time`` (Asia/Riyadh) on the *previous*
calendar day. There is no same-day delivery under this model; the owner
changes days/windows/capacities/cutoff per city from admin settings.

Settings live in the existing ``config`` table as one JSON document
(``delivery_schedule_v1``) keyed by normalized city name — the identity the
zones model already uses across city rows (``district=''``) and legacy
district rows. A city with no saved entry uses the conservative defaults
below, so there is never an unlimited, unscheduled checkout path; the admin
launch review flags cities still running on unsaved defaults, and saving
from the admin section turns the shown values into the city's own entry.
An explicitly disabled entry pauses delivery booking for that city.

Capacity counts orders that still hold a slot: not cancelled, and payment
not expired/cancelled/refunded. Cancelling an order or expiring an unpaid
reservation therefore frees its slot. The count runs inside the caller's
transaction (SQLite ``BEGIN IMMEDIATE`` / PostgreSQL advisory lock serialize
checkout), so concurrent submits cannot both take the last slot.
"""
import copy
import json
import re
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator

from . import config_documents

KEY = 'delivery_schedule_v1'
RIYADH = ZoneInfo('Asia/Riyadh')
HORIZON_DAYS = 7
# Python weekday(): Monday=0 .. Sunday=6.
WEEKDAY_NAMES_AR = ('الاثنين', 'الثلاثاء', 'الأربعاء', 'الخميس',
                    'الجمعة', 'السبت', 'الأحد')
MONTH_NAMES_AR = ('يناير', 'فبراير', 'مارس', 'أبريل', 'مايو', 'يونيو',
                  'يوليو', 'أغسطس', 'سبتمبر', 'أكتوبر', 'نوفمبر', 'ديسمبر')
TIME_RE = re.compile(r'([01][0-9]|2[0-3]):[0-5][0-9]\Z')
DATE_RE = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}\Z')

# Conservative pilot defaults, not a commercial promise: two delivery days
# a week (Sunday and Wednesday), two windows, 20 orders per city per day,
# orders close 20:00 Riyadh time on the previous evening. Every value is
# editable per city from admin settings.
DEFAULT_SETTINGS = {
    'enabled': True,
    'weekdays': [6, 2],
    'windows': [
        {'start': '09:00', 'end': '12:00', 'capacity': 10},
        {'start': '16:00', 'end': '19:00', 'capacity': 10},
    ],
    'daily_capacity': 20,
    'cutoff_time': '20:00',
}

# Payment states that no longer hold a delivery slot.
RELEASED_PAYMENT_STATUSES = ('canceled', 'expired', 'refunded')


def normalize_city(name):
    return ' '.join(str(name or '').split())


def parse_time(value):
    if not isinstance(value, str) or not TIME_RE.match(value):
        return None
    hour, minute = value.split(':')
    return time(int(hour), int(minute))


def parse_date(value):
    if not isinstance(value, str) or not DATE_RE.match(value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def validate_settings(raw):
    """Normalize one city's settings or raise ValueError (Arabic message)."""
    if not isinstance(raw, dict):
        raise ValueError('إعدادات توصيل غير صالحة')
    enabled = raw.get('enabled', True)
    if not isinstance(enabled, bool):
        raise ValueError('حالة تفعيل التوصيل غير صالحة')
    weekdays = raw.get('weekdays')
    if (not isinstance(weekdays, list) or not weekdays
            or any(type(day) is not int or day < 0 or day > 6 for day in weekdays)
            or len(set(weekdays)) != len(weekdays)):
        raise ValueError('اختر يوم توصيل واحدًا على الأقل دون تكرار')
    windows_raw = raw.get('windows')
    if not isinstance(windows_raw, list) or not 1 <= len(windows_raw) <= 4:
        raise ValueError('أضف من نافذة توصيل واحدة إلى أربع نوافذ')
    windows = []
    for window in windows_raw:
        if not isinstance(window, dict):
            raise ValueError('نافذة توصيل غير صالحة')
        start, end = parse_time(window.get('start')), parse_time(window.get('end'))
        capacity = window.get('capacity')
        if start is None or end is None or start >= end:
            raise ValueError('وقت نهاية النافذة يجب أن يكون بعد بدايتها')
        if type(capacity) is not int or not 1 <= capacity <= 200:
            raise ValueError('سعة النافذة من طلب واحد إلى 200 طلب')
        windows.append({'start': window['start'], 'end': window['end'],
                        'capacity': capacity})
    windows.sort(key=lambda window: window['start'])
    for previous, current in zip(windows, windows[1:]):
        if current['start'] < previous['end']:
            raise ValueError('نوافذ التوصيل لا تتداخل؛ عدّل الأوقات')
    daily_capacity = raw.get('daily_capacity')
    if type(daily_capacity) is not int or not 1 <= daily_capacity <= 500:
        raise ValueError('السعة اليومية من طلب واحد إلى 500 طلب')
    if parse_time(raw.get('cutoff_time')) is None:
        raise ValueError('أدخل وقت قطع صحيحًا بصيغة ساعة:دقيقة')
    return {
        'enabled': enabled,
        'weekdays': sorted(weekdays),
        'windows': windows,
        'daily_capacity': daily_capacity,
        'cutoff_time': raw['cutoff_time'],
    }


def parse_document(raw):
    """Tolerant read of the stored document; invalid entries are ignored.

    A corrupt entry falls back to the conservative defaults for that city
    instead of crashing checkout or opening an unlimited path.
    """
    try:
        document = json.loads(raw) if isinstance(raw, str) and raw.strip() else {}
    except ValueError:
        return {}
    if not isinstance(document, dict):
        return {}
    result = {}
    for city, settings in document.items():
        name = normalize_city(city)
        if not name:
            continue
        try:
            result[name] = validate_settings(settings)
        except ValueError:
            continue
    return result


def settings_for(document, city):
    """(settings, configured) — defaults when the city has no saved entry."""
    settings = document.get(normalize_city(city))
    if settings is None:
        return copy.deepcopy(DEFAULT_SETTINGS), False
    return copy.deepcopy(settings), True


def riyadh_today(now=None):
    return (now or datetime.now(timezone.utc)).astimezone(RIYADH).date()


def cutoff_datetime(delivery_date, settings):
    """Orders close at cutoff_time Riyadh time on the previous day."""
    return datetime.combine(delivery_date - timedelta(days=1),
                            parse_time(settings['cutoff_time']), tzinfo=RIYADH)


def slot_label(delivery_date, start, end):
    return (f"{WEEKDAY_NAMES_AR[delivery_date.weekday()]} "
            f"{delivery_date.day} {MONTH_NAMES_AR[delivery_date.month - 1]}، "
            f"{start}–{end}")


def _window_status(settings, delivery_date, window, now, day_booked, window_booked):
    if not settings['enabled']:
        return 'disabled'
    if delivery_date.weekday() not in settings['weekdays']:
        return 'unavailable_day'
    if now.astimezone(RIYADH) >= cutoff_datetime(delivery_date, settings):
        return 'cutoff_passed'
    if window_booked >= window['capacity'] or day_booked >= settings['daily_capacity']:
        return 'full'
    return 'available'


def build_options(city, settings, configured, day_booked, window_booked, now=None):
    """Seven Riyadh days of options; counts only, never customer data.

    ``day_booked`` maps ISO date -> active orders; ``window_booked`` maps
    (ISO date, start, end) -> active orders.
    """
    now = now or datetime.now(timezone.utc)
    today = riyadh_today(now)
    days = []
    for offset in range(HORIZON_DAYS):
        current = today + timedelta(days=offset)
        iso = current.isoformat()
        booked_day = day_booked.get(iso, 0)
        windows = []
        for window in settings['windows']:
            booked = window_booked.get((iso, window['start'], window['end']), 0)
            status = _window_status(settings, current, window, now,
                                    booked_day, booked)
            remaining = max(0, min(window['capacity'] - booked,
                                   settings['daily_capacity'] - booked_day))
            windows.append({
                'start': window['start'], 'end': window['end'],
                'capacity': window['capacity'], 'booked': booked,
                'remaining': remaining if status == 'available' else 0,
                'status': status,
                'label': slot_label(current, window['start'], window['end']),
            })
        statuses = [window['status'] for window in windows]
        day_status = ('available' if 'available' in statuses else
                      'full' if 'full' in statuses else statuses[0])
        days.append({
            'date': iso,
            'weekday': current.weekday(),
            'weekday_name': WEEKDAY_NAMES_AR[current.weekday()],
            'is_delivery_day': current.weekday() in settings['weekdays'],
            'status': day_status,
            'daily_capacity': settings['daily_capacity'],
            'booked': booked_day,
            'remaining': max(0, settings['daily_capacity'] - booked_day),
            'windows': windows,
        })
    return {
        'city': normalize_city(city),
        'configured': configured,
        'using_defaults': not configured,
        'schedule_enabled': settings['enabled'],
        'timezone': 'Asia/Riyadh',
        'horizon_days': HORIZON_DAYS,
        'cutoff': {
            'time': settings['cutoff_time'],
            'day_offset': -1,
            'label': f"يُغلق استقبال الطلبات الساعة {settings['cutoff_time']} "
                     'بتوقيت الرياض في مساء اليوم السابق للتوصيل',
        },
        'generated_at': now.astimezone(RIYADH).isoformat(),
        'days': days,
    }


def first_available_slot(settings, now=None):
    """First bookable (date, start, end) ignoring capacity; None if none."""
    options = build_options('', settings, True, {}, {}, now)
    for day in options['days']:
        for window in day['windows']:
            if window['status'] == 'available':
                return day['date'], window['start'], window['end']
    return None


def booked_counts(conn, city, first_date, last_date, *, include_subscriptions=False,
                  exclude_contract_id=None):
    """Active-order counts per day and window inside the caller's transaction.

    With ``include_subscriptions`` (PostgreSQL schemas carrying migration
    006), open subscription deliveries for pending/active contracts count
    against the same city/day/window capacity, so a subscription slot and a
    normal order can never both take the last place.  Skipped, canceled and
    delivered subscription deliveries hold no slot.
    """
    placeholders = ','.join('?' for _ in RELEASED_PAYMENT_STATUSES)
    rows = conn.execute(
        'SELECT delivery_date, delivery_window_start, delivery_window_end, '
        'COUNT(*) AS booked FROM orders WHERE delivery_city=? '
        'AND delivery_date>=? AND delivery_date<=? '
        "AND fulfilment_status<>'canceled' "
        f'AND payment_status NOT IN ({placeholders}) '
        'GROUP BY delivery_date, delivery_window_start, delivery_window_end',
        (normalize_city(city), first_date.isoformat(), last_date.isoformat(),
         *RELEASED_PAYMENT_STATUSES)).fetchall()
    day_booked, window_booked = {}, {}
    for row in rows:
        booked = int(row['booked'])
        day_booked[row['delivery_date']] = day_booked.get(row['delivery_date'], 0) + booked
        key = (row['delivery_date'], row['delivery_window_start'],
               row['delivery_window_end'])
        window_booked[key] = window_booked.get(key, 0) + booked
    if include_subscriptions:
        query = (
            'SELECT d.delivery_date AS delivery_date, '
            'x.window_start AS delivery_window_start, '
            'x.window_end AS delivery_window_end, COUNT(*) AS booked '
            'FROM subscription_deliveries d '
            'JOIN subscription_cycles cy ON cy.id=d.cycle_id '
            'JOIN subscription_contracts c ON c.id=cy.contract_id '
            'JOIN subscription_delivery_details x ON x.delivery_id=d.id '
            'WHERE x.city_name=? AND d.delivery_date>=? AND d.delivery_date<=? '
            "AND d.status IN ('scheduled','preparing','delivering') "
            "AND c.status IN ('pending','active') ")
        params = [normalize_city(city), first_date.isoformat(), last_date.isoformat()]
        if exclude_contract_id:
            query += 'AND c.id<>? '
            params.append(exclude_contract_id)
        query += 'GROUP BY d.delivery_date, x.window_start, x.window_end'
        for row in conn.execute(query, params).fetchall():
            booked = int(row['booked'])
            day_booked[row['delivery_date']] = day_booked.get(row['delivery_date'], 0) + booked
            key = (row['delivery_date'], row['delivery_window_start'],
                   row['delivery_window_end'])
            window_booked[key] = window_booked.get(key, 0) + booked
    return day_booked, window_booked


def options_for(conn, zone, cfg, now=None, *, include_subscriptions=False):
    now = now or datetime.now(timezone.utc)
    document = parse_document(cfg.get(KEY))
    settings, configured = settings_for(document, zone['city'])
    today = riyadh_today(now)
    day_booked, window_booked = booked_counts(
        conn, zone['city'], today, today + timedelta(days=HORIZON_DAYS - 1),
        include_subscriptions=include_subscriptions)
    result = build_options(zone['city'], settings, configured,
                           day_booked, window_booked, now)
    result['zone_id'] = zone['id']
    return result


_REASON_MESSAGES = {
    'disabled': 'التوصيل غير متاح حاليًا لهذه المدينة',
    'unavailable_day': 'لا يوجد توصيل في هذا اليوم لهذه المدينة',
    'cutoff_passed': 'أُغلق استقبال الطلبات لهذا الموعد',
    'full': 'اكتملت سعة هذا الموعد',
    'window_unknown': 'نافذة التوصيل المختارة غير متاحة',
    'outside_horizon': 'اختر موعد توصيل خلال الأيام السبعة القادمة',
    'missing': 'اختر تاريخ ونافذة التوصيل قبل إرسال الطلب',
}


def _nearest_available(options, exclude=None):
    for day in options['days']:
        for window in day['windows']:
            slot = (day['date'], window['start'], window['end'])
            if window['status'] == 'available' and slot != exclude:
                return {'date': day['date'], 'window_start': window['start'],
                        'window_end': window['end'], 'label': window['label']}
    return None


def _reject(reason, options, exclude=None):
    message = _REASON_MESSAGES[reason]
    nearest = _nearest_available(options, exclude)
    if nearest:
        message += f". أقرب موعد متاح: {nearest['label']}"
    raise HTTPException(409, {'code': 'delivery_unavailable', 'reason': reason,
                              'message': message, 'nearest': nearest})


def validate_selection(conn, zone, cfg, delivery_date, window_start, window_end,
                       now=None, *, include_subscriptions=False):
    """Enforce one chosen slot; returns the snapshot stored on the order.

    Runs inside the caller's transaction so the capacity count and the
    order insert are serialized against concurrent checkouts.
    """
    now = now or datetime.now(timezone.utc)
    document = parse_document(cfg.get(KEY))
    settings, configured = settings_for(document, zone['city'])
    today = riyadh_today(now)
    day_booked, window_booked = booked_counts(
        conn, zone['city'], today, today + timedelta(days=HORIZON_DAYS - 1),
        include_subscriptions=include_subscriptions)
    options = build_options(zone['city'], settings, configured,
                            day_booked, window_booked, now)
    if not delivery_date or not window_start or not window_end:
        _reject('missing', options)
    chosen_date = parse_date(delivery_date)
    if chosen_date is None:
        raise HTTPException(400, 'تاريخ التوصيل غير صالح')
    exclude = (delivery_date, window_start, window_end)
    if not settings['enabled']:
        _reject('disabled', options, exclude)
    if chosen_date < today or chosen_date > today + timedelta(days=HORIZON_DAYS - 1):
        _reject('outside_horizon', options, exclude)
    window = next((w for w in settings['windows']
                   if w['start'] == window_start and w['end'] == window_end), None)
    if window is None:
        _reject('window_unknown', options, exclude)
    status = _window_status(
        settings, chosen_date, window, now,
        day_booked.get(delivery_date, 0),
        window_booked.get(exclude, 0))
    if status != 'available':
        _reject(status, options, exclude)
    return {
        'city': normalize_city(zone['city']),
        'date': delivery_date,
        'window_start': window_start,
        'window_end': window_end,
        'label': slot_label(chosen_date, window_start, window_end),
    }


def order_delivery(row):
    """Customer/admin view of the slot snapshot; None for legacy orders."""
    try:
        delivery_date = row['delivery_date']
        start, end, city = (row['delivery_window_start'],
                            row['delivery_window_end'], row['delivery_city'])
    except (KeyError, IndexError, TypeError):
        return None
    parsed = parse_date(delivery_date)
    if parsed is None or not start or not end:
        return None
    return {'city': city, 'date': delivery_date, 'window_start': start,
            'window_end': end, 'label': slot_label(parsed, start, end)}


class WindowEdit(BaseModel):
    start: str = Field(pattern=r'^([01][0-9]|2[0-3]):[0-5][0-9]$')
    end: str = Field(pattern=r'^([01][0-9]|2[0-3]):[0-5][0-9]$')
    capacity: int = Field(ge=1, le=200, strict=True)


class Edit(BaseModel):
    revision: str = Field(max_length=64)
    city: str = Field(min_length=2, max_length=80)
    enabled: bool = True
    weekdays: list[int] = Field(min_length=1, max_length=7)
    windows: list[WindowEdit] = Field(min_length=1, max_length=4)
    daily_capacity: int = Field(ge=1, le=500, strict=True)
    cutoff_time: str = Field(pattern=r'^([01][0-9]|2[0-3]):[0-5][0-9]$')

    @field_validator('city')
    @classmethod
    def city_name(cls, value):
        value = normalize_city(value)
        if len(value) < 2:
            raise ValueError('أدخل اسم المدينة')
        return value

    @model_validator(mode='after')
    def cross_field_rules(self):
        # Reuse the pure validator so admin saves and stored reads agree.
        validate_settings(self.model_dump(exclude={'revision', 'city'}))
        return self

    def settings(self):
        return validate_settings(self.model_dump(exclude={'revision', 'city'}))


def admin_view(conn):
    """Every known city with its saved settings or the shown defaults."""
    document = parse_document(
        (conn.execute('SELECT value FROM config WHERE key=?', (KEY,)).fetchone()
         or {'value': None})['value'])
    revision = config_documents.read(conn, KEY)['revision']
    cities = {}
    for row in conn.execute('SELECT id, city, district, enabled FROM zones'):
        name = normalize_city(row['city'])
        entry = cities.setdefault(name, {'city': name, 'city_id': None,
                                         'city_enabled': None,
                                         'has_districts': False})
        if row['district']:
            entry['has_districts'] = True
        else:
            entry['city_id'] = row['id']
            entry['city_enabled'] = bool(row['enabled'])
    for name in document:
        cities.setdefault(name, {'city': name, 'city_id': None,
                                 'city_enabled': None, 'has_districts': False})
    result = []
    for name in sorted(cities):
        settings, configured = settings_for(document, name)
        result.append({**cities[name], 'configured': configured,
                       'settings': settings})
    return {'revision': revision, 'cities': result,
            'weekday_names': list(WEEKDAY_NAMES_AR),
            'defaults': copy.deepcopy(DEFAULT_SETTINGS)}


def save_settings(conn, edit):
    """Revision-checked save inside the caller's write transaction."""
    document = parse_document(
        (conn.execute('SELECT value FROM config WHERE key=?', (KEY,)).fetchone()
         or {'value': None})['value'])
    before = document.get(edit.city)
    document[edit.city] = edit.settings()
    if not config_documents.replace_items(conn, KEY, document, edit.revision):
        raise HTTPException(409, 'تغيّرت إعدادات التوصيل؛ حدّث القائمة قبل الحفظ')
    return before, document[edit.city]


def rename_city(conn, old_name, new_name, now=None):
    """Move a saved schedule and future open orders to the renamed city.

    Order snapshots for past/closed orders keep the name they were placed
    under; future open orders follow the rename so their capacity keeps
    counting against the same city's schedule.
    """
    old_name, new_name = normalize_city(old_name), normalize_city(new_name)
    if not old_name or old_name == new_name:
        return
    row = conn.execute('SELECT value FROM config WHERE key=?', (KEY,)).fetchone()
    document = parse_document(row['value'] if row else None)
    if old_name in document:
        # An entry already saved under the new name belongs to that city
        # identity and wins; otherwise the schedule follows the rename.
        document.setdefault(new_name, document.pop(old_name))
        if old_name in document:
            del document[old_name]
        config_documents.write_items(conn, KEY, document)
    # Legacy district rows belong to the same city identity and follow it.
    conn.execute("UPDATE zones SET city=? WHERE city=? AND district<>''",
                 (new_name, old_name))
    today = riyadh_today(now).isoformat()
    conn.execute(
        'UPDATE orders SET delivery_city=? WHERE delivery_city=? '
        'AND delivery_date>=? '
        "AND fulfilment_status IN ('new','accepted','preparing','delivering')",
        (new_name, old_name, today))
