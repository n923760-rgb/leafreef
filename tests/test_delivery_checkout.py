"""Delivery schedule enforcement in quote/order creation and admin settings.

The clock is pinned to Wednesday 2026-12-30 10:00 Riyadh: today's slot is
past its Tuesday 20:00 cutoff, Sunday 2027-01-03 is the first default
delivery day, and 2027-01-06 is outside the 7-day horizon.
"""
import asyncio
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest

from app import main as m
from test_checkout import AUTH, client, enable, order  # noqa: F401  (client fixture)

NOW = datetime(2026, 12, 30, 7, 0, tzinfo=timezone.utc)  # 10:00 Riyadh
SUNDAY = '2027-01-03'
SLOT = {'delivery_date': SUNDAY, 'delivery_window_start': '09:00',
        'delivery_window_end': '12:00'}
SLOT2 = {'delivery_date': SUNDAY, 'delivery_window_start': '16:00',
         'delivery_window_end': '19:00'}


@pytest.fixture(autouse=True)
def pinned_clock(monkeypatch):
    monkeypatch.setattr(m, 'delivery_now', lambda: NOW)


def body(zone, phone='0500000001', slot=SLOT, method='bank', **extra):
    return {**order(zone, method), 'phone': phone,
            'request_key': uuid.uuid4().hex, **slot, **extra}


def save_schedule(client, city='أبها', **overrides):
    current = client.get('/api/admin/delivery-schedule', auth=AUTH).json()
    settings = {'enabled': True, 'weekdays': [6, 2],
                'windows': [{'start': '09:00', 'end': '12:00', 'capacity': 10},
                            {'start': '16:00', 'end': '19:00', 'capacity': 10}],
                'daily_capacity': 20, 'cutoff_time': '20:00', **overrides}
    response = client.put('/api/admin/delivery-schedule', auth=AUTH, json={
        'revision': current['revision'], 'city': city, **settings})
    assert response.status_code == 200, response.text
    return response.json()


def test_options_api_seven_days_statuses_and_no_customer_data(client):
    zone = enable(client)
    result = client.get('/api/delivery-options', params={'zone_id': zone})
    assert result.status_code == 200, result.text
    assert result.headers['cache-control'] == 'no-store'
    data = result.json()
    assert data['city'] == 'أبها' and data['using_defaults'] is True
    assert len(data['days']) == 7
    by_date = {day['date']: day for day in data['days']}
    assert by_date['2026-12-30']['status'] == 'cutoff_passed'
    assert by_date['2027-01-01']['status'] == 'unavailable_day'
    assert by_date[SUNDAY]['status'] == 'available'
    assert by_date[SUNDAY]['windows'][0]['remaining'] == 10
    assert 'customer' not in result.text and 'phone' not in result.text
    assert client.get('/api/delivery-options',
                      params={'zone_id': 'missing'}).status_code == 400


def test_create_stores_slot_snapshot_everywhere(client):
    zone = enable(client)
    response = client.post('/api/checkout', json=body(zone))
    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved['delivery'] == {'city': 'أبها', 'date': SUNDAY,
                                 'window_start': '09:00', 'window_end': '12:00',
                                 'label': 'الأحد 3 يناير، 09:00–12:00'}
    tracked = client.get(f"/api/orders/{saved['id']}",
                         params={'token': saved['token']}).json()
    assert tracked['delivery']['label'] == saved['delivery']['label']
    admin = client.get('/api/admin/data', auth=AUTH).json()['orders'][0]
    assert admin['delivery_date'] == SUNDAY
    assert admin['delivery_city'] == 'أبها'
    options = client.get('/api/delivery-options',
                         params={'zone_id': zone}).json()
    sunday = next(d for d in options['days'] if d['date'] == SUNDAY)
    assert sunday['booked'] == 1 and sunday['windows'][0]['remaining'] == 9


def test_quote_validates_supplied_slot_and_reports_required(client):
    zone = enable(client)
    items = [{'id': 'BAS-ONI-150', 'quantity': 1}]
    bare = client.post('/api/checkout/quote', json={'zone_id': zone, 'items': items})
    assert bare.status_code == 200, bare.text
    assert bare.json()['delivery'] == {'required': True, 'selected': None}
    quoted = client.post('/api/checkout/quote',
                         json={'zone_id': zone, 'items': items, **SLOT})
    assert quoted.status_code == 200, quoted.text
    assert quoted.json()['delivery']['selected']['date'] == SUNDAY
    past_cutoff = client.post('/api/checkout/quote', json={
        'zone_id': zone, 'items': items, 'delivery_date': '2026-12-30',
        'delivery_window_start': '09:00', 'delivery_window_end': '12:00'})
    assert past_cutoff.status_code == 409
    assert past_cutoff.json()['detail']['reason'] == 'cutoff_passed'
    assert past_cutoff.json()['detail']['nearest']['date'] == SUNDAY
    # Quoting never reserves capacity.
    options = client.get('/api/delivery-options', params={'zone_id': zone}).json()
    assert next(d for d in options['days'] if d['date'] == SUNDAY)['booked'] == 0


