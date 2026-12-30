"""Phase-1 inventory/payment safety regressions. Provider calls are mocked."""
import uuid

from fastapi import HTTPException

from app import main as m
from test_checkout import client, AUTH, enable, order  # noqa: F401  (client fixture)


def key():
    return uuid.uuid4().hex


def body(zone, method='bank', quantity=1, **extra):
    return {**order(zone, method, quantity), 'request_key': key(), **extra}


def set_stock(client, stock, modifiers=None):
    payload = {'options': {'revision': 0, 'stock': stock, 'variants': [],
                           'modifiers': modifiers or []}}
    assert client.put('/api/admin/products/BAS-ONI-150', auth=AUTH, json=payload).status_code == 200


def stock_now(client):
    products = client.get('/api/admin/data', auth=AUTH).json()['products']
    return next(p for p in products if p['id'] == 'BAS-ONI-150')['options']['stock']


MODS = [
    {'id': 'sliced', 'name': 'شرائح', 'extra_halalas': 0, 'enabled': True, 'variant_ids': []},
    {'id': 'cubes', 'name': 'مكعبات', 'extra_halalas': 0, 'enabled': True, 'variant_ids': []},
]


def prep_lines(q1, q2):
    return [
        {'id': 'BAS-ONI-150', 'quantity': q1, 'variant_id': 'default', 'modifier_ids': ['sliced']},
        {'id': 'BAS-ONI-150', 'quantity': q2, 'variant_id': 'default', 'modifier_ids': ['cubes']},
    ]


def test_stock_cannot_be_oversold_across_preparation_methods(client):
    zone = enable(client)
    set_stock(client, 10, MODS)
    over = body(zone, items=prep_lines(6, 6))
    assert client.post('/api/checkout', json=over).status_code == 409
    assert stock_now(client) == 10
    exact = body(zone, items=prep_lines(6, 4))
    assert client.post('/api/checkout', json=exact).status_code == 200
    assert stock_now(client) == 0


def _box_plan(**overrides):
    plan = {
        'id': 'day', 'name': 'بوكس اليوم', 'description': 'بوكس يومي طازج',
        'cadence': 'daily', 'deliveries': 1, 'price_halalas': 3900,
        'delivery_included': False, 'enabled': True, 'purchase_type': 'one_time',
        'contents': [{'product_id': 'BAS-ONI-150', 'variant_id': 'default',
                      'modifier_id': '', 'quantity': 2}],
    }
    plan.update(overrides)
    return plan


BOX_LINE = {'id': 'box-day', 'quantity': 1, 'variant_id': 'default', 'modifier_ids': []}


def test_box_without_defined_contents_is_not_sold(client, monkeypatch):
    zone = enable(client, 'whatsapp')
    monkeypatch.setattr(m.subscriptions, 'cart_box',
                        lambda conn, plan_id: _box_plan(contents=[]))
    assert client.post('/api/checkout/quote',
                       json={'zone_id': zone, 'items': [dict(BOX_LINE)]}).status_code == 409
    assert client.post('/api/checkout',
                       json=body(zone, 'whatsapp', items=[dict(BOX_LINE)])).status_code == 409


def test_box_reserves_contents_and_rejects_when_component_short(client, monkeypatch):
    zone = enable(client, 'whatsapp')
    set_stock(client, 3)
    monkeypatch.setattr(m.subscriptions, 'cart_box', lambda conn, plan_id: _box_plan())
    # Two boxes need 4 onions; only 3 tracked.
    two = body(zone, 'whatsapp', items=[dict(BOX_LINE, quantity=2)])
    assert client.post('/api/checkout', json=two).status_code == 409
    assert stock_now(client) == 3
    one = body(zone, 'whatsapp', items=[dict(BOX_LINE)])
    created = client.post('/api/checkout', json=one)
    assert created.status_code == 200, created.text
    assert stock_now(client) == 1
    # Cancelling the box order returns its reserved contents.
    oid = created.json()['id']
    assert client.put(f'/api/admin/orders/{oid}', auth=AUTH,
                      json={'fulfilment': 'canceled'}).status_code == 200
    assert stock_now(client) == 3


def test_checkout_requires_request_key(client):
    zone = enable(client)
    payload = order(zone)  # legacy helper payload without a key
    payload.pop('request_key', None)
    assert client.post('/api/checkout', json=payload).status_code == 422


