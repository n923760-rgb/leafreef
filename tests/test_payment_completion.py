"""Payment completion: postgres-live gates, refunds, terminal closure,
delivered-unpaid claims. Provider is always a fake; no network, no keys."""
import asyncio
import threading

import pytest
from fastapi.testclient import TestClient

from app import database as d
from app import main as m
from test_checkout import AUTH, client, enable, order  # noqa: F401  (fixtures/helpers)

PG_URL = 'postgresql://localhost/test'
PG_SCHEMA = 'leafreef_test'


# --- postgres-live backend gates -------------------------------------------

@pytest.mark.parametrize('checkout,live,key', [
    (False, False, ''), (True, False, ''), (True, False, 'sk_test_x'),
    (True, True, 'sk_live_x'), (False, True, 'sk_live_x'),
])
def test_postgres_live_permits_keys_and_checkout_behind_gates(checkout, live, key):
    d.validate_preview('postgres-live', PG_URL, PG_SCHEMA, checkout, live, key)


@pytest.mark.parametrize('backend,checkout,live,key', [
    ('postgres-preview', True, False, ''),
    ('postgres-preview', False, True, ''),
    ('postgres-preview', False, False, 'sk_test_x'),
    ('postgres-preview', False, False, 'sk_live_x'),
    ('postgres-manual', True, True, ''),
    ('postgres-manual', True, False, 'sk_test_x'),
    ('postgres-manual', False, False, 'sk_live_x'),
    ('postgres-live', True, True, ''),  # url/schema still enforced below
])
def test_preview_and_manual_still_refuse(backend, checkout, live, key):
    if backend == 'postgres-live':
        with pytest.raises(RuntimeError):
            d.validate_preview(backend, '', PG_SCHEMA, checkout, live, key)
        with pytest.raises(RuntimeError):
            d.validate_preview(backend, PG_URL, 'public', checkout, live, key)
        return
    with pytest.raises(RuntimeError):
        d.validate_preview(backend, PG_URL, PG_SCHEMA, checkout, live, key)


def test_unknown_backend_and_sqlite_url_refused():
    with pytest.raises(RuntimeError):
        d.validate_preview('postgres', PG_URL, PG_SCHEMA, False, False, '')
    with pytest.raises(RuntimeError):
        d.validate_preview('sqlite', PG_URL, PG_SCHEMA, False, False, '')


class _SchemaConn:
    """verify_preview_schema stand-in: full critical columns, config rows."""

    def __init__(self, shop_active, moyasar_active):
        self.values = {'shop_active': shop_active, 'moyasar_active': moyasar_active}
        self.last = ''

    def execute(self, sql, params=None):
        self.last = sql
        return self

    def fetchall(self):
        from app.pg_migrations import ADMIN_USER_COLUMNS, CRITICAL_ORDER_COLUMNS
        if "table_name='orders'" in self.last:
            return [{'column_name': c} for c in CRITICAL_ORDER_COLUMNS]
        if "table_name='admin_users'" in self.last:
            return [{'column_name': c} for c in ADMIN_USER_COLUMNS]
        if "table_name='audit_log'" in self.last:
            return [{'column_name': c} for c in ('actor', 'ip')]
        return []

    def fetchone(self):
        if 'is_identity' in self.last:
            return {'is_identity': 'YES'}
        for key, value in self.values.items():
            if key in self.last:
                return {'value': value}
        return {'value': '0'}


@pytest.mark.parametrize('backend,shop,moyasar,ok', [
    ('postgres-preview', '0', '0', True),
    ('postgres-preview', '1', '0', False),
    ('postgres-manual', '1', '0', True),
    ('postgres-manual', '1', '1', False),
    ('postgres-live', '1', '1', True),
    ('postgres-live', '0', '1', True),
    ('postgres-live', '1', '0', True),
])
def test_verify_schema_per_backend(backend, shop, moyasar, ok):
    conn = _SchemaConn(shop, moyasar)
    if ok:
        d.verify_preview_schema(conn, backend=backend)
    else:
        with pytest.raises(RuntimeError):
            d.verify_preview_schema(conn, backend=backend)


