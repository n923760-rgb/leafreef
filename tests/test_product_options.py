import copy
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor

from app import main as m
from test_checkout import AUTH, client, enable, order

PID='BAS-ONI-150'


def config(c, stock=3):
    value={'revision':0,'stock':stock,'variants':[{'id':'large','name':'عبوة كبيرة','weight':500,'price_halalas':1200,'stock':2,'enabled':True}],
           'modifiers':[{'id':'sliced','name':'شرائح','extra_halalas':100,'enabled':True,'variant_ids':[]}]}
    result=c.put('/api/admin/products/'+PID,auth=AUTH,json={'options':value})
    assert result.status_code==200,result.text
    return value


def options(c):
    return next(p['options'] for p in c.get('/api/admin/data',auth=AUTH).json()['products'] if p['id']==PID)


def explicit_config(c, enabled=True):
    value={'revision':0,'package_mode':'explicit','stock':None,
           'variants':[{'id':'family','name':'عبوة عائلية','weight':750,'price_halalas':1800,'stock':None,'enabled':enabled}],
           'modifiers':[{'id':'diced','name':'مكعبات','extra_halalas':125,'enabled':True,'variant_ids':['family']}]}
    result=c.put('/api/admin/products/'+PID,auth=AUTH,json={'options':value})
    assert result.status_code==200,result.text
    return value


def purchase(zone, variant='large', mod='sliced', qty=1, price=1300):
    value=order(zone,quantity=qty)
    value['items'][0].update(variant_id=variant,modifier_ids=[mod] if mod else [],expected_unit_halalas=price)
    return value


def test_variant_and_modifier_snapshot_with_independent_stock(client):
    zone=enable(client);config(client)
    result=client.post('/api/checkout',json=purchase(zone))
    assert result.status_code==200,result.text
    assert result.json()['total']==2500
    o=client.get('/api/admin/data',auth=AUTH).json()['orders'][0]
    line=json.loads(o['items_json'])[0]
    assert (line['weight'],line['variant_name'],line['modifiers'][0]['name'],line['unit_halalas'])==(500,'عبوة كبيرة','شرائح',1300)
    cfg=options(client)
    assert cfg['stock']==3 and cfg['variants'][0]['stock']==1
    cfg['variants'][0]['price_halalas']=1500
    assert client.put('/api/admin/products/'+PID,auth=AUTH,json={'options':cfg}).status_code==200
    after=client.get('/api/admin/data',auth=AUTH).json()['orders'][0]
    assert after['items_json']==o['items_json']


def test_explicit_packages_are_source_of_truth_without_legacy_default(client):
    zone=enable(client);explicit_config(client)
    p=next(p for p in client.get('/api/catalog').json()['products'] if p['id']==PID)
    assert p['options']['package_mode']=='explicit'
    assert [v['id'] for v in p['options']['variants']]==['family']
    payload=order(zone,quantity=1)
    payload['items'][0].update(variant_id='default',modifier_ids=[],expected_unit_halalas=550)
    assert client.post('/api/checkout',json=payload).status_code==409
    payload['items'][0].update(variant_id='family',modifier_ids=['diced'],expected_unit_halalas=1925)
    result=client.post('/api/checkout',json=payload)
    assert result.status_code==200,result.text


def test_explicit_product_without_enabled_package_is_not_purchasable(client):
    zone=enable(client);explicit_config(client,enabled=False)
    assert not any(p['id']==PID for p in client.get('/api/catalog').json()['products'])
    payload=order(zone,quantity=1)
    payload['items'][0].update(variant_id='family',modifier_ids=[],expected_unit_halalas=1800)
    assert client.post('/api/checkout',json=payload).status_code==409


def test_explicit_price_is_recomputed_server_side(client):
    zone=enable(client);explicit_config(client)
    payload=order(zone,quantity=1)
    payload['items'][0].update(variant_id='family',modifier_ids=['diced'],expected_unit_halalas=1)
    assert client.post('/api/checkout',json=payload).json()['detail']['code']=='price_changed'


def test_quotes_invalid_options_and_incompatible_modifiers(client):
    zone=enable(client);config(client)
    assert client.post('/api/checkout',json=purchase(zone,price=1)).json()['detail']['code']=='price_changed'
    assert client.post('/api/checkout',json=purchase(zone,variant='unknown')).status_code==409
    assert client.post('/api/checkout',json=purchase(zone,mod='unknown')).status_code==409
    cfg=options(client);cfg['modifiers'][0]['variant_ids']=['default']
    assert client.put('/api/admin/products/'+PID,auth=AUTH,json={'options':cfg}).status_code==200
    assert client.post('/api/checkout',json=purchase(zone)).status_code==409
    assert options(client)['variants'][0]['stock']==2


