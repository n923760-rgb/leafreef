"""Exercise real order handlers on PostgreSQL with synthetic, test-only intake.

The fixture replaces the database dependency inside pytest, after normal closed
preview startup. There is no environment switch or application bypass added.
No payment provider is contacted; provider scenarios replace moyasar_call.
These serial embedded tests do not qualify production concurrency.
"""
from functools import partial
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import pytest
from fastapi.testclient import TestClient

from app import database as d
from app import main as m
from scripts.export_postgres import export_postgres
from postgres_harness import embedded_database
from native_postgres_harness import native_database
from test_checkout import client as sqlite_client, AUTH, enable, order
import test_checkout as checkout_cases
import test_category_admin as category_cases
import test_product_options as option_cases
import test_delivery_orders_v5 as delivery_cases
import test_manual_collection as collection_cases


@pytest.fixture
def pg_client(sqlite_client,tmp_path,monkeypatch):
    engine=os.environ.get('LEAFREEF_PG_TEST_ENGINE','embedded')
    if engine not in ('embedded','native'):raise ValueError('Unknown PostgreSQL test engine')
    schema='leafreef_qa_'+uuid.uuid4().hex if engine=='native' else 'leafreef_import'
    sql=tmp_path/'source.sql'
    export_postgres(m.DB_PATH,sql,schema)
    context=native_database(sql,schema) if engine=='native' else embedded_database(sql)
    with context as url:
        monkeypatch.setattr(m,'DB_BACKEND','postgres-preview')
        monkeypatch.setattr(m,'DATABASE_URL',url)
        monkeypatch.setattr(m,'PG_SCHEMA',schema)
        monkeypatch.setattr(m,'ALLOW_CHECKOUT',False)
        monkeypatch.setattr(m,'ALLOW_LIVE_PAYMENTS',False)
        monkeypatch.setattr(m,'PAYMENT_KEY','')
        with TestClient(m.app, headers={'Origin': 'http://testserver'}) as client:
            assert client.post('/api/checkout',json=order('none')).status_code==409
            # Fixture-only replacement; the shipped database validation stays locked.
            monkeypatch.setattr(m,'db',partial(d.postgres_database,url,schema))
            # Synthetic intake now runs under the explicit postgres-live
            # backend; preview/manual must keep refusing electronic payment.
            monkeypatch.setattr(m,'DB_BACKEND','postgres-live')
            monkeypatch.setattr(m,'ALLOW_CHECKOUT',True)
            monkeypatch.setattr(m,'PAYMENT_KEY','sk_test_NOT_REAL_DO_NOT_USE')
            async def no_external_provider(*args,**kwargs):
                raise AssertionError('Payment provider calls must be replaced by a test fake')
            monkeypatch.setattr(m,'moyasar_call',no_external_provider)
            yield client


CASES=[
    collection_cases.test_manual_collection_lifecycle,
    collection_cases.test_manual_collection_rejects_wrong_state_and_missing_confirmation,
    category_cases.test_rename_order_and_audit_persist,
    category_cases.test_hidden_category_blocks_stale_cart_and_can_be_restored,
    category_cases.test_enabled_categories_remain_visible_even_when_empty,
    category_cases.test_archive_restore_preserves_products_orders_and_original_ids,
    category_cases.test_archive_and_visibility_auth_validation_and_product_assignment,
    checkout_cases.test_manual_checkout_optional_details_and_required_contact,
    checkout_cases.test_complete_manual_preserves_payment_and_closes_once,
    checkout_cases.test_shipping_server_calculation_bank_verification,
    checkout_cases.test_invalid_products_and_input,
    delivery_cases.test_order_progress_and_audit_history,
    delivery_cases.test_whatsapp_requires_actual_collection_note,
    delivery_cases.test_cancellation_restrictions_and_bad_verification,
    delivery_cases.test_shipping_snapshot_and_no_duplicate_districts,
    option_cases.test_variant_and_modifier_snapshot_with_independent_stock,
    option_cases.test_quotes_invalid_options_and_incompatible_modifiers,
    option_cases.test_disabled_options_hidden_and_cannot_order,
    option_cases.test_stale_admin_cannot_overwrite_order_reservation,
    option_cases.test_reservation_cancel_releases_once,
    option_cases.test_prepared_cancellation_does_not_restock_food,
    option_cases.test_shared_stock_reservation_aggregates_and_releases_all_choices,
    option_cases.test_cannot_drop_stock_tracking_with_live_reservation,
]