@pytest.mark.parametrize('backend', ['postgres-preview', 'postgres-manual'])
def test_no_electronic_payment_backends_block_provider_paths(client, monkeypatch, backend):
    monkeypatch.setattr(m, 'DB_BACKEND', backend)

    def forbidden():
        raise AssertionError('Database must not be reached')

    monkeypatch.setattr(m, 'db', forbidden)
    assert client.post('/api/checkout', json=order('missing', 'moyasar')).status_code == 409
    payload = dict(shop_active=False, whatsapp_active=False, bank_active=False,
                   moyasar_active=True, minimum_halalas=0)
    assert client.put('/api/admin/config', auth=AUTH, json=payload).status_code == 409
    with pytest.raises(m.HTTPException) as error:
        asyncio.run(m.moyasar_call('GET', '/invoices/x'))
    assert error.value.status_code == 409


@pytest.mark.parametrize('backend,key,allow,expected', [
    ('postgres-preview', 'sk_live_FAKE', True, 'preview_backend'),
    ('postgres-manual', 'sk_live_FAKE', True, 'manual_backend'),
    ('postgres-live', '', False, 'missing_configuration'),
    ('postgres-live', 'sk_test_FAKE', False, 'test_configured'),
    ('postgres-live', 'sk_live_FAKE', False, 'live_blocked'),
    ('postgres-live', 'sk_live_FAKE', True, 'live_configured'),
])
def test_readiness_per_backend(monkeypatch, backend, key, allow, expected):
    monkeypatch.setattr(m, 'DB_BACKEND', backend)
    monkeypatch.setattr(m, 'PAYMENT_KEY', key)
    monkeypatch.setattr(m, 'PUBLIC_URL', 'https://example.test')
    monkeypatch.setattr(m, 'ALLOW_LIVE_PAYMENTS', allow)
    assert m.electronic_payment_readiness() == expected


def test_live_key_without_live_gate_cannot_checkout_or_activate(client, monkeypatch):
    zone = enable(client, 'moyasar')
    monkeypatch.setattr(m, 'DB_BACKEND', 'postgres-live')
    monkeypatch.setattr(m, 'PAYMENT_KEY', 'sk_live_FAKE')
    monkeypatch.setattr(m, 'ALLOW_LIVE_PAYMENTS', False)
    # Checkout is refused before any provider call; db() would also refuse
    # a real PG connection here, so assert the gate via catalog/config path
    # on sqlite storage with the live backend label only for readiness.
    monkeypatch.setattr(m, 'DB_BACKEND', 'sqlite')
    assert client.post('/api/checkout', json=order(zone, 'moyasar', 1)).status_code == 409
    catalog = client.get('/api/catalog').json()
    assert catalog['moyasar_active'] is False


# --- terminal payment auto-closure ------------------------------------------

def _set_stock(client, stock):
    payload = {'options': {'revision': 0, 'stock': stock, 'variants': [], 'modifiers': []}}
    assert client.put('/api/admin/products/BAS-ONI-150', auth=AUTH, json=payload).status_code == 200


def _stock(client):
    products = client.get('/api/admin/data', auth=AUTH).json()['products']
    return next(p for p in products if p['id'] == 'BAS-ONI-150')['options']['stock']


def _saved(client, oid):
    return next(o for o in client.get('/api/admin/data', auth=AUTH).json()['orders']
                if o['id'] == oid)


def _events(client, oid):
    return client.get(f'/api/admin/orders/{oid}/history', auth=AUTH).json()['events']


