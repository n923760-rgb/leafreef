"""PR3 security/admin audit fixes (H6, H4, M7, M8, C6). No live payments."""
import json
import pathlib

import pytest

from app import main as m
from app import notifications as n
from app.iban import mask_reference, validate_saudi_iban
from test_checkout import client, AUTH, enable, order  # noqa: F401  (fixtures/helpers)

VALID_IBAN = 'SA0380000000608010167519'
STATIC = pathlib.Path(__file__).resolve().parent.parent / 'app' / 'static'


@pytest.fixture(autouse=True)
def clear_reconcile_budget():
    m._reconcile_public_attempts.clear()
    yield
    m._reconcile_public_attempts.clear()


# --- IBAN mod-97 (shared validation) -------------------------------------

def test_iban_valid_spaced_and_lowercase():
    assert validate_saudi_iban(VALID_IBAN) == VALID_IBAN
    assert validate_saudi_iban('SA03 8000 0000 6080 1016 7519') == VALID_IBAN
    assert validate_saudi_iban(VALID_IBAN.lower()) == VALID_IBAN


def test_iban_wrong_digit_fails_checksum_with_arabic_message():
    with pytest.raises(ValueError, match='رقم الآيبان غير صحيح'):
        validate_saudi_iban(VALID_IBAN[:-1] + '8')
    with pytest.raises(ValueError, match='رقم الآيبان غير صحيح'):
        validate_saudi_iban('SA' + '0' * 22)


@pytest.mark.parametrize('bad', ['', 'SA123', 'GB0380000000608010167519',
                                 'SA038000000060801016751A', VALID_IBAN + '0'])
def test_iban_bad_format_rejected(bad):
    with pytest.raises(ValueError, match='صحيح الصيغة'):
        validate_saudi_iban(bad)


def test_mask_reference_shows_last_four_only():
    assert mask_reference(VALID_IBAN) == '****7519'
    assert mask_reference('0500000000') == '****0000'
    assert mask_reference('') == ''


def test_transfer_account_api_enforces_checksum_and_normalizes_spaces(client):
    body = {'kind': 'bank', 'name': 'بنك', 'owner': 'منشأة', 'enabled': False}
    bad = client.post('/api/admin/transfer-accounts', auth=AUTH,
                      json={**body, 'reference': 'SA' + '0' * 22})
    assert bad.status_code == 422
    ok = client.post('/api/admin/transfer-accounts', auth=AUTH,
                     json={**body, 'reference': 'sa03 8000 0000 6080 1016 7519'})
    assert ok.status_code == 200, ok.text
    account = next(a for a in client.get('/api/admin/data', auth=AUTH).json()['transfer_accounts']
                   if a['id'] == ok.json()['id'])
    assert account['reference'] == VALID_IBAN


def test_save_config_enforces_checksum(client):
    cfg = {'shop_active': False, 'whatsapp_active': False, 'bank_active': False,
           'moyasar_active': False, 'minimum_halalas': 0}
    bad = client.put('/api/admin/config', auth=AUTH,
                     json={**cfg, 'bank_iban': VALID_IBAN[:-1] + '8'})
    assert bad.status_code == 400
    assert 'رقم الآيبان غير صحيح' in bad.json()['detail']


# --- H6: config / transfer-account audit ---------------------------------

def audit_rows(action=None):
    with m.db() as conn:
        rows = conn.execute('SELECT * FROM audit_log ORDER BY id').fetchall()
    rows = [dict(r) for r in rows]
    return [r for r in rows if action is None or r['action'] == action]