def test_disabled_options_hidden_and_cannot_order(client):
    zone=enable(client);config(client)
    cfg=options(client);cfg['variants'][0]['enabled']=False;cfg['modifiers'][0]['enabled']=False
    assert client.put('/api/admin/products/'+PID,auth=AUTH,json={'options':cfg}).status_code==200
    p=next(p for p in client.get('/api/catalog').json()['products'] if p['id']==PID)
    assert p['options']['variants']==[] and p['options']['modifiers']==[]
    assert client.post('/api/checkout',json=purchase(zone)).status_code==409


def test_stale_admin_cannot_overwrite_order_reservation(client):
    zone=enable(client);config(client)
    stale=options(client)
    assert client.post('/api/checkout',json=purchase(zone)).status_code==200
    assert client.put('/api/admin/products/'+PID,auth=AUTH,json={'options':stale}).status_code==409
    assert options(client)['variants'][0]['stock']==1


def test_preparation_methods_share_stock_and_failure_rolls_back(client):
    zone=enable(client);config(client,stock=1)
    value=purchase(zone,variant='default',mod='',price=550)
    value['items'].append(purchase(zone,variant='default',price=650)['items'][0])
    quoted = client.post('/api/checkout/quote', json={'zone_id':zone,'items':value['items']})
    assert quoted.status_code == 409
    result = client.post('/api/checkout', json=value)
    assert result.status_code == 409
    assert quoted.json()['detail'] == result.json()['detail']
    assert result.json()['detail']['code'] == 'availability_changed'
    assert options(client)['stock']==1
    with sqlite3.connect(m.DB_PATH) as conn:
        assert conn.execute('SELECT count(*) FROM orders').fetchone()[0]==0


def test_reservation_cancel_releases_once(client):
    zone=enable(client);config(client)
    result=client.post('/api/checkout',json=purchase(zone)).json()
    for _ in range(2):
        assert client.put('/api/admin/orders/'+result['id'],auth=AUTH,json={'fulfilment':'canceled'}).status_code==200
    assert options(client)['variants'][0]['stock']==2


def test_prepared_cancellation_does_not_restock_food(client):
    zone=enable(client);config(client)
    oid=client.post('/api/checkout',json=purchase(zone)).json()['id']
    for state in ('accepted','preparing','canceled'):
        assert client.put('/api/admin/orders/'+oid,auth=AUTH,json={'fulfilment':state}).status_code==200
    assert options(client)['variants'][0]['stock']==1


def test_concurrent_last_package_not_oversold(client):
    zone=enable(client);config(client,stock=1)
    payload=purchase(zone,variant='default',mod='',price=550)
    # Two distinct buyers: distinct attempt keys, one last package.
    attempts=[{**payload,'request_key':k*32} for k in 'ef']
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda body:client.post('/api/checkout',json=body).status_code,attempts))
    assert sorted(results)==[200,409]
    assert options(client)['stock']==0


def test_options_require_auth_and_reject_invalid_configuration(client):
    value=config(client)
    assert client.put('/api/admin/products/'+PID,json={'options':options(client)}).status_code==401
    cfg=options(client);cfg['variants'].append(copy.deepcopy(cfg['variants'][0]))
    assert client.put('/api/admin/products/'+PID,auth=AUTH,json={'options':cfg}).status_code==400
    cfg=options(client);cfg['variants']=[]
    assert client.put('/api/admin/products/'+PID,auth=AUTH,json={'options':cfg}).status_code==409
    cfg=options(client);cfg['stock']=-1
    assert client.put('/api/admin/products/'+PID,auth=AUTH,json={'options':cfg}).status_code==422


def test_unknown_invoice_creation_keeps_stock_for_review(client,monkeypatch):
    zone=enable(client,'moyasar');config(client)
    from fastapi import HTTPException
    async def fail(*args,**kwargs):
        raise HTTPException(502,'uncertain provider result')
    monkeypatch.setattr(m,'moyasar_call',fail)
    payload=purchase(zone);payload['method']='moyasar'
    assert client.post('/api/checkout',json=payload).status_code==502
    assert options(client)['variants'][0]['stock']==1
    oid=client.get('/api/admin/data',auth=AUTH).json()['orders'][0]['id']
    assert client.put('/api/admin/orders/'+oid,auth=AUTH,json={'fulfilment':'canceled'}).status_code==409


