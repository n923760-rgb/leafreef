"""Server-priced discounts, immutable history, capacity and retry behavior."""
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest

from app import main as m
from test_checkout import client, AUTH, enable, order
from test_postgres_orders import pg_client, sqlite_client


def create(c, **changes):
    revision=c.get('/api/admin/coupons',auth=AUTH).json()['revision']
    values={'revision':revision,'code':'LEAF10','kind':'percent','percent':10,'enabled':True,**changes}
    response=c.post('/api/admin/coupons',auth=AUTH,json=values)
    assert response.status_code==200,response.text
    doc=response.json()
    return doc,values


def edit(c, doc, values, **changes):
    return c.put('/api/admin/coupons/'+doc['items'][0]['id'],auth=AUTH,
                 json={**values,'revision':doc['revision'],**changes})


def quote(c, zone, code='LEAF10', quantity=2):
    return c.post('/api/checkout/quote',json={'zone_id':zone,'coupon_code':code,
                 'items':[{'id':'BAS-ONI-150','quantity':quantity}]})


def checkout(c, zone, code='LEAF10', **changes):
    body={**order(zone,'whatsapp'),'coupon_code':code,**changes}
    return c.post('/api/checkout',json=body)


def lifecycle(c):
    zone=enable(c,'whatsapp');doc,values=create(c)
    preview=quote(c,zone).json()
    assert preview['subtotal']==1100 and preview['discount_halalas']==110
    assert preview['shipping']==1200 and preview['total']==2190
    assert 'id' not in preview['coupon']
    assert c.get('/api/admin/coupons',auth=AUTH).json()['items'][0]['used']==0
    key='c'*32
    result=checkout(c,zone,' leaf10 ',request_key=key,expected_total_halalas=2190)
    assert result.status_code==200,result.text
    saved=result.json();assert saved['total']==2190
    doc=c.get('/api/admin/coupons',auth=AUTH).json()
    assert doc['items'][0]['used']==1
    assert edit(c,doc,values,percent=80,enabled=False).status_code==200
    retry=checkout(c,zone,'LEAF10',request_key=key,expected_total_halalas=2190)
    assert retry.json()['id']==saved['id']
    details=c.get('/api/orders/'+saved['id'],params={'token':saved['token']}).json()
    assert details['discount']['percent']==10 and details['discount']['code']=='LEAF10'
    assert details['discount']['discount_halalas']==110
    assert details['subtotal']+details['shipping']-details['discount']['discount_halalas']==details['total']
    admin=c.get('/api/admin/data',auth=AUTH).json()['orders'][0]
    assert admin['discount']==details['discount']


def test_coupon_lifecycle(client):lifecycle(client)


def test_coupon_postgres(pg_client):lifecycle(pg_client)


def test_free_delivery_and_immutable_snapshot(client):
    zone=enable(client);create(client,kind='free_shipping',percent=0)
    data=quote(client,zone).json()
    assert data['shipping']==0 and data['total']==1100 and data['shipping_discount_halalas']==1200
    saved=checkout(client,zone).json()
    details=client.get('/api/orders/'+saved['id'],params={'token':saved['token']}).json()
    assert details['shipping']==0 and details['discount']['original_shipping']==1200


@pytest.mark.parametrize('changes,message',[
    ({'enabled':False},'غير مفعّل'),
    ({'expires_at':(datetime.now(timezone.utc)-timedelta(seconds=5)).isoformat()},'انتهت'),
    ({'minimum_halalas':2000},'الحد الأدنى'),
])
def test_invalid_eligibility_never_creates_order(client,changes,message):
    zone=enable(client);create(client,**changes)
    assert quote(client,zone).status_code==409
    response=checkout(client,zone);assert response.status_code==409
    assert message in response.json()['detail']
    assert client.get('/api/admin/data',auth=AUTH).json()['orders']==[]


def test_rounding_caps_and_minimum_before_discount(client):
    zone=enable(client);doc,values=create(client,percent=33,maximum_discount_halalas=100)
    assert quote(client,zone,quantity=1).json()['discount_halalas']==100
    changed=edit(client,doc,values,percent=1,maximum_discount_halalas=None);assert changed.status_code==200
    # 550 halalas * 1% = 5.5; round half up to six halalas, never float money.
    assert quote(client,zone,quantity=1).json()['discount_halalas']==6
    cfg=client.get('/api/admin/data',auth=AUTH).json()['config']
    with m.db() as conn:conn.execute("UPDATE config SET value='1100' WHERE key='minimum_halalas'")
    assert quote(client,zone).status_code==200
    assert checkout(client,zone).status_code==200


def capacity(c):
    zone=enable(c);create(c,maximum_uses=1)
    # Preview does not claim capacity; both clients must be rechecked at submit.
    assert quote(c,zone).status_code==200 and quote(c,zone).status_code==200
    def submit(i):return checkout(c,zone,request_key=hashlib.md5(str(i).encode()).hexdigest()).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:statuses=list(pool.map(submit,(1,2)))
    assert sorted(statuses)==[200,409]
    assert c.get('/api/admin/coupons',auth=AUTH).json()['items'][0]['used']==1
    assert len(c.get('/api/admin/data',auth=AUTH).json()['orders'])==1


def test_concurrent_capacity_sqlite(client):capacity(client)


def test_concurrent_capacity_postgres(pg_client):capacity(pg_client)