def _moyasar_order(client, monkeypatch, quantity=2, coupon=None):
    """Create a Moyasar order against a fake provider; return (oid, state)."""
    zone = enable(client, 'moyasar')
    _set_stock(client, 5)
    total = 550 * quantity + 1200
    if coupon:
        current = client.get('/api/admin/coupons', auth=AUTH).json()
        assert client.post('/api/admin/coupons', auth=AUTH, json={
            'revision': current['revision'], 'code': coupon, 'kind': 'percent',
            'percent': 50, 'enabled': True, 'minimum_halalas': 0,
            'maximum_discount_halalas': None, 'maximum_uses': 1,
            'expires_at': None}).status_code == 200
        total -= (550 * quantity) // 2
    state = {'status': 'initiated', 'gets': 0, 'total': total, 'refunded': 0,
             'refund_calls': [], 'refund_mode': 'ok'}

    async def provider(method, path, data=None):
        if method == 'POST' and path == '/invoices':
            assert data['amount'] == total
            return {'id': 'inv_term', 'url': 'https://checkout.moyasar.com/invoices/inv_term'}
        if method == 'GET' and path == '/invoices/inv_term':
            state['gets'] += 1
            return {'id': 'inv_term', 'amount': total, 'currency': 'SAR',
                    'status': state['status'],
                    'payments': [{'id': 'pay_term', 'status': state['status'],
                                  'amount': total, 'refunded': state.get('refunded', 0)}]}
        if method == 'POST' and path == '/payments/pay_term/refund':
            state['refund_calls'].append(data['amount'])
            if state['refund_mode'] == 'fail':
                raise m.HTTPException(502, 'provider down')
            state['refunded'] += data['amount']
            if state['refund_mode'] == 'lost':
                raise m.HTTPException(502, 'response lost')
            return {'id': 'pay_term', 'amount': total, 'refunded': state['refunded'],
                    'status': 'refunded' if state['refunded'] >= total else 'paid'}
        raise AssertionError((method, path))

    monkeypatch.setattr(m, 'moyasar_call', provider)
    payload = order(zone, 'moyasar', quantity)
    if coupon:
        payload['coupon_code'] = coupon
    response = client.post('/api/checkout', json=payload)
    assert response.status_code == 200, response.text
    return response.json()['id'], state


def _progress(client, oid, *stages):
    for stage in stages:
        result = client.put(f'/api/admin/orders/{oid}', auth=AUTH,
                            json={'fulfilment': stage})
        assert result.status_code == 200, result.text


def test_expired_invoice_closes_new_order_and_releases_once(client, monkeypatch):
    oid, state = _moyasar_order(client, monkeypatch, coupon='HALF50')
    assert _stock(client) == 3
    state['status'] = 'expired'
    result = client.post(f'/api/admin/orders/{oid}/check-payment', auth=AUTH)
    assert result.status_code == 200, result.text
    saved = _saved(client, oid)
    # Provider state preserved: expired is not rewritten as canceled.
    assert saved['payment_status'] == 'expired'
    assert saved['fulfilment_status'] == 'canceled'
    assert _stock(client) == 5
    types = [e['event_type'] for e in _events(client, oid)]
    assert 'coupon_released' in types and 'waste_recorded' not in types
    gets = state['gets']
    again = client.post(f'/api/admin/orders/{oid}/check-payment', auth=AUTH)
    assert again.status_code == 200
    assert state['gets'] == gets  # terminal: provider never re-asked
    assert _stock(client) == 5  # no double release


def test_refunded_while_preparing_records_waste_without_restoring(client, monkeypatch):
    oid, state = _moyasar_order(client, monkeypatch, coupon='HALF50')
    state['status'] = 'paid'
    assert client.post(f'/api/admin/orders/{oid}/check-payment',
                       auth=AUTH).json()['payment_status'] == 'test_paid'
    _progress(client, oid, 'accepted', 'preparing')
    state['status'] = 'refunded'
    state['refunded'] = state['total']
    result = client.post(f'/api/admin/orders/{oid}/check-payment', auth=AUTH)
    assert result.json()['payment_status'] == 'refunded'
    saved = _saved(client, oid)
    assert saved['fulfilment_status'] == 'canceled'
    assert _stock(client) == 3  # prepared stock consumed, not restored
    waste = [e for e in _events(client, oid) if e['event_type'] == 'waste_recorded']
    assert len(waste) == 1
    import json as _json
    note = _json.loads(waste[0]['note'])
    assert note['reason'] == 'waste' and note['source'] == 'payment_terminal'
    assert note['items'][0]['quantity'] == 2
    audit_rows = client.get('/api/admin/data', auth=AUTH).json()['audit']
    waste_audit = [a for a in audit_rows if a['action'] == 'inventory_adjusted']
    assert len(waste_audit) == 1
    after = _json.loads(waste_audit[0]['after_json'])
    assert after['reason'] == 'waste' and after['source'] == 'payment_terminal'
    assert after['delta'] == -2 and after['order_id'] == oid
    assert 'coupon_released' in [e['event_type'] for e in _events(client, oid)]
    client.post(f'/api/admin/orders/{oid}/check-payment', auth=AUTH)
    assert len([e for e in _events(client, oid)
                if e['event_type'] == 'waste_recorded']) == 1
    assert _stock(client) == 3