@pytest.mark.parametrize('case',CASES,ids=lambda case:case.__name__)
def test_postgres_order_regressions(pg_client,case):
    # Keep the same assertions as SQLite; engine differences must not weaken them.
    case(pg_client)


PAYMENT_CASES=[
    checkout_cases.test_moyasar_not_credited_until_verified,
    checkout_cases.test_invoice_amount_mismatch_never_marks_paid,
    checkout_cases.test_uncertain_invoice_retry_never_calls_provider_twice,
    checkout_cases.test_admin_payment_check_terminal_state_closes_and_releases_stock,
    option_cases.test_unknown_invoice_creation_keeps_stock_for_review,
]


@pytest.mark.parametrize('case',PAYMENT_CASES,ids=lambda case:case.__name__)
def test_postgres_provider_states_with_fake_provider(pg_client,case,monkeypatch):
    case(pg_client,monkeypatch)


def test_postgres_retry_is_one_order_one_reservation(pg_client):
    zone=enable(pg_client);option_cases.config(pg_client)
    payload={**option_cases.purchase(zone),'request_key':'a'*32}
    first=pg_client.post('/api/checkout',json=payload)
    assert first.status_code==200
    second=pg_client.post('/api/checkout',json=payload)
    assert second.status_code==200
    for field in ('id','token','total','payment_status'):
        assert second.json()[field]==first.json()[field]
    assert option_cases.options(pg_client)['variants'][0]['stock']==1
    with m.db() as conn:
        assert conn.execute('SELECT count(*) FROM orders').fetchone()[0]==1
        assert conn.execute('SELECT count(*) FROM checkout_requests').fetchone()[0]==1
        assert conn.execute('SELECT quantity FROM stock_reservations').fetchone()[0]==1
        assert conn.execute("SELECT count(*) FROM order_events WHERE event_type='order_created'").fetchone()[0]==1
    assert pg_client.post('/api/checkout',json={**payload,'notes':'طلب مختلف'}).status_code==409
    assert option_cases.options(pg_client)['variants'][0]['stock']==1


@pytest.mark.parametrize('failure',['shared_stock','minimum','later_product'])
def test_postgres_partial_reservation_rolls_back(pg_client,failure):
    zone=enable(pg_client);option_cases.config(pg_client,stock=1)
    payload=option_cases.purchase(zone,variant='default',mod='',price=550)
    if failure=='shared_stock':
        payload['items'].append(option_cases.purchase(zone,variant='default',price=650)['items'][0])
    elif failure=='minimum':
        with m.db() as conn:conn.execute("UPDATE config SET value='100000' WHERE key='minimum_halalas'")
    else:payload['items'].append({'id':'MISSING','quantity':1})
    before=option_cases.options(pg_client)
    assert pg_client.post('/api/checkout',json=payload).status_code==409
    assert option_cases.options(pg_client)==before
    with m.db() as conn:
        for table in ('orders','checkout_requests','stock_reservations','order_events'):
            assert conn.execute('SELECT count(*) FROM '+table).fetchone()[0]==0


native_only=pytest.mark.skipif(os.environ.get('LEAFREEF_PG_TEST_ENGINE')!='native',reason='Requires standalone PostgreSQL with independent connections')


def simultaneous_orders(payloads):
    # A single payload is the same attempt sent twice (idempotent replay);
    # a list sends distinct attempts racing each other.
    if not isinstance(payloads,list):payloads=[payloads,payloads]
    barrier=Barrier(2,timeout=10)
    def send(payload):
        # The outer fixture already ran lifespan. Separate clients without a
        # lifespan context create independent event loops and DB connections.
        client=TestClient(m.app, headers={'Origin': 'http://testserver'})
        try:
            barrier.wait()
            return client.post('/api/checkout',json=payload)
        finally:client.close()
    with ThreadPoolExecutor(max_workers=2) as pool:
        return list(pool.map(send,payloads))