def test_quote_price_mismatch_and_stock_rollback(client):
    zone=enable(client);doc,values=create(client)
    options={'revision':0,'stock':3,'variants':[],'modifiers':[]}
    assert client.put('/api/admin/products/BAS-ONI-150',auth=AUTH,json={'options':options}).status_code==200
    assert quote(client,zone).status_code==200
    stale=checkout(client,zone,expected_total_halalas=1)
    assert stale.status_code==409 and stale.json()['detail']['code']=='quote_changed'
    product=next(p for p in client.get('/api/admin/data',auth=AUTH).json()['products'] if p['id']=='BAS-ONI-150')
    assert product['options']['stock']==3
    assert client.get('/api/admin/coupons',auth=AUTH).json()['items'][0]['used']==0
    assert edit(client,doc,values,percent=20).status_code==200
    assert checkout(client,zone,expected_total_halalas=2190).status_code==409


def test_forged_discount_amounts_are_ignored_and_duplicate_code_rejected(client):
    zone=enable(client);doc,values=create(client)
    saved=checkout(client,zone,discount_halalas=999999,percent=100,total=0,shipping=0)
    assert saved.status_code==200 and saved.json()['total']==2190
    fresh=client.get('/api/admin/coupons',auth=AUTH).json()['revision']
    assert client.post('/api/admin/coupons',auth=AUTH,json={**values,'revision':fresh,'code':'leaf10'}).status_code==409
    assert client.post('/api/admin/coupons',auth=AUTH,json={**values,'revision':fresh,'code':'   '}).status_code==422


def test_coupon_snapshot_survives_offline_backup(client,tmp_path):
    from scripts.data_archive import backup,restore
    import sqlite3
    zone=enable(client);create(client);saved=checkout(client,zone).json()
    path=tmp_path/'archive.zip';destination=tmp_path/'restored'
    backup(m.DB_PATH,m.MEDIA_PATH,path);restore(path,destination)
    with sqlite3.connect(destination/'leafreef.db') as conn:
        config=conn.execute('SELECT value FROM config WHERE key=?',(m.coupons.KEY,)).fetchone()[0]
        snapshot=conn.execute('SELECT note FROM order_events WHERE order_id=? AND event_type=?',(saved['id'],m.coupons.EVENT)).fetchone()[0]
    assert json.loads(config)[0]['code']=='LEAF10'
    assert json.loads(snapshot)['discount_halalas']==110


def test_admin_auth_revision_validation_and_no_public_code_list(client):
    zone=enable(client);doc,values=create(client)
    assert client.get('/api/admin/coupons').status_code==401
    assert client.post('/api/admin/coupons',json=values).status_code==401
    assert edit(client,doc,values,code='NEWCODE').status_code==409
    assert client.post('/api/admin/coupons',auth=AUTH,json=values).status_code==409
    for changes in ({'percent':101},{'percent':0},{'percent':True},{'percent':1.5},
                    {'expires_at':'2026-12-01T12:00:00'},
                    {'kind':'free_shipping','percent':10},{'maximum_uses':0},{'code':'<script>'}):
        assert client.post('/api/admin/coupons',auth=AUTH,json={**values,**changes}).status_code==422
    response=edit(client,doc,values,percent=12);assert response.status_code==200
    assert edit(client,doc,values,percent=15).status_code==409
    assert 'LEAF10' not in client.get('/api/catalog').text
    assert quote(client,zone,'UNKNOWN').status_code==409


def test_existing_retry_fingerprint_remains_valid(client):
    zone=enable(client);body={**order(zone,'whatsapp'),'request_key':'d'*32}
    saved=client.post('/api/checkout',json=body).json()
    # Recreate the pre-coupon payload fingerprint to represent a stored old order.
    from app.main import Checkout
    previous=Checkout(**body).model_dump(exclude={'request_key','coupon_code','expected_total_halalas','location_url'})
    for _i in previous['items']: _i.pop('box_choices', None)  # pre-box-choices payload
    fingerprint=hashlib.sha256(json.dumps(previous,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    with m.db() as conn:conn.execute('UPDATE checkout_requests SET fingerprint=? WHERE request_key=?',(fingerprint,body['request_key']))
    assert client.post('/api/checkout',json=body).json()['id']==saved['id']


def test_failed_order_transaction_does_not_consume_coupon(client,monkeypatch):
    zone=enable(client);create(client)
    original=m.coupons.record
    def failure(*args):original(*args);raise RuntimeError('synthetic failure after coupon event')
    monkeypatch.setattr(m.coupons,'record',failure)
    with pytest.raises(RuntimeError):checkout(client,zone)
    assert client.get('/api/admin/coupons',auth=AUTH).json()['items'][0]['used']==0
    assert client.get('/api/admin/data',auth=AUTH).json()['orders']==[]


def test_landing_config_persists_without_exposing_hidden_products(client):
    enable(client)
    original=client.get('/api/admin/data',auth=AUTH).json()['config']
    fields={'shop_active':True,'whatsapp':'966500000000','whatsapp_active':True,'bank_active':True,
            'bank_iban':'SA0380000000608010167519','moyasar_active':False,'minimum_halalas':0,
            'storefront_about':'اختبار <صريح>','storefront_featured_ids':['BAS-ONI-150']}
    assert client.put('/api/admin/config',auth=AUTH,json=fields).status_code==200
    copy=client.get('/api/catalog').json()['storefront']
    assert copy['about']=='اختبار <صريح>' and copy['featured_ids']==['BAS-ONI-150']
    assert client.put('/api/admin/products/BAS-ONI-150',auth=AUTH,json={'enabled':False}).status_code==200
    assert client.get('/api/catalog').json()['storefront']['featured_ids']==[]
    assert client.put('/api/admin/config',auth=AUTH,json={**fields,'storefront_featured_ids':['does-not-exist']}).status_code==400