def test_config_change_audited_masked_with_actor_and_ip(client):
    cfg = {'shop_active': False, 'whatsapp': '966500000000', 'whatsapp_active': True,
           'bank_active': True, 'bank_name': 'بنك تجريبي', 'bank_owner': 'المنشأة',
           'bank_iban': 'SA03 8000 0000 6080 1016 7519',
           'moyasar_active': False, 'minimum_halalas': 0}
    assert client.put('/api/admin/config', auth=AUTH, json=cfg).status_code == 200
    rows = audit_rows('config_updated')
    assert len(rows) == 1
    before, after = json.loads(rows[0]['before_json']), json.loads(rows[0]['after_json'])
    assert after['bank_iban'] == '****7519' and before['bank_iban'] == ''
    assert after['whatsapp'] == '966500000000' and after['bank_active'] == '1'
    assert after['_actor'] == 'leafreef-admin' and after['_ip']
    assert VALID_IBAN not in rows[0]['before_json'] + rows[0]['after_json']
    # Legacy transfer account created by the same save is audited masked too.
    legacy = audit_rows('transfer_account_created')
    assert len(legacy) == 1 and legacy[0]['target'] == 'legacy'
    assert json.loads(legacy[0]['after_json'])['reference'] == '****7519'
    assert VALID_IBAN not in legacy[0]['after_json']

    # Re-saving what the admin UI now shows (bank fields migrated/cleared)
    # changes nothing and must not add audit noise.
    shown = {**cfg, 'bank_name': '', 'bank_owner': '', 'bank_iban': ''}
    assert client.put('/api/admin/config', auth=AUTH, json=shown).status_code == 200
    assert len(audit_rows('config_updated')) == 1

    # A later gate/whatsapp change shows the real before/after.
    changed = {**shown, 'whatsapp': '966511111111', 'whatsapp_active': False}
    assert client.put('/api/admin/config', auth=AUTH, json=changed).status_code == 200
    rows = audit_rows('config_updated')
    assert len(rows) == 2
    before, after = json.loads(rows[1]['before_json']), json.loads(rows[1]['after_json'])
    assert before == {'whatsapp': '966500000000', 'whatsapp_active': '1'}
    assert after['whatsapp'] == '966511111111' and after['whatsapp_active'] == '0'


def test_transfer_account_update_audit_shows_real_change_masked(client):
    body = {'kind': 'wallet', 'name': 'محفظة', 'owner': 'المنشأة',
            'reference': '0500000000', 'enabled': True}
    aid = client.post('/api/admin/transfer-accounts', auth=AUTH, json=body).json()['id']
    assert client.put('/api/admin/transfer-accounts/' + aid, auth=AUTH,
                      json={**body, 'reference': '0511111111', 'enabled': False}).status_code == 200
    rows = audit_rows('transfer_account_updated')
    assert len(rows) == 1
    before, after = json.loads(rows[0]['before_json']), json.loads(rows[0]['after_json'])
    assert before['reference'] == '****0000' and before['enabled'] is True
    assert after['reference'] == '****1111' and after['enabled'] is False
    assert after['_actor'] == 'leafreef-admin' and after['_ip']
    assert '0500000000' not in rows[0]['before_json']
    assert '0511111111' not in rows[0]['after_json']


# --- M8: admin_data exposes no order tokens -------------------------------

def test_admin_data_orders_exclude_tokens(client):
    zone = enable(client)
    placed = client.post('/api/checkout', json=order(zone))
    assert placed.status_code == 200, placed.text
    orders = client.get('/api/admin/data', auth=AUTH).json()['orders']
    assert len(orders) == 1
    saved = orders[0]
    for forbidden in ('token', 'invoice_token', 'invoice_url', 'invoice_id'):
        assert forbidden not in saved
    assert placed.json()['token'] not in json.dumps(saved)
    # Fields the admin UI consumes are still present.
    for field in ('id', 'created', 'customer', 'phone', 'district', 'city', 'address',
                  'notes', 'items_json', 'subtotal', 'shipping', 'total', 'method',
                  'payment_status', 'fulfilment_status', 'review_due_at',
                  'transfer_account_json', 'has_invoice', 'discount'):
        assert field in saved, field
    assert not saved['has_invoice']
    js = (STATIC / 'admin-orders.js').read_text(encoding='utf-8')
    assert 'o.has_invoice' in js and 'o.invoice_id' not in js


# --- H4 + M7: Moyasar owner notification and public throttle --------------

def moyasar_order(client, monkeypatch, remote_status='initiated', invoice='inv_audit', zone=None):
    zone = zone or enable(client, 'moyasar')
    calls = {'get': 0}

    async def fake(method, path, data=None):
        if method == 'POST':
            return {'id': invoice, 'url': 'https://checkout.moyasar.com/invoices/sample'}
        calls['get'] += 1
        return {'id': invoice, 'amount': 1750, 'currency': 'SAR', 'status': remote_status}

    monkeypatch.setattr(m, 'moyasar_call', fake)
    placed = client.post('/api/checkout', json=order(zone, 'moyasar', 1))
    assert placed.status_code == 200, placed.text
    return placed.json(), calls