@native_only
def test_native_concurrent_last_package_not_oversold(pg_client):
    zone=enable(pg_client);option_cases.config(pg_client,stock=1)
    payload=option_cases.purchase(zone,variant='default',mod='',price=550)
    # Two distinct attempts (distinct request_keys) race for the last
    # package; reusing one payload would be one attempt replayed, which
    # correctly returns the saved order twice instead of overselling.
    attempts=[{**payload,'request_key':key*32} for key in 'ab']
    results=simultaneous_orders(attempts)
    assert sorted(r.status_code for r in results)==[200,409]
    assert option_cases.options(pg_client)['stock']==0
    with m.db() as conn:
        assert conn.execute('SELECT count(*) FROM orders').fetchone()[0]==1
        assert conn.execute('SELECT sum(quantity) FROM stock_reservations').fetchone()[0]==1


@native_only
def test_native_concurrent_same_key_is_one_reservation(pg_client):
    zone=enable(pg_client);option_cases.config(pg_client,stock=2)
    payload={**option_cases.purchase(zone,variant='default',mod='',price=550),'request_key':'c'*32}
    results=simultaneous_orders(payload)
    assert all(r.status_code==200 for r in results)
    assert results[0].json()['id']==results[1].json()['id']
    assert option_cases.options(pg_client)['stock']==1
    with m.db() as conn:
        for table in ('orders','checkout_requests','stock_reservations'):
            assert conn.execute('SELECT count(*) FROM '+table).fetchone()[0]==1
        assert conn.execute('SELECT sum(quantity) FROM stock_reservations').fetchone()[0]==1


@native_only
def test_manual_runtime_uses_real_postgres_without_database_bypass(sqlite_client,tmp_path,monkeypatch):
    schema='leafreef_qa_'+uuid.uuid4().hex
    sql=tmp_path/'manual.sql';export_postgres(m.DB_PATH,sql,schema)
    with native_database(sql,schema) as url:
        monkeypatch.setattr(m,'DB_BACKEND','postgres-manual')
        monkeypatch.setattr(m,'DATABASE_URL',url);monkeypatch.setattr(m,'PG_SCHEMA',schema)
        monkeypatch.setattr(m,'ALLOW_CHECKOUT',True);monkeypatch.setattr(m,'ALLOW_LIVE_PAYMENTS',False);monkeypatch.setattr(m,'PAYMENT_KEY','')
        async def no_provider(*a,**kw):raise AssertionError('No payment provider permitted')
        monkeypatch.setattr(m,'moyasar_call',no_provider)
        with TestClient(m.app, headers={'Origin': 'http://testserver'}) as api:
            zone=enable(api);option_cases.config(api)
            body={**option_cases.purchase(zone),'method':'whatsapp','request_key':'c'*32}
            first=api.post('/api/checkout',json=body);assert first.status_code==200
            result=first.json();assert result['payment_status']=='awaiting_confirmation' and not result['payment_url']
            assert api.post('/api/checkout',json=body).json()['id']==result['id']
            assert option_cases.options(api)['variants'][0]['stock']==1
            assert api.post('/api/checkout',json={**body,'method':'moyasar','request_key':'d'*32}).status_code==409
            assert api.get('/api/orders/'+result['id'],params={'token':'wrong'}).status_code==404
        # Actual application lifespan must reopen an active imported manual store.
        with TestClient(m.app, headers={'Origin': 'http://testserver'}) as api:
            saved=api.get('/api/orders/'+result['id'],params={'token':result['token']}).json()
            assert saved['status']=='awaiting_confirmation' and result['id'] in saved['whatsapp_url']
            assert api.get('/api/catalog').json()['shop_active'] is True
            monkeypatch.setattr(m,'ALLOW_CHECKOUT',False)
            # Replay resolves before the shop gate so the customer recovers
            # the already-created order; a fresh attempt stays blocked.
            replay=api.post('/api/checkout',json=body)
            assert replay.status_code==200 and replay.json()['id']==result['id']
            assert api.post('/api/checkout',json={**body,'request_key':'e'*32}).status_code==409