@pytest.mark.parametrize('slot,reason', [
    ({'delivery_date': None, 'delivery_window_start': None,
      'delivery_window_end': None}, 'missing'),
    ({**SLOT, 'delivery_date': '2027-01-01'}, 'unavailable_day'),   # Friday
    ({**SLOT, 'delivery_date': '2026-12-30'}, 'cutoff_passed'),     # today
    ({**SLOT, 'delivery_date': '2027-01-06'}, 'outside_horizon'),   # day 8
    ({**SLOT, 'delivery_window_start': '10:00'}, 'window_unknown'),
])
def test_create_rejects_invalid_slots_with_nearest_alternative(client, slot, reason):
    zone = enable(client)
    payload = body(zone)
    payload.update(slot)
    if slot['delivery_date'] is None:
        for field in slot:
            payload.pop(field)
    response = client.post('/api/checkout', json=payload)
    assert response.status_code == 409, response.text
    detail = response.json()['detail']
    assert detail['code'] == 'delivery_unavailable'
    assert detail['reason'] == reason
    assert detail['nearest']['date'] == SUNDAY
    assert SUNDAY not in detail['message']  # Arabic label, not the ISO date
    assert 'الأحد' in detail['message']
    with m.db() as conn:
        assert conn.execute('SELECT COUNT(*) FROM orders').fetchone()[0] == 0


def test_disabled_schedule_pauses_city_booking(client):
    zone = enable(client)
    save_schedule(client, enabled=False)
    response = client.post('/api/checkout', json=body(zone))
    assert response.status_code == 409
    assert response.json()['detail']['reason'] == 'disabled'
    options = client.get('/api/delivery-options', params={'zone_id': zone}).json()
    assert options['schedule_enabled'] is False
    assert {day['status'] for day in options['days']} == {'disabled'}


def test_window_capacity_full_then_other_window_and_daily_cap(client):
    zone = enable(client)
    save_schedule(client, windows=[
        {'start': '09:00', 'end': '12:00', 'capacity': 1},
        {'start': '16:00', 'end': '19:00', 'capacity': 1}], daily_capacity=20)
    assert client.post('/api/checkout', json=body(zone)).status_code == 200
    full = client.post('/api/checkout', json=body(zone, phone='0500000002'))
    assert full.status_code == 409
    assert full.json()['detail']['reason'] == 'full'
    assert full.json()['detail']['nearest']['window_start'] == '16:00'
    # The other window still has room.
    assert client.post('/api/checkout',
                       json=body(zone, phone='0500000002', slot=SLOT2)).status_code == 200
    # Daily capacity binds even when a window has room.
    save_schedule(client, windows=[
        {'start': '09:00', 'end': '12:00', 'capacity': 10},
        {'start': '16:00', 'end': '19:00', 'capacity': 10}], daily_capacity=2)
    daily_full = client.post('/api/checkout', json=body(zone, phone='0500000003'))
    assert daily_full.status_code == 409
    assert daily_full.json()['detail']['reason'] == 'full'
    assert daily_full.json()['detail']['nearest'] is None


def test_capacity_race_last_slot_sold_once(client):
    zone = enable(client)
    save_schedule(client, windows=[
        {'start': '09:00', 'end': '12:00', 'capacity': 1},
        {'start': '16:00', 'end': '19:00', 'capacity': 1}], daily_capacity=1)
    payloads = [body(zone, phone='0500000011'), body(zone, phone='0500000012')]
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(
            lambda payload: client.post('/api/checkout', json=payload), payloads))
    assert sorted(r.status_code for r in responses) == [200, 409]
    with m.db() as conn:
        assert conn.execute('SELECT COUNT(*) FROM orders').fetchone()[0] == 1


def test_cancel_releases_capacity(client):
    zone = enable(client, 'whatsapp')
    save_schedule(client, windows=[
        {'start': '09:00', 'end': '12:00', 'capacity': 1}], daily_capacity=1)
    saved = client.post('/api/checkout',
                        json=body(zone, method='whatsapp')).json()
    assert client.post('/api/checkout',
                       json=body(zone, phone='0500000002',
                                 method='whatsapp')).status_code == 409
    cancelled = client.put(f"/api/admin/orders/{saved['id']}", auth=AUTH,
                           json={'fulfilment': 'canceled'})
    assert cancelled.status_code == 200, cancelled.text
    assert client.post('/api/checkout',
                       json=body(zone, phone='0500000002',
                                 method='whatsapp')).status_code == 200


def test_unpaid_expiry_releases_capacity(client):
    zone = enable(client)
    save_schedule(client, windows=[
        {'start': '09:00', 'end': '12:00', 'capacity': 1}], daily_capacity=1)
    saved = client.post('/api/checkout', json=body(zone)).json()
    assert client.post('/api/checkout',
                       json=body(zone, phone='0500000002')).status_code == 409
    past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    with m.db() as conn:
        conn.execute('UPDATE orders SET reservation_expires_at=? WHERE id=?',
                     (past, saved['id']))
    result = asyncio.run(m.expire_due_orders())
    assert result['expired'] == 1
    assert client.post('/api/checkout',
                       json=body(zone, phone='0500000002')).status_code == 200