def notification_events(oid):
    with m.db() as conn:
        return conn.execute(
            'SELECT current FROM order_events WHERE order_id=? AND event_type=?',
            (oid, n.EVENT)).fetchall()


def test_owner_notified_once_when_moyasar_order_becomes_paid(client, monkeypatch):
    monkeypatch.setenv('LEAFREEF_WHATSAPP_NOTIFY_ENABLED', '1')
    zone = enable(client, 'moyasar')
    placed, _ = moyasar_order(client, monkeypatch, remote_status='paid', invoice='inv_test', zone=zone)
    # Test-key payments are not genuine payment: no owner notification.
    status = client.get(f"/api/orders/{placed['id']}?token={placed['token']}").json()
    assert status['status'] == 'test_paid'
    assert notification_events(placed['id']) == []

    # payment_mode is pinned on the order at creation (PR1): the live key must
    # be in place before placing, switching keys afterwards cannot upgrade a
    # test payment to a genuine one.
    monkeypatch.setattr(m, 'PAYMENT_KEY', 'sk_live_FAKE_NOT_REAL')
    monkeypatch.setattr(m, 'ALLOW_LIVE_PAYMENTS', True)
    placed2, _ = moyasar_order(client, monkeypatch, remote_status='paid', invoice='inv_live', zone=zone)
    status = client.get(f"/api/orders/{placed2['id']}?token={placed2['token']}").json()
    assert status['status'] == 'paid'
    events = notification_events(placed2['id'])
    assert len(events) == 1 and events[0]['current'] == 'queued'
    # Re-reading / callback must not enqueue a duplicate.
    client.get(f"/api/orders/{placed2['id']}?token={placed2['token']}")
    with m.db() as conn:
        callback = conn.execute('SELECT invoice_token FROM orders WHERE id=?',
                                (placed2['id'],)).fetchone()['invoice_token']
    assert client.post('/api/moyasar/invoice-callback/' + callback).status_code == 200
    assert len(notification_events(placed2['id'])) == 1


def test_public_status_reads_throttle_provider_calls(client, monkeypatch):
    placed, calls = moyasar_order(client, monkeypatch, remote_status='initiated')
    for _ in range(6):
        status = client.get(f"/api/orders/{placed['id']}?token={placed['token']}").json()
        assert status['status'] == 'awaiting_payment'
    assert calls['get'] == m.RECONCILE_PUBLIC_LIMIT
    # Authenticated admin check and provider callback bypass the budget.
    assert client.post(f"/api/admin/orders/{placed['id']}/check-payment",
                       auth=AUTH).status_code == 200
    assert calls['get'] == m.RECONCILE_PUBLIC_LIMIT + 1
    with m.db() as conn:
        callback = conn.execute('SELECT invoice_token FROM orders WHERE id=?',
                                (placed['id'],)).fetchone()['invoice_token']
    assert client.post('/api/moyasar/invoice-callback/' + callback).status_code == 200
    assert calls['get'] == m.RECONCILE_PUBLIC_LIMIT + 2


# --- C6: no cash-on-delivery promise ---------------------------------------

def test_no_cod_promise_in_customer_copy():
    for name in ('pages.js', 'product.js'):
        text = (STATIC / name).read_text(encoding='utf-8')
        assert 'عند الاستلام' not in text, name
    # Design prototypes moved out of public static (M14); they must not
    # reappear there, and their archived copies carry no COD promise either.
    assert not (STATIC / 'prototypes').exists()
    archived = STATIC.parents[1] / 'ENGINEERING' / 'PROTOTYPES' / 'reimagined'
    for name in ('concept-b-market.html', 'flows.html'):
        assert 'عند الاستلام' not in (archived / name).read_text(encoding='utf-8'), name
    assert 'طرق الدفع المتاحة تظهر عند إتمام الطلب' in \
        (STATIC / 'pages.js').read_text(encoding='utf-8')