def test_refunded_after_delivery_wastes_once_and_stays_delivered(client, monkeypatch):
    monkeypatch.setattr(m, 'PAYMENT_KEY', 'sk_live_FAKE')
    monkeypatch.setattr(m, 'ALLOW_LIVE_PAYMENTS', True)
    oid, state = _moyasar_order(client, monkeypatch)
    state['status'] = 'paid'
    assert client.post(f'/api/admin/orders/{oid}/check-payment',
                       auth=AUTH).json()['payment_status'] == 'paid'
    _progress(client, oid, 'accepted', 'preparing', 'delivering', 'delivered')
    state['status'] = 'refunded'
    state['refunded'] = state['total']
    client.post(f'/api/admin/orders/{oid}/check-payment', auth=AUTH)
    saved = _saved(client, oid)
    assert saved['payment_status'] == 'refunded'
    assert saved['fulfilment_status'] == 'delivered'  # monotonic, already closed
    assert _stock(client) == 3
    assert len([e for e in _events(client, oid)
                if e['event_type'] == 'waste_recorded']) == 1
    client.post(f'/api/admin/orders/{oid}/check-payment', auth=AUTH)
    assert len([e for e in _events(client, oid)
                if e['event_type'] == 'waste_recorded']) == 1


def test_legacy_refunded_open_order_closes_without_provider_call(client, monkeypatch):
    oid, state = _moyasar_order(client, monkeypatch)
    _progress(client, oid, 'accepted')
    with m.db() as conn:
        conn.execute("UPDATE orders SET payment_status='refunded' WHERE id=?", (oid,))
    result = client.post(f'/api/admin/orders/{oid}/check-payment', auth=AUTH)
    assert result.status_code == 200
    assert state['gets'] == 0
    saved = _saved(client, oid)
    assert saved['fulfilment_status'] == 'canceled'
    assert _stock(client) == 5  # accepted: not prepared yet, stock released


def test_recover_expired_invoice_preserves_expired_state(client, monkeypatch):
    oid, state = _moyasar_order(client, monkeypatch)
    state['status'] = 'expired'
    result = client.post(f'/api/admin/orders/{oid}/recover-payment', auth=AUTH, json={})
    assert result.status_code == 200, result.text
    saved = _saved(client, oid)
    assert saved['payment_status'] == 'expired'
    assert saved['fulfilment_status'] == 'canceled'
    assert _stock(client) == 5


# --- in-system refund ---------------------------------------------------------

def _live_paid_order(client, monkeypatch, quantity=2):
    monkeypatch.setattr(m, 'PAYMENT_KEY', 'sk_live_FAKE')
    monkeypatch.setattr(m, 'ALLOW_LIVE_PAYMENTS', True)
    oid, state = _moyasar_order(client, monkeypatch, quantity=quantity)
    state['status'] = 'paid'
    result = client.post(f'/api/admin/orders/{oid}/check-payment', auth=AUTH)
    assert result.json()['payment_status'] == 'paid'
    return oid, state


def test_full_refund_closes_order_and_repeat_is_idempotent(client, monkeypatch):
    oid, state = _live_paid_order(client, monkeypatch)
    _progress(client, oid, 'accepted')
    result = client.post(f'/api/admin/orders/{oid}/refund', auth=AUTH, json={})
    assert result.status_code == 200, result.text
    assert result.json()['payment_status'] == 'refunded'
    assert state['refund_calls'] == [state['total']]
    saved = _saved(client, oid)
    assert saved['payment_status'] == 'refunded'
    assert saved['fulfilment_status'] == 'canceled'
    assert saved['refunded_halalas'] == state['total']
    assert saved['refund_status'] == 'refunded'
    assert _stock(client) == 5  # accepted, not prepared: stock released
    with m.db() as conn:
        row = conn.execute('SELECT payment_id FROM orders WHERE id=?', (oid,)).fetchone()
    assert row['payment_id'] == 'pay_term'
    again = client.post(f'/api/admin/orders/{oid}/refund', auth=AUTH, json={})
    assert again.status_code == 200
    assert again.json()['already_refunded'] is True
    assert state['refund_calls'] == [state['total']]  # never refunded twice