def test_idempotent_retry_survives_shop_closure(client):
    zone = enable(client)
    payload = body(zone)
    created = client.post('/api/checkout', json=payload)
    assert created.status_code == 200, created.text
    cfg = {'shop_active': False, 'whatsapp': '966500000000', 'whatsapp_active': True,
           'bank_active': True, 'bank_name': 'تجريبي', 'bank_iban': 'SA0380000000608010167519',
           'bank_owner': 'Leaf reef', 'moyasar_active': False, 'minimum_halalas': 0}
    assert client.put('/api/admin/config', auth=AUTH, json=cfg).status_code == 200
    retry = client.post('/api/checkout', json=payload)
    assert retry.status_code == 200, retry.text
    assert retry.json()['id'] == created.json()['id']


def _coupon(client, code='FREE100', percent=100, maximum_uses=1):
    payload = {'revision': '', 'code': code, 'kind': 'percent', 'percent': percent,
               'enabled': True, 'minimum_halalas': 0, 'maximum_discount_halalas': None,
               'maximum_uses': maximum_uses, 'expires_at': None}
    # Revision is the current document revision; read it from the admin list.
    current = client.get('/api/admin/coupons', auth=AUTH).json()
    payload['revision'] = current['revision']
    assert client.post('/api/admin/coupons', auth=AUTH, json=payload).status_code == 200


def test_zero_total_is_never_sent_to_moyasar(client, monkeypatch):
    zone = enable(client, 'moyasar')
    _coupon(client)
    calls = []

    async def provider(method, path, data=None):
        calls.append((method, path))
        return {'id': 'inv_zero', 'url': 'https://checkout.moyasar.com/invoices/inv_zero'}

    monkeypatch.setattr(m, 'moyasar_call', provider)
    # 100% coupon + free-shipping zone fee is still charged, so use a zero-fee zone.
    assert client.post('/api/admin/cities', auth=AUTH,
                       json={'city': 'خميس مشيط', 'fee_halalas': 1000,
                             'enabled': True}).status_code == 200
    zone2 = client.post('/api/admin/zones', auth=AUTH,
                        json={'city': 'خميس مشيط', 'district': 'الراقي',
                              'fee_halalas': 0, 'enabled': True}).json()['id']
    payload = body(zone2, 'moyasar', coupon_code='FREE100')
    response = client.post('/api/checkout', json=payload)
    assert response.status_code == 409, response.text
    assert calls == []
    assert client.get('/api/admin/data', auth=AUTH).json()['orders'] == []


def test_payment_setup_failed_order_can_be_recovered_and_releases_stock_and_coupon(client, monkeypatch):
    zone = enable(client, 'moyasar')
    set_stock(client, 5)
    _coupon(client, code='HALF50', percent=50, maximum_uses=1)

    async def failing(method, path, data=None):
        if method == 'POST':
            raise HTTPException(502, 'تعذر الاتصال')
        assert method == 'GET' and path.startswith('/invoices?')
        return {'invoices': [], 'meta': {'total_count': 0}}

    monkeypatch.setattr(m, 'moyasar_call', failing)
    payload = body(zone, 'moyasar', quantity=2, coupon_code='HALF50')
    assert client.post('/api/checkout', json=payload).status_code == 502
    assert stock_now(client) == 3
    oid = client.get('/api/admin/data', auth=AUTH).json()['orders'][0]['id']
    # No invoice is linked by metadata: recovery must not guess. The owner
    # first confirms a provider-dashboard check, then cancellation proceeds.
    unconfirmed = client.post(f'/api/admin/orders/{oid}/recover-payment', auth=AUTH, json={})
    assert unconfirmed.status_code == 409
    assert stock_now(client) == 3
    recovered = client.post(f'/api/admin/orders/{oid}/recover-payment', auth=AUTH,
                            json={'confirm_no_provider_invoice': True})
    assert recovered.status_code == 200, recovered.text
    assert stock_now(client) == 5
    saved = client.get('/api/admin/data', auth=AUTH).json()['orders'][0]
    assert saved['fulfilment_status'] == 'canceled'
    assert saved['payment_status'] == 'canceled'
    # The single-use coupon is usable again after proven non-payment.
    monkeypatch.setattr(m, 'moyasar_call',
                        lambda method, path, data=None: _invoice_created())
    again = client.post('/api/checkout', json=body(zone, 'moyasar', quantity=1, coupon_code='HALF50'))
    assert again.status_code == 200, again.text


async def _invoice_created():
    return {'id': 'inv_ok', 'url': 'https://checkout.moyasar.com/invoices/inv_ok'}