def test_shared_stock_reservation_aggregates_and_releases_all_choices(client):
    zone=enable(client);config(client,stock=3)
    value=purchase(zone,variant='default',mod='',price=550)
    value['items'].append(purchase(zone,variant='default',price=650)['items'][0])
    result=client.post('/api/checkout',json=value)
    assert result.status_code==200,result.text
    assert options(client)['stock']==1
    assert client.put('/api/admin/orders/'+result.json()['id'],auth=AUTH,json={'fulfilment':'canceled'}).status_code==200
    assert options(client)['stock']==3


def test_cannot_drop_stock_tracking_with_live_reservation(client):
    zone=enable(client);config(client)
    assert client.post('/api/checkout',json=purchase(zone)).status_code==200
    cfg=options(client);cfg['variants'][0]['stock']=None
    assert client.put('/api/admin/products/'+PID,auth=AUTH,json={'options':cfg}).status_code==409


def test_minimum_order_failure_rolls_back_stock(client):
    zone=enable(client);config(client)
    with sqlite3.connect(m.DB_PATH) as conn:
        conn.execute("UPDATE config SET value='100000' WHERE key='minimum_halalas'")
    assert client.post('/api/checkout',json=purchase(zone)).status_code==409
    assert options(client)['variants'][0]['stock']==2


def test_legacy_product_options_migration_is_repeatable(client):
    with sqlite3.connect(m.DB_PATH) as conn:
        conn.execute('ALTER TABLE products DROP COLUMN options_json')
    m.start_db();m.start_db()
    assert options(client)=={'revision':0,'stock':None,'cost_halalas':None,'variants':[],'modifiers':[]}
    assert len(client.get('/api/admin/data',auth=AUTH).json()['products'])==34


def test_untracked_stock_can_take_repeated_orders_and_be_enabled_later(client):
    zone=enable(client);config(client,stock=None)
    # Distinct phones: this test is about untracked stock, not the
    # per-phone active-unpaid cap covered in test_reservation_limits.
    for index in range(3):
        payload=purchase(zone,variant='default',mod='',qty=10,price=550)
        payload['phone']=f'050000001{index}'
        result=client.post('/api/checkout',json=payload)
        assert result.status_code==200,result.text
    cfg=options(client)
    assert cfg['stock'] is None
    cfg['stock']=0
    assert client.put('/api/admin/products/'+PID,auth=AUTH,json={'options':cfg}).status_code==200
    assert client.post('/api/checkout',json=purchase(zone,variant='default',mod='',qty=1,price=550)).status_code==409
    cfg=options(client);cfg['stock']=None
    assert client.put('/api/admin/products/'+PID,auth=AUTH,json={'options':cfg}).status_code==200
    assert client.post('/api/checkout',json=purchase(zone,variant='default',mod='',qty=1,price=550)).status_code==200


def _new_unapproved_product(c, price=1000):
    """Created disabled, so the base price stays unapproved (price_approved=0)."""
    result=c.post('/api/admin/products',auth=AUTH,json={
        'name':'منتج اختبار الاعتماد','cat':'basics','weight':150,'unit':'جم',
        'price_halalas':price,'enabled':False})
    assert result.status_code==200,result.text
    return result.json()['id']


def _legacy_variant_value(revision=0):
    return {'revision':revision,'package_mode':'legacy','stock':None,
            'variants':[{'id':'v1','name':'عبوة كبيرة','weight':500,'price_halalas':2000,'stock':None,'enabled':True}],
            'modifiers':[]}


def test_legacy_activation_requires_an_approved_positive_base_price(client):
    enable(client)
    pid=_new_unapproved_product(client,1000)
    value=_legacy_variant_value()
    assert client.put('/api/admin/products/'+pid,auth=AUTH,json={'options':value}).status_code==200
    # Legacy sells the base package, so an unapproved base price must not activate.
    assert client.put('/api/admin/products/'+pid,auth=AUTH,json={'enabled':True}).status_code==400
    # Explicit mode is the supported way to sell configured packages only.
    explicit=dict(value,revision=value['revision']+1,package_mode='explicit')
    assert client.put('/api/admin/products/'+pid,auth=AUTH,json={'options':explicit,'enabled':True}).status_code==200


