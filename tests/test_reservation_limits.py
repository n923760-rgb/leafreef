"""Approved reservation-expiry and per-phone limit regressions.

Numbers approved by the owner: Moyasar 30 minutes (provider-checked),
bank transfer 3 hours, WhatsApp/manual 2 hours, at most 2 active unpaid
orders and 5 orders per Riyadh day per phone, coupon once per phone by
default. Provider calls are mocked; no real payments.
"""
import asyncio
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException

from app import main as m
from test_checkout import client, AUTH, enable, order  # noqa: F401  (client fixture)
from test_inventory_payment_safety import set_stock, stock_now


def body(zone, method='bank', quantity=1, phone='0500000000', **extra):
    return {**order(zone, method, quantity), 'phone': phone,
            'request_key': uuid.uuid4().hex, **extra}


def create(client, zone, method='bank', phone='0500000000', **extra):
    response = client.post('/api/checkout', json=body(zone, method, phone=phone, **extra))
    assert response.status_code == 200, response.text
    return response.json()


def saved_order(client, oid):
    return next(o for o in client.get('/api/admin/data', auth=AUTH).json()['orders']
                if o['id'] == oid)


def backdate_expiry(oid, minutes_ago=1):
    past = (datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)).isoformat()
    with m.db() as conn:
        conn.execute('UPDATE orders SET reservation_expires_at=? WHERE id=?', (past, oid))


def make_coupon(client, code='ONCE10', percent=10, maximum_uses=None,
                maximum_uses_per_phone=1):
    current = client.get('/api/admin/coupons', auth=AUTH).json()
    payload = {'revision': current['revision'], 'code': code, 'kind': 'percent',
               'percent': percent, 'enabled': True, 'minimum_halalas': 0,
               'maximum_discount_halalas': None, 'maximum_uses': maximum_uses,
               'maximum_uses_per_phone': maximum_uses_per_phone, 'expires_at': None}
    response = client.post('/api/admin/coupons', auth=AUTH, json=payload)
    assert response.status_code == 200, response.text


def save_config(client, **overrides):
    cfg = {'shop_active': True, 'whatsapp': '966500000000', 'whatsapp_active': True,
           'bank_active': True, 'bank_name': 'تجريبي', 'bank_iban': 'SA0380000000608010167519',
           'bank_owner': 'Leaf reef', 'moyasar_active': True, 'minimum_halalas': 0,
           **overrides}
    response = client.put('/api/admin/config', auth=AUTH, json=cfg)
    assert response.status_code == 200, response.text


def test_default_deadlines_per_method_are_stored_and_shown_to_customer(client, monkeypatch):
    zone = enable(client, 'moyasar')

    async def provider(method, path, data=None):
        if method == 'POST':
            return {'id': 'inv_deadline', 'url': 'https://checkout.moyasar.com/invoices/inv_deadline'}
        return {'id': 'inv_deadline', 'amount': 1750, 'currency': 'SAR', 'status': 'initiated'}

    monkeypatch.setattr(m, 'moyasar_call', provider)
    cases = [('moyasar', '0500000001', 30), ('bank', '0500000002', 180),
             ('whatsapp', '0500000003', 120)]
    for method, phone, minutes in cases:
        created = create(client, zone, method, phone=phone)
        row = saved_order(client, created['id'])
        created_at = datetime.fromisoformat(row['created'])
        expires_at = datetime.fromisoformat(row['reservation_expires_at'])
        assert abs((expires_at - created_at).total_seconds() - minutes * 60) < 5
        assert created['reservation_expires_at'] == row['reservation_expires_at']
        status = client.get(f"/api/orders/{created['id']}?token={created['token']}").json()
        assert status['reservation_expires_at'] == row['reservation_expires_at']


def test_bank_and_whatsapp_expiry_release_stock_and_coupon(client):
    zone = enable(client)
    set_stock(client, 5)
    make_coupon(client)
    bank = create(client, zone, 'bank', quantity=2, coupon_code='ONCE10')
    assert stock_now(client) == 3
    backdate_expiry(bank['id'])
    status = client.get(f"/api/orders/{bank['id']}?token={bank['token']}").json()
    assert status['fulfilment'] == 'canceled'
    assert status['status'] == 'canceled'
    assert status['reservation_expires_at'] is None
    assert stock_now(client) == 5
    # The released coupon use is available to the same phone again.
    again = create(client, zone, 'whatsapp', phone='966500000000', coupon_code='ONCE10')
    backdate_expiry(again['id'])
    result = asyncio.run(m.expire_due_orders())
    assert result['expired'] >= 1
    assert saved_order(client, again['id'])['fulfilment_status'] == 'canceled'
    assert stock_now(client) == 5