def test_orphan_invoice_is_found_by_metadata_and_canceled_at_provider(client, monkeypatch):
    zone = enable(client, 'moyasar')
    set_stock(client, 4)
    state = {'invoice_status': 'initiated'}

    async def provider(method, path, data=None):
        if method == 'POST' and path == '/invoices':
            assert data['metadata'] == {'order_id': data['metadata']['order_id']}
            raise HTTPException(502, 'انقطع الاتصال بعد الإنشاء')
        if method == 'GET' and path.startswith('/invoices?'):
            oid = path.split('=')[-1]
            return {'invoices': [{'id': 'inv_orphan', 'status': state['invoice_status'],
                                  'amount': 1750, 'currency': 'SAR',
                                  'url': 'https://checkout.moyasar.com/invoices/inv_orphan',
                                  'metadata': {'order_id': oid}}],
                    'meta': {'total_count': 1}}
        if method == 'PUT' and path == '/invoices/inv_orphan/cancel':
            state['invoice_status'] = 'canceled'
            return {'id': 'inv_orphan', 'status': 'canceled', 'amount': 1750, 'currency': 'SAR'}
        raise AssertionError((method, path))

    monkeypatch.setattr(m, 'moyasar_call', provider)
    assert client.post('/api/checkout', json=body(zone, 'moyasar')).status_code == 502
    oid = client.get('/api/admin/data', auth=AUTH).json()['orders'][0]['id']
    recovered = client.post(f'/api/admin/orders/{oid}/recover-payment', auth=AUTH, json={})
    assert recovered.status_code == 200, recovered.text
    assert state['invoice_status'] == 'canceled'
    assert stock_now(client) == 4


def test_recovery_refuses_to_cancel_a_paid_orphan_invoice(client, monkeypatch):
    zone = enable(client, 'moyasar')
    set_stock(client, 4)

    async def provider(method, path, data=None):
        if method == 'POST':
            raise HTTPException(502, 'انقطع الاتصال')
        if method == 'GET' and path.startswith('/invoices?'):
            oid = path.split('=')[-1]
            return {'invoices': [{'id': 'inv_paid', 'status': 'paid', 'amount': 1750,
                                  'currency': 'SAR',
                                  'url': 'https://checkout.moyasar.com/invoices/inv_paid',
                                  'metadata': {'order_id': oid}}],
                    'meta': {'total_count': 1}}
        if method == 'GET' and path == '/invoices/inv_paid':
            return {'id': 'inv_paid', 'status': 'paid', 'amount': 1750, 'currency': 'SAR'}
        raise AssertionError((method, path))

    monkeypatch.setattr(m, 'moyasar_call', provider)
    assert client.post('/api/checkout', json=body(zone, 'moyasar')).status_code == 502
    oid = client.get('/api/admin/data', auth=AUTH).json()['orders'][0]['id']
    recovered = client.post(f'/api/admin/orders/{oid}/recover-payment', auth=AUTH, json={})
    assert recovered.status_code == 409, recovered.text
    saved = client.get('/api/admin/data', auth=AUTH).json()['orders'][0]
    assert saved['fulfilment_status'] != 'canceled'
    assert saved['payment_status'] == 'test_paid'
    assert stock_now(client) == 3


def test_payment_mode_is_stored_on_order_not_derived_from_current_key(client, monkeypatch):
    zone = enable(client, 'moyasar')
    remote = {'id': 'inv_mode', 'url': 'https://checkout.moyasar.com/invoices/inv_mode',
              'amount': 1750, 'currency': 'SAR', 'status': 'initiated'}

    async def provider(method, path, data=None):
        if method == 'POST':
            return {'id': remote['id'], 'url': remote['url']}
        return dict(remote)

    monkeypatch.setattr(m, 'moyasar_call', provider)
    created = client.post('/api/checkout', json=body(zone, 'moyasar')).json()
    with m.db() as conn:
        row = conn.execute('SELECT payment_mode FROM orders WHERE id=?', (created['id'],)).fetchone()
    assert row['payment_mode'] == 'test'
    # Rotating to a live key must not turn this test invoice into real payment.
    monkeypatch.setattr(m, 'PAYMENT_KEY', 'sk_live_NOT_REAL')
    remote['status'] = 'paid'
    status = client.get(f"/api/orders/{created['id']}?token={created['token']}").json()
    assert status['status'] == 'test_paid'
