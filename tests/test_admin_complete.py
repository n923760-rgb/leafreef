"""Admin completion: accounts/roles/session/TOTP, reports, launch gate,
untracked-stock warning, preparation-cancel waste and actor auditing."""
import json
import time

import pytest
from fastapi.testclient import TestClient

from app import admin_auth, main as m, pg_migrations, reports
from app.admin_security import AdminLoginLimiter
from test_checkout import AUTH, client, enable, order  # noqa: F401  (fixture)


def fresh():
    return TestClient(m.app, headers={'Origin': 'http://testserver'})


def create_user(client, username, role, password='correct horse battery'):
    response = client.post('/api/admin/users', auth=AUTH, json={
        'username': username, 'password': password, 'role': role})
    assert response.status_code == 200, response.text
    return response.json()['id']


def login(username, password='correct horse battery', code=''):
    api = fresh()
    response = api.post('/api/admin/login', json={
        'username': username, 'password': password, 'code': code})
    return api, response


def csrf(api):
    return {'X-CSRF-Token': api.get('/api/admin/csrf').json()['token']}


# ------------------------------------------------------------------- units
def test_password_scrypt_and_totp_window_replay_and_recovery():
    stored = admin_auth.hash_password('s3cret-password')
    assert stored.startswith('scrypt$') and 's3cret' not in stored
    assert admin_auth.verify_password('s3cret-password', stored)
    assert not admin_auth.verify_password('wrong', stored)
    secret = admin_auth.new_totp_secret()
    now = 1_700_000_000
    counter = int(now // 30)
    code = admin_auth.totp_code(secret, counter)
    assert admin_auth.verify_totp(secret, code, now=now) == counter
    # ±1 step accepted, ±2 (expired) refused, replay refused.
    assert admin_auth.verify_totp(
        secret, admin_auth.totp_code(secret, counter - 1), now=now) == counter - 1
    assert admin_auth.verify_totp(
        secret, admin_auth.totp_code(secret, counter - 2), now=now) is None
    assert admin_auth.verify_totp(
        secret, code, now=now, last_counter=counter) is None
    codes, hashes = admin_auth.new_recovery_codes()
    # 64-bit recovery codes: four 4-hex groups.
    assert all(len(code.split('-')) == 4 and len(code) == 19 for code in codes)
    # Previously issued 32-bit (two-group) codes still consume.
    import hashlib as _hashlib
    legacy = 'AB12-CD34'
    legacy_hash = _hashlib.sha256(b'AB12CD34').hexdigest()
    assert admin_auth.consume_recovery_code([legacy_hash], legacy.lower()) == []
    remaining = admin_auth.consume_recovery_code(hashes, codes[0].lower())
    assert remaining is not None and len(remaining) == len(hashes) - 1
    assert admin_auth.consume_recovery_code(remaining, codes[0]) is None
    encrypted = admin_auth.encrypt_secret('server-secret', secret)
    assert secret not in encrypted
    assert admin_auth.decrypt_secret('server-secret', encrypted) == secret
    assert admin_auth.decrypt_secret('other-secret', encrypted) is None


def test_session_forged_and_expired():
    token = admin_auth.issue_session('s', user_id='1', username='op',
                                     role='operator', now=1000, ttl=60)
    assert admin_auth.verify_session('s', token, now=1030)['u'] == 'op'
    assert admin_auth.verify_session('s', token, now=1061) is None
    body, signature = token.split('.')
    assert admin_auth.verify_session('s', body + '.' + '0' * 64, now=1030) is None
    assert admin_auth.verify_session('wrong', token, now=1030) is None


def test_migration_007_numbering_and_template():
    names = [migration.name for migration in pg_migrations.SQL_MIGRATIONS]
    assert names[-3:] == ['006_subscription_completion', '007_admin_accounts',
                          '008_hardening_constraints']
    sql = pg_migrations.render_template(
        'app/migrations/007_admin_accounts.sql', 'leafreef_preview')
    assert '"leafreef_preview"."admin_users"' in sql
    assert 'ADD COLUMN IF NOT EXISTS "actor"' in sql
    assert '{schema}' not in sql


# ------------------------------------------------------------- roles/login
def test_role_matrix_and_session_csrf(client):
    create_user(client, 'operator1', 'operator')
    create_user(client, 'viewer1', 'viewer')
    create_user(client, 'owner1', 'owner')

    viewer, response = login('viewer1')
    assert response.status_code == 200
    cookie = response.headers['set-cookie']
    assert 'HttpOnly' in cookie and 'SameSite=lax' in cookie
    assert viewer.get('/api/admin/me').json()['role'] == 'viewer'
    assert viewer.get('/api/admin/data').status_code == 200
    assert viewer.get('/api/admin/data').json()['audit'] == []
    assert viewer.get('/api/admin/data').json()['transfer_accounts'] == []
    assert viewer.put('/api/admin/products/BAS-ONI-150',
                      json={'enabled': False}, headers=csrf(viewer)
                      ).status_code == 403
    assert viewer.get('/api/admin/reports/inventory').status_code == 403
    assert viewer.get('/api/admin/users').status_code == 403

    operator, response = login('operator1')
    assert response.status_code == 200
    # Session mutation without the session-bound CSRF token is refused
    # even with a same Origin; another session's token does not help.
    assert operator.put('/api/admin/products/BAS-ONI-150',
                        json={'description': 'وصف تشغيلي'}).status_code == 403
    assert operator.put('/api/admin/products/BAS-ONI-150',
                        json={'description': 'وصف تشغيلي'},
                        headers=csrf(viewer)).status_code == 403
    assert operator.put('/api/admin/products/BAS-ONI-150',
                        json={'description': 'وصف تشغيلي'},
                        headers=csrf(operator)).status_code == 200
    # Owner-only areas.
    assert operator.put('/api/admin/config', headers=csrf(operator), json={
        'shop_active': False, 'whatsapp_active': False, 'bank_active': False,
        'moyasar_active': False, 'minimum_halalas': 0}).status_code == 403
    assert operator.post('/api/admin/transfer-accounts',
                         headers=csrf(operator), json={
                             'name': 'بنك', 'owner': 'منشأة',
                             'reference': 'SA0380000000608010167519',
                             'enabled': False}).status_code == 403
    assert operator.get('/api/admin/users').status_code == 403
    assert operator.post('/api/admin/orders/x/refund',
                         headers=csrf(operator),
                         json={'amount_halalas': 100, 'note': 'سبب'}
                         ).status_code == 403
    assert operator.get('/api/admin/reports/sales').status_code == 403
    assert operator.get('/api/admin/reports/profitability').status_code == 403
    assert operator.get('/api/admin/reports/inventory').status_code == 200
    assert operator.get('/api/admin/reports/waste').status_code == 200
    # Actor is recorded for the operator's product change.
    with m.db() as conn:
        row = conn.execute(
            "SELECT actor,ip FROM audit_log WHERE action='product_updated' "
            'ORDER BY id DESC').fetchone()
    assert row['actor'] == 'operator1' and row['ip']

    owner, response = login('owner1')
    assert response.status_code == 200
    assert owner.get('/api/admin/users').status_code == 200
    assert owner.get('/api/admin/reports/sales').status_code == 200
    users = owner.get('/api/admin/users').json()['users']
    assert all('password_hash' not in u and 'totp_secret_enc' not in u
               for u in users)


def test_disabled_user_and_role_change_apply_immediately(client):
    uid = create_user(client, 'operator2', 'operator')
    operator, _ = login('operator2')
    assert operator.get('/api/admin/data').status_code == 200
    assert client.put(f'/api/admin/users/{uid}', auth=AUTH,
                      json={'enabled': False}).status_code == 200
    assert operator.get('/api/admin/data').status_code == 401
    assert client.put(f'/api/admin/users/{uid}', auth=AUTH,
                      json={'enabled': True, 'role': 'viewer'}).status_code == 200
    assert operator.get('/api/admin/me').json()['role'] == 'viewer'
    # Last enabled owner cannot be disabled/demoted.
    owner_id = create_user(client, 'onlyowner', 'owner')
    assert client.put(f'/api/admin/users/{owner_id}', auth=AUTH,
                      json={'enabled': False}).status_code == 409


def test_password_reset_revokes_sessions(client):
    uid = create_user(client, 'operator4', 'operator')
    operator, _ = login('operator4')
    assert operator.get('/api/admin/data').status_code == 200
    assert client.put(f'/api/admin/users/{uid}', auth=AUTH, json={
        'password': 'a brand new password'}).status_code == 200
    assert operator.get('/api/admin/data').status_code == 401
    _, response = login('operator4', password='a brand new password')
    assert response.status_code == 200


def test_logout_and_basic_disable_switch(client, monkeypatch):
    create_user(client, 'operator3', 'operator')
    operator, _ = login('operator3')
    assert operator.post('/api/admin/logout',
                         headers=csrf(operator)).status_code == 200
    assert operator.get('/api/admin/data').status_code == 401
    monkeypatch.setenv('LEAFREEF_DISABLE_BASIC_AUTH', '1')
    assert client.get('/api/admin/data', auth=AUTH).status_code == 401
    operator, response = login('operator3')
    assert response.status_code == 200
    assert operator.get('/api/admin/data').status_code == 200


def test_owner_totp_enrollment_login_replay_and_recovery(client, monkeypatch):
    create_user(client, 'owner2', 'owner')
    owner, _ = login('owner2')
    started = owner.post('/api/admin/me/totp', headers=csrf(owner), json={
        'action': 'start', 'password': 'correct horse battery'})
    assert started.status_code == 200, started.text
    secret = started.json()['secret']
    assert started.json()['otpauth_url'].startswith('otpauth://totp/')
    code = admin_auth.totp_code(secret, int(time.time() // 30))
    confirmed = owner.post('/api/admin/me/totp', headers=csrf(owner), json={
        'action': 'confirm', 'code': code})
    assert confirmed.status_code == 200, confirmed.text
    recovery = confirmed.json()['recovery_codes']
    assert len(recovery) == 8
    with m.db() as conn:
        row = conn.execute(
            "SELECT totp_secret_enc,recovery_codes_json FROM admin_users "
            "WHERE username='owner2'").fetchone()
    assert secret not in row['totp_secret_enc']
    assert recovery[0] not in row['recovery_codes_json']
    owner.post('/api/admin/logout', headers=csrf(owner))

    monkeypatch.setattr(m, 'admin_login_limiter', AdminLoginLimiter())
    _, response = login('owner2')
    assert response.status_code == 401 and response.json()['totp_required']
    # The enrollment code is already consumed: replay refused.
    _, response = login('owner2', code=code)
    assert response.status_code == 401
    # Next-step code (within ±1 window) works once.
    next_code = admin_auth.totp_code(secret, int(time.time() // 30) + 1)
    owner, response = login('owner2', code=next_code)
    assert response.status_code == 200
    owner.post('/api/admin/logout', headers=csrf(owner))
    _, response = login('owner2', code=next_code)
    assert response.status_code == 401
    # Recovery code works exactly once.
    owner, response = login('owner2', code=recovery[0])
    assert response.status_code == 200
    owner.post('/api/admin/logout', headers=csrf(owner))
    monkeypatch.setattr(m, 'admin_login_limiter', AdminLoginLimiter())
    _, response = login('owner2', code=recovery[0])
    assert response.status_code == 401


# ----------------------------------------------------------------- reports
def _seed_order(conn, oid, *, payment, fulfilment='delivered', total=2000,
                refunded=0, method='bank', city='أبها', items=None,
                created='2026-12-30T10:00:00+00:00'):
    conn.execute("INSERT OR IGNORE INTO zones VALUES ('z1',?,'',200,1)", (city,))
    conn.execute(
        'INSERT INTO orders (id,token,created,customer,phone,zone_id,district,'
        'address,notes,items_json,subtotal,shipping,total,method,'
        'payment_status,fulfilment_status,delivery_city,refunded_halalas) '
        'VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
        (oid, 'tok-' + oid, created, 'عميل', '0500000000', 'z1', city, 'عنوان',
         '', json.dumps(items or [], ensure_ascii=False), total - 200, 200,
         total, method, payment, fulfilment, city, refunded))


def test_sales_and_profitability_definitions(client):
    items = [
        {'id': '=P1', 'name': 'بصل', 'variant_id': 'default', 'quantity': 2,
         'unit_halalas': 500, 'line_halalas': 1000, 'cost_halalas': 300},
        {'id': 'P2', 'name': 'خس', 'variant_id': 'default', 'quantity': 1,
         'unit_halalas': 800, 'line_halalas': 800, 'cost_halalas': None},
    ]
    with m.db() as conn:
        _seed_order(conn, 'PAID1', payment='paid', items=items)
        _seed_order(conn, 'PARTIAL', payment='paid', total=1000, refunded=250,
                    method='whatsapp', city='خميس مشيط', items=[])
        _seed_order(conn, 'TESTPAID', payment='test_paid', items=items)
        _seed_order(conn, 'CANCELED', payment='paid', fulfilment='canceled',
                    items=items)
        _seed_order(conn, 'REFUNDED', payment='refunded', refunded=2000,
                    items=items)
        _seed_order(conn, 'UNPAID', payment='awaiting_transfer', items=items)
        conn.execute(
            'INSERT INTO order_events (order_id,created,event_type,previous,'
            'current,note,actor) VALUES (?,?,?,?,?,?,?)',
            ('PAID1', '2026-12-30T10:00:00+00:00', 'coupon_applied', '', 'c1',
             json.dumps({'discount_halalas': 100,
                         'shipping_discount_halalas': 200}), 'system'))
    query = '?from=2026-12-30&to=2026-12-30'
    sales = client.get('/api/admin/reports/sales' + query, auth=AUTH).json()
    assert sales['orders'] == 2
    assert sales['gross_halalas'] == 3000
    assert sales['refunded_halalas'] == 250
    assert sales['revenue_halalas'] == 2750
    assert sales['average_order_halalas'] == 1375
    assert sales['discount_halalas'] == 300
    assert {x['key'] for x in sales['by_city']} == {'أبها', 'خميس مشيط'}
    assert {x['key'] for x in sales['by_method']} == {'bank', 'whatsapp'}
    profit = client.get(
        '/api/admin/reports/profitability' + query, auth=AUTH).json()
    assert profit['known_revenue_halalas'] == 1000
    assert profit['known_cost_halalas'] == 600
    assert profit['known_margin_halalas'] == 400
    assert profit['margin_halalas'] is None  # unknown cost stays unknown
    assert profit['unknown_lines'] == 1
    p2 = next(x for x in profit['by_product'] if x['product_id'] == 'P2')
    assert p2['cost_halalas'] is None and p2['margin_halalas'] is None
    csv_response = client.get(
        '/api/admin/reports/sales' + query + '&format=csv', auth=AUTH)
    assert csv_response.content.startswith(b'\xef\xbb\xbf')
    assert "'=P1" in csv_response.text  # formula injection neutralized
    assert client.get('/api/admin/reports/sales?from=bad',
                      auth=AUTH).status_code == 400
    assert client.get('/api/admin/reports/nope', auth=AUTH).status_code == 404


def test_inventory_and_waste_reports(client):
    enable(client)
    with m.db() as conn:
        conn.execute(
            'INSERT INTO audit_log (created,action,target,before_json,'
            'after_json,actor,ip) VALUES (?,?,?,?,?,?,?)',
            ('2026-12-30T10:00:00+00:00', 'inventory_adjusted', 'BAS-ONI-150',
             '{}', json.dumps({'reason': 'receipt', 'delta': 10,
                               'variant_id': 'default', 'stock': 10}),
             'operator1', '127.0.0.1'))
        conn.execute(
            'INSERT INTO audit_log (created,action,target,before_json,'
            'after_json,actor,ip) VALUES (?,?,?,?,?,?,?)',
            ('2026-12-30T11:00:00+00:00', 'inventory_adjusted', 'BAS-ONI-150',
             '{}', json.dumps({'reason': 'waste', 'delta': -2,
                               'variant_id': 'default', 'stock': 8}),
             'operator1', '127.0.0.1'))
    query = '?from=2026-12-30&to=2026-12-30'
    inventory = client.get(
        '/api/admin/reports/inventory' + query, auth=AUTH).json()
    assert {x['reason'] for x in inventory['by_reason']} == {'receipt', 'waste'}
    assert inventory['untracked_enabled'] >= 1
    waste = client.get('/api/admin/reports/waste' + query, auth=AUTH).json()
    assert waste['total_quantity'] == 2
    assert waste['unknown_value_rows'] == 1
    for name in ('inventory', 'waste', 'profitability'):
        body = client.get(f'/api/admin/reports/{name}' + query + '&format=csv',
                          auth=AUTH)
        assert body.content.startswith(b'\xef\xbb\xbf')


# ------------------------------------------------------------ launch gate
def test_launch_gate_blocks_opening_and_override_is_audited(client):
    payload = {'shop_active': True, 'whatsapp': '966500000000',
               'whatsapp_active': True, 'bank_active': False,
               'moyasar_active': False, 'minimum_halalas': 0}
    blocked = client.put('/api/admin/config', auth=AUTH, json=payload)
    assert blocked.status_code == 409
    detail = blocked.json()['detail']
    codes = {b['code'] for b in detail['blockers']}
    assert {'no_saleable_products', 'no_delivery_zones',
            'missing_delivery_policy', 'missing_returns_policy',
            'missing_privacy_policy', 'missing_terms'} <= codes
    # Closing is never blocked.
    assert client.put('/api/admin/config', auth=AUTH,
                      json={**payload, 'shop_active': False}).status_code == 200
    opened = client.put('/api/admin/config', auth=AUTH, json={
        **payload, 'launch_override_reason': 'فتح تجريبي بقرار المالك'})
    assert opened.status_code == 200
    with m.db() as conn:
        row = conn.execute(
            "SELECT actor,after_json FROM audit_log "
            "WHERE action='shop_launch_override'").fetchone()
    assert row and 'فتح تجريبي' in row['after_json']
    review = client.get('/api/admin/data', auth=AUTH).json()['launch_review']
    assert review['launch_blockers']
    assert 'untracked_enabled_products' in review


def test_untracked_warning_counts_and_flag(client):
    enable(client)
    data = client.get('/api/admin/data', auth=AUTH).json()
    product = next(p for p in data['products'] if p['id'] == 'BAS-ONI-150')
    assert product['stock_untracked'] is True
    assert data['launch_review']['untracked_enabled_products'] == 1
    assert data['launch_review']['missing_description_products'] == 0
    assert data['launch_review']['missing_image_products'] == 0
    assert data['launch_review']['launch_blockers'] == []


# ------------------------------------------------------- waste + cost flow
def test_preparing_cancel_records_waste_once_and_cost_snapshot(client):
    zone = enable(client)
    # Tracked stock + known cost on the legacy package.
    product = next(p for p in client.get('/api/admin/data', auth=AUTH)
                   .json()['products'] if p['id'] == 'BAS-ONI-150')
    revision = product['options']['revision']
    assert client.put('/api/admin/products/BAS-ONI-150', auth=AUTH, json={
        'options': {'revision': revision, 'package_mode': 'legacy',
                    'stock': 10, 'cost_halalas': 200, 'variants': [],
                    'modifiers': []}}).status_code == 200
    catalog = client.get('/api/catalog').json()
    assert 'cost_halalas' not in json.dumps(catalog)
    created = client.post('/api/checkout', json=order(zone, 'bank', 2)).json()
    oid = created['id']
    public = client.get(
        f"/api/orders/{oid}?token={created['token']}").json()
    assert 'cost_halalas' not in json.dumps(public)
    for state in ('accepted', 'preparing'):
        assert client.put(f'/api/admin/orders/{oid}', auth=AUTH,
                          json={'fulfilment': state}).status_code == 200
    assert client.put(f'/api/admin/orders/{oid}', auth=AUTH,
                      json={'fulfilment': 'canceled'}).status_code == 200
    with m.db() as conn:
        events = conn.execute(
            "SELECT note,actor FROM order_events WHERE order_id=? "
            "AND event_type='waste_recorded'", (oid,)).fetchall()
        audits = conn.execute(
            "SELECT after_json,actor FROM audit_log "
            "WHERE action='inventory_adjusted' AND target='BAS-ONI-150'"
        ).fetchall()
        created_event = conn.execute(
            "SELECT actor FROM order_events WHERE order_id=? "
            "AND event_type='order_created'", (oid,)).fetchone()
    assert len(events) == 1
    note = json.loads(events[0]['note'])
    assert note['source'] == 'order_cancel'
    assert note['items'][0]['quantity'] == 2
    assert note['items'][0]['cost_halalas'] == 200
    assert note['items'][0]['stock_tracked'] is True
    assert events[0]['actor'] == AUTH[0]
    assert created_event['actor'] == 'system'
    waste_audits = [json.loads(a['after_json']) for a in audits
                    if json.loads(a['after_json']).get('reason') == 'waste']
    assert len(waste_audits) == 1
    assert waste_audits[0]['source'] == 'order_cancel'
    assert waste_audits[0]['delta'] == -2
    # Stock was consumed, not restored.
    product = next(p for p in client.get('/api/admin/data', auth=AUTH)
                   .json()['products'] if p['id'] == 'BAS-ONI-150')
    assert product['options']['stock'] == 8
    # Waste report values it at cost.
    waste = client.get('/api/admin/reports/waste', auth=AUTH).json()
    row = next(r for r in waste['rows'] if r['order_id'] == oid)
    assert row['value_halalas'] == 400 and row['value_basis'] == 'cost'


def test_new_cancel_records_no_waste(client):
    zone = enable(client)
    oid = client.post('/api/checkout', json=order(zone, 'bank', 1)).json()['id']
    assert client.put(f'/api/admin/orders/{oid}', auth=AUTH,
                      json={'fulfilment': 'canceled'}).status_code == 200
    with m.db() as conn:
        count = conn.execute(
            "SELECT COUNT(*) FROM order_events WHERE order_id=? "
            "AND event_type='waste_recorded'", (oid,)).fetchone()[0]
    assert count == 0


def test_reports_period_validation():
    with pytest.raises(ValueError):
        reports.period_bounds(
            reports.date(2026, 1, 2), reports.date(2026, 1, 1))
    start_day, end_day, start, end = reports.period_bounds(
        reports.date(2026, 12, 30), reports.date(2026, 12, 30))
    assert start == '2026-12-29T21:00:00+00:00'  # Riyadh midnight in UTC
    assert end == '2026-12-30T21:00:00+00:00'