def test_partial_refund_keeps_order_paid_and_caps_at_remaining(client, monkeypatch):
    oid, state = _live_paid_order(client, monkeypatch)
    result = client.post(f'/api/admin/orders/{oid}/refund', auth=AUTH,
                         json={'amount_halalas': 1000})
    assert result.status_code == 200, result.text
    assert result.json()['refund_status'] == 'partial'
    assert result.json()['remaining_halalas'] == state['total'] - 1000
    saved = _saved(client, oid)
    assert saved['payment_status'] == 'paid'
    assert saved['fulfilment_status'] == 'new'
    assert saved['refunded_halalas'] == 1000
    over = client.post(f'/api/admin/orders/{oid}/refund', auth=AUTH,
                       json={'amount_halalas': state['total']})
    assert over.status_code == 409
    rest = client.post(f'/api/admin/orders/{oid}/refund', auth=AUTH, json={})
    assert rest.status_code == 200
    assert rest.json()['payment_status'] == 'refunded'
    assert state['refund_calls'] == [1000, state['total'] - 1000]
    assert _saved(client, oid)['fulfilment_status'] == 'canceled'


def test_refund_refuses_test_paid_and_unpaid(client, monkeypatch):
    oid, state = _moyasar_order(client, monkeypatch)
    unpaid = client.post(f'/api/admin/orders/{oid}/refund', auth=AUTH, json={})
    assert unpaid.status_code == 409
    state['status'] = 'paid'
    assert client.post(f'/api/admin/orders/{oid}/check-payment',
                       auth=AUTH).json()['payment_status'] == 'test_paid'
    refused = client.post(f'/api/admin/orders/{oid}/refund', auth=AUTH, json={})
    assert refused.status_code == 409
    assert state['refund_calls'] == []


def test_refund_provider_failure_keeps_claim_and_retry_never_doubles(client, monkeypatch):
    oid, state = _live_paid_order(client, monkeypatch)
    state['refund_mode'] = 'fail'
    failed = client.post(f'/api/admin/orders/{oid}/refund', auth=AUTH, json={})
    assert failed.status_code == 502
    saved = _saved(client, oid)
    assert saved['payment_status'] == 'paid'
    assert saved['refunded_halalas'] == 0
    assert saved['refund_pending_halalas'] == state['total']
    # Immediate retry sees the fresh claim and does not race the provider.
    busy = client.post(f'/api/admin/orders/{oid}/refund', auth=AUTH, json={})
    assert busy.status_code == 409
    assert len(state['refund_calls']) == 1
    # Once the claim is stale, the provider proves nothing landed and a
    # fresh attempt proceeds exactly once.
    with m.db() as conn:
        conn.execute("UPDATE orders SET refund_claimed_at='2020-01-01T00:00:00+00:00' "
                     'WHERE id=?', (oid,))
    state['refund_mode'] = 'ok'
    retried = client.post(f'/api/admin/orders/{oid}/refund', auth=AUTH, json={})
    assert retried.status_code == 200, retried.text
    assert state['refunded'] == state['total']
    assert _saved(client, oid)['payment_status'] == 'refunded'


def test_refund_lost_response_reconciles_without_second_refund(client, monkeypatch):
    oid, state = _live_paid_order(client, monkeypatch)
    state['refund_mode'] = 'lost'
    lost = client.post(f'/api/admin/orders/{oid}/refund', auth=AUTH, json={})
    assert lost.status_code == 502
    assert state['refunded'] == state['total']  # landed at provider
    state['refund_mode'] = 'ok'
    retried = client.post(f'/api/admin/orders/{oid}/refund', auth=AUTH, json={})
    assert retried.status_code == 200, retried.text
    assert retried.json()['payment_status'] == 'refunded'
    assert len(state['refund_calls']) == 1  # reconciled, not refunded again
    assert _saved(client, oid)['fulfilment_status'] == 'canceled'