@native_only
def test_native_concurrent_manual_collection_is_one_event(pg_client):
    zone=enable(pg_client);option_cases.config(pg_client,stock=1)
    body={**option_cases.purchase(zone,variant='default',mod='',price=550),'method':'whatsapp'}
    placed=pg_client.post('/api/checkout',json=body).json()
    oid=placed['id']
    assert pg_client.post(f'/api/admin/orders/{oid}/complete-manual',auth=AUTH).status_code==200
    before=pg_client.get(f'/api/admin/orders/{oid}/history',auth=AUTH).json()['order']
    barrier=Barrier(2)
    def send(_):
        # The fixture owns lifespan; each contender only needs its own loop.
        api=TestClient(m.app, headers={'Origin': 'http://testserver'})
        try:
            barrier.wait(timeout=10)
            return api.post(f'/api/admin/orders/{oid}/confirm-collection',auth=AUTH,
                            json={'note':'استلام كامل المبلغ نقدًا عند التسليم'})
        finally:api.close()
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(send,range(2)))
    assert all(r.status_code==200 for r in results)
    assert sorted(r.json()['already_confirmed'] for r in results)==[False,True]
    history=pg_client.get(f'/api/admin/orders/{oid}/history',auth=AUTH).json()
    assert len([e for e in history['events'] if e['event_type']=='manual_collection_verified'])==1
    assert history['order']=={**before,'payment_status':'paid'}
    assert option_cases.options(pg_client)['stock']==0


@pytest.mark.parametrize('change',['invoice_id','total'])
def test_postgres_reconciliation_revalidates_snapshot(pg_client,monkeypatch,change):
    checkout_cases.test_reconciliation_revalidates_invoice_identity_after_provider_response(pg_client,monkeypatch,change)


@native_only
def test_native_concurrent_provider_reconciliation_records_one_event(pg_client,monkeypatch):
    zone=enable(pg_client,'moyasar')
    barrier=Barrier(2,timeout=10)
    amount=1750
    async def provider(method,path,data=None):
        if method=='POST':
            assert data['amount']==amount
            return {'id':'inv_concurrent','url':'https://checkout.moyasar.com/invoices/sample'}
        assert method=='GET' and path=='/invoices/inv_concurrent'
        barrier.wait()
        return {'id':'inv_concurrent','amount':amount,'currency':'SAR','status':'paid'}
    monkeypatch.setattr(m,'moyasar_call',provider)
    created=pg_client.post('/api/checkout',json=order(zone,'moyasar',1))
    assert created.status_code==200
    result=created.json()
    with m.db() as conn:
        invoice_token=conn.execute('SELECT invoice_token FROM orders WHERE id=?',(result['id'],)).fetchone()['invoice_token']
    def send(kind):
        api=TestClient(m.app,headers={'Origin':'http://testserver'})
        try:
            if kind=='callback':
                return api.post('/api/moyasar/invoice-callback/'+invoice_token,json={'status':'paid'})
            return api.get('/api/orders/'+result['id'],params={'token':result['token']})
        finally:api.close()
    with ThreadPoolExecutor(max_workers=2) as pool:
        callback,public=list(pool.map(send,['callback','public']))
    assert callback.status_code==200 and callback.json()=={'received':True}
    assert public.status_code==200 and public.json()['status']=='test_paid'
    with m.db() as conn:
        saved=conn.execute('SELECT payment_status FROM orders WHERE id=?',(result['id'],)).fetchone()
        assert saved['payment_status']=='test_paid'
        events=conn.execute("SELECT previous,current FROM order_events WHERE order_id=? AND event_type='provider_payment'",(result['id'],)).fetchall()
        assert len(events)==1
        assert events[0]['previous']=='awaiting_payment' and events[0]['current']=='test_paid'


@native_only
def test_native_monthly_subscription_complete_cycle(pg_client):
    from app.subscription_schema import DDL
    from app.subscription_admin_api import subscription_read_cursor
    from test_subscription_enrollment import SubscriptionEnrollmentTests, save_offer

    # Reuse the exact portable lifecycle assertions against the native database
    # in its randomly named disposable schema, using actual advisory locks.
    with m.db() as conn, subscription_read_cursor(conn) as cursor:
        for statement in DDL:
            cursor.execute(statement)
        case = SubscriptionEnrollmentTests('test_monthly_enrollment_activation_collection_delivery_and_renewal')
        case.conn = conn
        case.cursor = cursor
        case.rev = save_offer(conn)
        case.test_monthly_enrollment_activation_collection_delivery_and_renewal()
    # Verify the completed transaction remains durable across connections.
    with m.db() as conn:
        assert conn.execute('SELECT COUNT(*) FROM subscription_contracts').fetchone()[0] == 1
        assert conn.execute('SELECT COUNT(*) FROM subscription_cycles').fetchone()[0] == 2
        assert conn.execute('SELECT COUNT(*) FROM subscription_deliveries').fetchone()[0] == 4
        assert conn.execute('SELECT COUNT(*) FROM subscription_payments').fetchone()[0] == 1