def test_idempotent_replay_survives_full_slot_and_schedule_pause(client):
    zone = enable(client)
    save_schedule(client, windows=[
        {'start': '09:00', 'end': '12:00', 'capacity': 1}], daily_capacity=1)
    payload = body(zone)
    saved = client.post('/api/checkout', json=payload).json()
    save_schedule(client, enabled=False)
    replay = client.post('/api/checkout', json=payload)
    assert replay.status_code == 200, replay.text
    assert replay.json()['id'] == saved['id']
    assert replay.json()['delivery']['date'] == SUNDAY
    changed = client.post('/api/checkout', json={**payload, **SLOT2})
    assert changed.status_code == 409  # same request_key, different slot


def test_legacy_order_without_slot_stays_valid(client):
    zone = enable(client)
    saved = client.post('/api/checkout', json=body(zone)).json()
    with m.db() as conn:
        conn.execute('UPDATE orders SET delivery_date=NULL, '
                     'delivery_window_start=NULL, delivery_window_end=NULL, '
                     'delivery_city=NULL WHERE id=?', (saved['id'],))
    tracked = client.get(f"/api/orders/{saved['id']}",
                         params={'token': saved['token']}).json()
    assert tracked['delivery'] is None
    assert tracked['status'] == 'awaiting_transfer'


def test_admin_schedule_save_audit_revision_and_launch_review(client):
    zone = enable(client)
    assert client.get('/api/admin/delivery-schedule').status_code == 401
    before = client.get('/api/admin/data', auth=AUTH).json()
    assert before['launch_review']['delivery_schedule_saved'] is False
    assert before['launch_review']['cities_using_default_delivery_schedule'] == 1
    entry = next(c for c in before['delivery_schedule']['cities']
                 if c['city'] == 'أبها')
    assert entry['configured'] is False
    assert entry['settings']['daily_capacity'] == 20

    saved = save_schedule(client, daily_capacity=15)
    entry = next(c for c in saved['cities'] if c['city'] == 'أبها')
    assert entry['configured'] is True
    assert entry['settings']['daily_capacity'] == 15
    after = client.get('/api/admin/data', auth=AUTH).json()
    assert after['launch_review']['delivery_schedule_saved'] is True
    audit = [row for row in after['audit']
             if row['action'] == 'delivery_schedule_updated']
    assert len(audit) == 1 and audit[0]['target'] == 'أبها'

    stale = client.put('/api/admin/delivery-schedule', auth=AUTH, json={
        'revision': before['delivery_schedule']['revision'], 'city': 'أبها',
        'enabled': True, 'weekdays': [6],
        'windows': [{'start': '09:00', 'end': '12:00', 'capacity': 5}],
        'daily_capacity': 5, 'cutoff_time': '20:00'})
    assert stale.status_code == 409
    overlap = client.put('/api/admin/delivery-schedule', auth=AUTH, json={
        'revision': saved['revision'], 'city': 'أبها', 'enabled': True,
        'weekdays': [6],
        'windows': [{'start': '09:00', 'end': '12:00', 'capacity': 5},
                    {'start': '11:00', 'end': '13:00', 'capacity': 5}],
        'daily_capacity': 5, 'cutoff_time': '20:00'})
    assert overlap.status_code == 422
    unknown = client.put('/api/admin/delivery-schedule', auth=AUTH, json={
        'revision': saved['revision'], 'city': 'مدينة غير موجودة',
        'enabled': True, 'weekdays': [6],
        'windows': [{'start': '09:00', 'end': '12:00', 'capacity': 5}],
        'daily_capacity': 5, 'cutoff_time': '20:00'})
    assert unknown.status_code == 404


def test_city_rename_moves_schedule_and_future_orders(client):
    enable(client)
    city_id = client.post('/api/admin/cities', auth=AUTH, json={
        'city': 'أبها', 'fee_halalas': 1000, 'enabled': True}).json()['id']
    save_schedule(client, daily_capacity=7)
    saved = client.post('/api/checkout', json=body(city_id)).json()
    renamed = client.put('/api/admin/cities/' + city_id, auth=AUTH, json={
        'city': 'أبها الجديدة', 'fee_halalas': 1000, 'enabled': True})
    assert renamed.status_code == 200, renamed.text
    view = client.get('/api/admin/delivery-schedule', auth=AUTH).json()
    entry = next(c for c in view['cities'] if c['city'] == 'أبها الجديدة')
    assert entry['configured'] is True
    assert entry['settings']['daily_capacity'] == 7
    admin = client.get('/api/admin/data', auth=AUTH).json()['orders'][0]
    assert admin['id'] == saved['id']
    assert admin['delivery_city'] == 'أبها الجديدة'
    options = client.get('/api/delivery-options',
                         params={'zone_id': city_id}).json()
    sunday = next(d for d in options['days'] if d['date'] == SUNDAY)
    assert sunday['booked'] == 1  # capacity followed the rename
