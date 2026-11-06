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
    assert client.post('/api/checkout',json=value).status_code==409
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
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda _:client.post('/api/checkout',json=payload).status_code,range(2)))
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
    assert options(client)=={'revision':0,'stock':None,'variants':[],'modifiers':[]}
    assert len(client.get('/api/admin/data',auth=AUTH).json()['products'])==34


def test_untracked_stock_can_take_repeated_orders_and_be_enabled_later(client):
    zone=enable(client);config(client,stock=None)
    for _ in range(3):
        result=client.post('/api/checkout',json=purchase(zone,variant='default',mod='',qty=10,price=550))
        assert result.status_code==200,result.text
    cfg=options(client)
    assert cfg['stock'] is None
    cfg['stock']=0
    assert client.put('/api/admin/products/'+PID,auth=AUTH,json={'options':cfg}).status_code==200
    assert client.post('/api/checkout',json=purchase(zone,variant='default',mod='',qty=1,price=550)).status_code==409
    cfg=options(client);cfg['stock']=None
    assert client.put('/api/admin/products/'+PID,auth=AUTH,json={'options':cfg}).status_code==200
    assert client.post('/api/checkout',json=purchase(zone,variant='default',mod='',qty=1,price=550)).status_code==200