def test_enabled_legacy_with_unapproved_base_is_hidden_and_rejected(client):
    zone=enable(client)
    pid=_new_unapproved_product(client,1000)
    assert client.put('/api/admin/products/'+pid,auth=AUTH,json={'options':_legacy_variant_value()}).status_code==200
    # Simulate a legacy row activated before this guard existed.
    with m.db() as conn:
        conn.execute('UPDATE products SET enabled=1 WHERE id=?',(pid,))
    product=next(p for p in client.get('/api/catalog').json()['products'] if p['id']==pid)
    assert product['legacy_default'] is False
    assert [v['id'] for v in product['options']['variants']]==['v1']
    payload=order(zone,quantity=1)
    payload['items'][0].update(id=pid,variant_id='default',modifier_ids=[],expected_unit_halalas=1000)
    assert client.post('/api/checkout/quote',json={'zone_id':zone,'items':payload['items']}).status_code==409
    assert client.post('/api/checkout',json=payload).status_code==409
    # The explicitly configured package is still sellable.
    payload['items'][0].update(variant_id='v1',expected_unit_halalas=2000)
    assert client.post('/api/checkout/quote',json={'zone_id':zone,'items':payload['items']}).status_code==200


def test_invalid_package_mode_fails_closed_without_a_legacy_default(client):
    zone=enable(client)
    pid=_new_unapproved_product(client,1000)
    with m.db() as conn:
        conn.execute('UPDATE products SET options_json=?, enabled=1 WHERE id=?',
                     (json.dumps({'revision':1,'package_mode':'bogus','stock':None,'variants':[],'modifiers':[]}),pid))
    assert not any(p['id']==pid for p in client.get('/api/catalog').json()['products'])
    payload=order(zone,quantity=1)
    payload['items'][0].update(id=pid,variant_id='default',modifier_ids=[],expected_unit_halalas=1000)
    assert client.post('/api/checkout/quote',json={'zone_id':zone,'items':payload['items']}).status_code==409


def test_approved_legacy_default_remains_sellable(client):
    zone=enable(client)
    payload=order(zone,quantity=1)
    payload['items'][0].update(variant_id='default',modifier_ids=[],expected_unit_halalas=550)
    assert client.post('/api/checkout/quote',json={'zone_id':zone,'items':payload['items']}).status_code==200
    assert client.post('/api/checkout',json=payload).status_code==200


def test_sqlite_restart_keeps_enabled_explicit_product_with_valid_variant(client):
    zone=enable(client)
    pid=_new_unapproved_product(client,1000)
    explicit={'revision':0,'package_mode':'explicit','stock':None,
              'variants':[{'id':'v1','name':'عبوة كبيرة','weight':500,'price_halalas':2000,'stock':None,'enabled':True}],
              'modifiers':[]}
    assert client.put('/api/admin/products/'+pid,auth=AUTH,json={'options':explicit,'enabled':True}).status_code==200

    def row(pid):
        with m.db() as conn:
            return dict(conn.execute('SELECT enabled,price_approved FROM products WHERE id=?',(pid,)).fetchone())
    # Unapproved base price, but explicit mode sells the configured package.
    assert row(pid)=={'enabled':1,'price_approved':0}
    m.start_db()  # simulate the startup migration pass of a restart
    assert row(pid)['enabled']==1
    payload=order(zone,quantity=1)
    payload['items'][0].update(id=pid,variant_id='v1',modifier_ids=[],expected_unit_halalas=2000)
    assert client.post('/api/checkout/quote',json={'zone_id':zone,'items':payload['items']}).status_code==200
    # The same pass still disables legacy products with an unapproved base price.
    legacy_pid=_new_unapproved_product(client,1000)
    with m.db() as conn:
        conn.execute('UPDATE products SET enabled=1 WHERE id=?',(legacy_pid,))
    m.start_db()
    assert row(legacy_pid)['enabled']==0
    # An explicit product whose only package is disabled stays enabled but is not
    # purchasable; it must not be dropped automatically.
    disabled=dict(explicit,revision=explicit['revision']+1,
                  variants=[{**explicit['variants'][0],'enabled':False}])
    assert client.put('/api/admin/products/'+pid,auth=AUTH,json={'options':disabled}).status_code==200
    m.start_db()
    assert row(pid)['enabled']==1
    assert client.post('/api/checkout/quote',json={'zone_id':zone,'items':payload['items']}).status_code==409


def test_catalog_parses_options_once_per_visible_product(client, monkeypatch):
    enable(client)
    original = m.product_options.read_options
    calls = []
    def counted(product):
        calls.append(product['id'])
        return original(product)
    monkeypatch.setattr(m.product_options, 'read_options', counted)
    response = client.get('/api/catalog')
    assert response.status_code == 200, response.text
    assert calls
    assert len(calls) == len(set(calls))
    assert PID in {p['id'] for p in response.json()['products']}
    assert {p['id'] for p in response.json()['products']} <= set(calls)