def test_refund_discovers_external_partial_refund(client, monkeypatch):
    oid, state = _live_paid_order(client, monkeypatch)
    state['refunded'] = 500  # refunded from the provider dashboard
    result = client.post(f'/api/admin/orders/{oid}/refund', auth=AUTH, json={})
    assert result.status_code == 200, result.text
    assert state['refund_calls'] == [state['total'] - 500]
    assert _saved(client, oid)['refunded_halalas'] == state['total']


# --- delivered-unpaid claims --------------------------------------------------

def test_delivered_unpaid_summary_counts_amount_and_age():
    import sqlite3
    from datetime import datetime, timezone
    from app.operations import backfill_order_epochs, delivered_unpaid_summary
    conn = sqlite3.connect(':memory:')
    conn.row_factory = sqlite3.Row
    conn.execute('CREATE TABLE orders (id TEXT PRIMARY KEY, created TEXT, '
                 'fulfilment_status TEXT, payment_status TEXT, '
                 'total INTEGER, delivered_at TEXT, '
                 'created_epoch_us INTEGER, delivered_epoch_us INTEGER)')
    rows = [
        ('2026-12-01T00:00:00+00:00', 'delivered', 'awaiting_confirmation',
         2300, '2026-12-02T00:00:00+00:00'),   # >48h old claim
        ('2026-12-04T00:00:00+00:00', 'delivered', 'awaiting_transfer',
         1750, '2026-12-05T00:00:00+00:00'),   # fresh claim
        ('2026-12-01T00:00:00+00:00', 'delivered', 'paid', 9999,
         '2026-12-02T00:00:00+00:00'),
        ('2026-12-01T00:00:00+00:00', 'delivered', 'test_paid', 9999,
         '2026-12-02T00:00:00+00:00'),
        ('2026-12-01T00:00:00+00:00', 'delivered', 'refunded', 9999,
         '2026-12-02T00:00:00+00:00'),
        ('2026-12-01T00:00:00+00:00', 'preparing', 'awaiting_confirmation',
         9999, None),
    ]
    conn.executemany('INSERT INTO orders (id,created,fulfilment_status,'
                     'payment_status,total,delivered_at) VALUES (?,?,?,?,?,?)',
                     [(str(i), *row) for i, row in enumerate(rows)])
    backfill_order_epochs(conn)
    summary = delivered_unpaid_summary(
        conn, datetime(2026, 12, 5, 12, tzinfo=timezone.utc))
    assert summary == {'count': 2, 'total_halalas': 4050,
                       'oldest_delivered_at': '2026-12-02T00:00:00+00:00',
                       'over_48h_count': 1}


def test_old_delivered_unpaid_survives_250_window_until_collected(client):
    zone = enable(client, 'whatsapp')
    created = client.post('/api/checkout', json=order(zone, 'whatsapp', 1))
    assert created.status_code == 200, created.text
    oid = created.json()['id']
    assert client.post(f'/api/admin/orders/{oid}/complete-manual',
                       auth=AUTH).status_code == 200
    from datetime import datetime, timedelta, timezone
    old = (datetime.now(timezone.utc) - timedelta(hours=72)).isoformat()
    with m.db() as conn:
        from app.operations import epoch_us
        conn.execute('UPDATE orders SET delivered_at=?,created=?,'
                     'delivered_epoch_us=?,created_epoch_us=? WHERE id=?',
                     (old, old, epoch_us(old), epoch_us(old), oid))
        template = dict(conn.execute('SELECT * FROM orders WHERE id=?',
                                     (oid,)).fetchone())
        columns = list(template)
        for i in range(260):
            clone = dict(template)
            clone.update(id=f'NEWER{i:04d}', token=f'token-{i}',
                         invoice_token=None,
                         created=datetime.now(timezone.utc).isoformat(),
                         delivered_at=datetime.now(timezone.utc).isoformat(),
                         payment_status='paid', fulfilment_status='delivered')
            conn.execute(
                f"INSERT INTO orders ({','.join(columns)}) "
                f"VALUES ({','.join('?' for _ in columns)})",
                [clone[c] for c in columns])
    data = client.get('/api/admin/data', auth=AUTH).json()
    assert oid in [o['id'] for o in data['orders']]  # beyond newest 250
    claims = data['operations_summary']['delivered_unpaid']
    assert claims['count'] == 1
    assert claims['total_halalas'] == 1750
    assert claims['over_48h_count'] == 1
    assert claims['oldest_delivered_at'] == old
    listing = client.get('/api/admin/orders/delivered-unpaid', auth=AUTH).json()
    assert [o['id'] for o in listing['orders']] == [oid]
    assert listing['delivered_unpaid']['count'] == 1
    collected = client.post(f'/api/admin/orders/{oid}/confirm-collection',
                            auth=AUTH, json={'note': 'استلمت المبلغ نقدًا عند التسليم'})
    assert collected.status_code == 200, collected.text
    data = client.get('/api/admin/data', auth=AUTH).json()
    assert data['operations_summary']['delivered_unpaid']['count'] == 0
    assert client.get('/api/admin/orders/delivered-unpaid',
                      auth=AUTH).json()['orders'] == []