def test_moyasar_expiry_checks_provider_and_cancels_unpaid_invoice(client, monkeypatch):
    zone = enable(client, 'moyasar')
    set_stock(client, 4)
    make_coupon(client)
    state = {'status': 'initiated', 'canceled': False}

    async def provider(method, path, data=None):
        if method == 'POST':
            return {'id': 'inv_exp', 'url': 'https://checkout.moyasar.com/invoices/inv_exp'}
        if method == 'PUT' and path == '/invoices/inv_exp/cancel':
            state['canceled'] = True
            state['status'] = 'canceled'
            return {'id': 'inv_exp', 'amount': 1695, 'currency': 'SAR', 'status': 'canceled'}
        return {'id': 'inv_exp', 'amount': 1695, 'currency': 'SAR', 'status': state['status']}

    monkeypatch.setattr(m, 'moyasar_call', provider)
    created = create(client, zone, 'moyasar', coupon_code='ONCE10')
    assert stock_now(client) == 3
    backdate_expiry(created['id'])
    status = client.get(f"/api/orders/{created['id']}?token={created['token']}").json()
    assert state['canceled'] is True
    assert status['fulfilment'] == 'canceled'
    assert stock_now(client) == 4
    # Coupon released: same phone may use it on a fresh order.
    create(client, zone, 'bank', coupon_code='ONCE10')


def test_moyasar_expiry_never_cancels_paid_or_unverifiable_invoice(client, monkeypatch):
    zone = enable(client, 'moyasar')
    remote = {'status': 'initiated'}

    async def provider(method, path, data=None):
        if method == 'POST':
            return {'id': 'inv_paid_exp', 'url': 'https://checkout.moyasar.com/invoices/inv_paid_exp'}
        if remote['status'] == 'error':
            raise HTTPException(502, 'تعذر الاتصال')
        return {'id': 'inv_paid_exp', 'amount': 1750, 'currency': 'SAR',
                'status': remote['status']}

    monkeypatch.setattr(m, 'moyasar_call', provider)
    created = create(client, zone, 'moyasar')
    backdate_expiry(created['id'])
    remote['status'] = 'error'
    status = client.get(f"/api/orders/{created['id']}?token={created['token']}").json()
    # Provider unverifiable: no guessing, order stays awaiting payment.
    assert status['status'] == 'awaiting_payment'
    assert status['fulfilment'] == 'new'
    remote['status'] = 'paid'
    # Clear the retry backoff the failed check recorded, then re-check.
    with m.db() as conn:
        conn.execute('UPDATE orders SET reservation_expiry_retry_at=NULL WHERE id=?',
                     (created['id'],))
    status = client.get(f"/api/orders/{created['id']}?token={created['token']}").json()
    assert status['status'] == 'test_paid'
    assert status['fulfilment'] == 'new'
    assert status['reservation_expires_at'] is None


def test_paid_and_owner_confirmed_orders_never_expire(client):
    zone = enable(client)
    bank = create(client, zone, 'bank', phone='0500000011')
    assert client.put(f"/api/admin/orders/{bank['id']}", auth=AUTH,
                      json={'fulfilment': 'accepted', 'verify_bank_transfer': True}).status_code == 200
    backdate_expiry(bank['id'])
    status = client.get(f"/api/orders/{bank['id']}?token={bank['token']}").json()
    assert status['status'] == 'paid'
    assert status['fulfilment'] == 'accepted'

    whatsapp = create(client, zone, 'whatsapp', phone='0500000012')
    assert client.put(f"/api/admin/orders/{whatsapp['id']}", auth=AUTH,
                      json={'fulfilment': 'accepted'}).status_code == 200
    backdate_expiry(whatsapp['id'])
    status = client.get(f"/api/orders/{whatsapp['id']}?token={whatsapp['token']}").json()
    assert status['fulfilment'] == 'accepted'
    assert status['reservation_expires_at'] is None