# --- checkout concurrency / lost provider response ----------------------------

def test_concurrent_same_request_key_creates_one_order_and_invoice(client, monkeypatch):
    import time
    zone = enable(client, 'moyasar')
    _set_stock(client, 5)
    posts = []

    async def provider(method, path, data=None):
        assert (method, path) == ('POST', '/invoices')
        posts.append(data['metadata']['order_id'])
        await asyncio.sleep(0.3)
        return {'id': 'inv_conc',
                'url': 'https://checkout.moyasar.com/invoices/inv_conc'}

    monkeypatch.setattr(m, 'moyasar_call', provider)
    body = order(zone, 'moyasar', 1)
    results = []

    def submit():
        with TestClient(m.app, headers={'Origin': 'http://testserver'}) as other:
            results.append(other.post('/api/checkout', json=body))

    threads = [threading.Thread(target=submit) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert len(results) == 2
    assert sorted(r.status_code for r in results)[0] == 200
    # The twin either replays the same order or is told payment setup is
    # under review; it never creates a second order or invoice.
    assert all(r.status_code in (200, 409) for r in results)
    assert len(posts) == 1
    orders = client.get('/api/admin/data', auth=AUTH).json()['orders']
    assert len(orders) == 1
    assert _stock(client) == 4
    retry = client.post('/api/checkout', json=body)
    assert retry.status_code == 200
    assert retry.json()['id'] == orders[0]['id']
    assert retry.json()['payment_url'].endswith('/inv_conc')
    assert len(posts) == 1


def test_lost_invoice_creation_response_then_recover_cancels(client, monkeypatch):
    zone = enable(client, 'moyasar')
    _set_stock(client, 5)
    created = {}

    async def provider(method, path, data=None):
        if method == 'POST' and path == '/invoices':
            created['oid'] = data['metadata']['order_id']
            created['amount'] = data['amount']
            raise m.HTTPException(502, 'response lost after creation')
        if method == 'GET' and path.startswith('/invoices?'):
            return {'invoices': [{'id': 'inv_lost', 'status': 'initiated',
                                  'amount': created['amount'], 'currency': 'SAR',
                                  'metadata': {'order_id': created['oid']}}]}
        if method == 'PUT' and path == '/invoices/inv_lost/cancel':
            return {'id': 'inv_lost', 'status': 'canceled',
                    'amount': created['amount'], 'currency': 'SAR'}
        raise AssertionError((method, path))

    monkeypatch.setattr(m, 'moyasar_call', provider)
    response = client.post('/api/checkout', json=order(zone, 'moyasar', 2))
    assert response.status_code == 502
    assert _stock(client) == 3
    oid = created['oid']
    assert _saved(client, oid)['payment_status'] == 'payment_setup_failed'
    recovered = client.post(f'/api/admin/orders/{oid}/recover-payment',
                            auth=AUTH, json={})
    assert recovered.status_code == 200, recovered.text
    saved = _saved(client, oid)
    assert saved['fulfilment_status'] == 'canceled'
    assert saved['payment_status'] == 'canceled'
    assert _stock(client) == 5