def test_owner_can_extend_reservation_from_admin(client):
    zone = enable(client)
    created = create(client, zone, 'whatsapp')
    before = datetime.fromisoformat(saved_order(client, created['id'])['reservation_expires_at'])
    response = client.post(f"/api/admin/orders/{created['id']}/extend-reservation",
                           auth=AUTH, json={'minutes': 60})
    assert response.status_code == 200, response.text
    after = datetime.fromisoformat(response.json()['reservation_expires_at'])
    assert after - before == timedelta(minutes=60)
    # Even after the original deadline passes, the extension holds.
    with m.db() as conn:
        conn.execute('UPDATE orders SET reservation_expires_at=? WHERE id=?',
                     ((datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat(),
                      created['id']))
    status = client.get(f"/api/orders/{created['id']}?token={created['token']}").json()
    assert status['fulfilment'] == 'new'


def test_active_unpaid_limit_per_phone_across_formats(client):
    zone = enable(client)
    first = create(client, zone, 'bank', phone='0500000000')
    create(client, zone, 'whatsapp', phone='+966 50 000 0000')
    third = client.post('/api/checkout', json=body(zone, 'bank', phone='966500000000'))
    assert third.status_code == 409, third.text
    assert 'طلبان' in third.json()['detail'] or 'غير مدفوع' in third.json()['detail']
    # Cancelling one frees an active slot (and its coupon, covered elsewhere).
    assert client.put(f"/api/admin/orders/{first['id']}", auth=AUTH,
                      json={'fulfilment': 'canceled'}).status_code == 200
    create(client, zone, 'bank', phone='00966500000000')


def test_daily_limit_per_phone_uses_riyadh_day(client):
    zone = enable(client)
    # Five orders earlier today (Riyadh), each cancelled so the active
    # limit never interferes; the daily total still counts them.
    for _ in range(5):
        created = create(client, zone, 'bank')
        assert client.put(f"/api/admin/orders/{created['id']}", auth=AUTH,
                          json={'fulfilment': 'canceled'}).status_code == 200
    sixth = client.post('/api/checkout', json=body(zone, 'bank'))
    assert sixth.status_code == 409, sixth.text
    # Move those orders to yesterday in Riyadh (21:00 UTC is midnight Riyadh):
    # a fresh order today is allowed again.
    yesterday_riyadh = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    with m.db() as conn:
        conn.execute('UPDATE orders SET created=?', (yesterday_riyadh,))
    create(client, zone, 'bank')


def test_coupon_once_per_phone_by_default_and_released_on_cancel(client):
    zone = enable(client)
    make_coupon(client)
    first = create(client, zone, 'bank', coupon_code='ONCE10')
    second = client.post('/api/checkout',
                         json=body(zone, 'whatsapp', phone='966500000000',
                                   coupon_code='ONCE10'))
    assert second.status_code == 409, second.text
    # Another phone may still use the same coupon.
    create(client, zone, 'bank', phone='0500000099', coupon_code='ONCE10')
    # Cancelling the first order releases its use for that phone.
    assert client.put(f"/api/admin/orders/{first['id']}", auth=AUTH,
                      json={'fulfilment': 'canceled'}).status_code == 200
    create(client, zone, 'bank', coupon_code='ONCE10')


def test_coupon_per_phone_limit_is_editable_per_coupon(client):
    zone = enable(client)
    make_coupon(client, code='TWICE10', maximum_uses_per_phone=2)
    for _ in range(2):
        created = create(client, zone, 'bank', coupon_code='TWICE10')
        # Pay each so the active-unpaid limit does not mask the coupon rule;
        # paid uses still count toward the per-phone coupon limit.
        assert client.put(f"/api/admin/orders/{created['id']}", auth=AUTH,
                          json={'fulfilment': 'accepted',
                                'verify_bank_transfer': True}).status_code == 200
    third = client.post('/api/checkout', json=body(zone, 'bank', coupon_code='TWICE10'))
    assert third.status_code == 409, third.text


def test_numbers_are_configurable_from_settings(client):
    zone = enable(client)
    save_config(client, reservation_expiry_bank_minutes=45,
                max_active_unpaid_orders_per_phone=1,
                max_orders_per_phone_per_day=3)
    created = create(client, zone, 'bank')
    row = saved_order(client, created['id'])
    delta = (datetime.fromisoformat(row['reservation_expires_at'])
             - datetime.fromisoformat(row['created'])).total_seconds()
    assert abs(delta - 45 * 60) < 5
    second = client.post('/api/checkout', json=body(zone, 'whatsapp'))
    assert second.status_code == 409, second.text
    cfg = client.get('/api/admin/data', auth=AUTH).json()['config']
    assert cfg['reservation_expiry_bank_minutes'] == '45'
    assert cfg['max_active_unpaid_orders_per_phone'] == '1'
    assert cfg['max_orders_per_phone_per_day'] == '3'
