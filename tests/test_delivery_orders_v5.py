"""V5: safe delivery fees, order lifecycle and manual payment verification."""
import sqlite3
import os
import pytest
from fastapi.testclient import TestClient

os.environ.setdefault('ADMIN_PASSWORD','TEST_STRONG_PASSWORD_32_CHARACTERS')
from app import main as m
from test_checkout import delivery_slot
AUTH=('leafreef-admin','TEST_STRONG_PASSWORD_32_CHARACTERS')

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(m,'DB_PATH',tmp_path/'orders.db')
    monkeypatch.setattr(m,'ADMIN_PASS',AUTH[1])
    monkeypatch.setattr(m,'PAYMENT_KEY','')
    monkeypatch.setattr(m,'ALLOW_CHECKOUT',True)
    with TestClient(m.app, headers={'Origin': 'http://testserver'}) as c:
        yield c


def activate(c,method='bank'):
    p=c.put('/api/admin/products/BAS-ONI-150',auth=AUTH,json={'price_halalas':700,'enabled':True,'description':'بصل مقطع جاهز'})
    assert p.status_code==200,p.text
    assert c.post('/api/admin/cities',auth=AUTH,json={'city':'أبها','fee_halalas':1000,'enabled':True}).status_code==200
    zone=c.post('/api/admin/zones',auth=AUTH,json={'city':'أبها','district':'المنسك','fee_halalas':1100,'enabled':True})
    assert zone.status_code==200,zone.text
    cfg={'shop_active':True,'whatsapp':'966500000000','whatsapp_active':True,'bank_active':True,
         'bank_name':'test','bank_iban':'SA0380000000608010167519','bank_owner':'Leafreef','moyasar_active':False,
         'minimum_halalas':0,'storefront_delivery_policy':'التوصيل في الموعد','storefront_returns_policy':'الاسترجاع خلال يوم','storefront_privacy_policy':'خصوصية بيانات العميل محفوظة','storefront_terms':'شروط الشراء المعتمدة'}
    assert c.put('/api/admin/config',auth=AUTH,json=cfg).status_code==200
    return zone.json()['id']


def checkout(c,z,method='bank'):
    import uuid
    r=c.post('/api/checkout',json={'customer':'اسم تجربة','phone':'0500000000','zone_id':z,
                                   'address':'عنوان تجريبي في الحي','notes':'', 'method':method,
                                   'request_key':uuid.uuid4().hex,
                                   'items':[{'id':'BAS-ONI-150','quantity':2}],
                                   **delivery_slot()})
    assert r.status_code==200,r.text
    return r.json()


def update(c,oid,status,**kwargs):
    return c.put('/api/admin/orders/'+oid,auth=AUTH,json={'fulfilment':status,**kwargs})


def test_order_progress_and_audit_history(client):
    z=activate(client)
    r=checkout(client,z)
    oid=r['id']
    assert r['total']==2500
    assert update(client,oid,'delivered').status_code==409
    assert update(client,oid,'preparing').status_code==409
    assert update(client,oid,'accepted',verify_bank_transfer=True,note='تم التحقق من كشف البنك').status_code==200
    assert update(client,oid,'preparing',note='بدء التحضير').status_code==200
    assert update(client,oid,'delivering').status_code==200
    assert update(client,oid,'delivered',note='استلمه العميل').status_code==200
    assert update(client,oid,'new').status_code==409
    assert update(client,oid,'canceled').status_code==409
    history=client.get(f'/api/admin/orders/{oid}/history',auth=AUTH)
    assert history.status_code==200
    assert history.json()['order']['delivered_at']
    actions=[v['event_type'] for v in history.json()['events']]
    assert actions.count('fulfilment_changed')==4
    assert actions.count('bank_transfer_verified')==1
    assert 'order_created' in actions
    assert 'اسم تجربة' not in str(history.json()['events'])
    assert client.get(f'/api/admin/orders/{oid}/history').status_code==401
    assert client.get(f'/api/orders/{oid}?token={r["token"]}').json()['fulfilment']=='delivered'


def test_whatsapp_requires_actual_collection_note(client):
    z=activate(client)
    oid=checkout(client,z,method='whatsapp')['id']
    assert update(client,oid,'accepted').status_code==200
    assert update(client,oid,'preparing').status_code==200
    assert update(client,oid,'delivering').status_code==200
    assert update(client,oid,'delivered').status_code==409
    assert update(client,oid,'delivered',verify_bank_transfer=True).status_code==409
    assert update(client,oid,'delivered',confirm_collection=True,note='').status_code==400
    assert update(client,oid,'delivered',confirm_collection=True,note='تحصيل نقدي عند التسليم').status_code==200
    assert update(client,oid,'delivered',confirm_collection=True,note='تحصيل مرة ثانية').status_code==409
    actions=client.get(f'/api/admin/orders/{oid}/history',auth=AUTH).json()['events']
    assert any(e['event_type']=='manual_collection_verified' for e in actions)


def test_cancellation_restrictions_and_bad_verification(client):
    z=activate(client)
    oid=checkout(client,z)['id']
    assert update(client,oid,'new',verify_bank_transfer=True,confirm_collection=True).status_code==400
    assert update(client,oid,'canceled').status_code==200
    assert update(client,oid,'accepted').status_code==409
    assert update(client,oid,'canceled',verify_bank_transfer=True).status_code==409
    oid2=checkout(client,z)['id']
    assert update(client,oid2,'new',confirm_collection=True,note='وصل المبلغ').status_code==409
    assert update(client,oid2,'accepted',verify_bank_transfer=True).status_code==200
    assert update(client,oid2,'canceled').status_code==409


def test_shipping_snapshot_and_no_duplicate_districts(client):
    z=activate(client)
    assert client.post('/api/admin/zones',auth=AUTH,json={'city':'أبها','district':' المنسك  ','fee_halalas':999,'enabled':True}).status_code==409
    assert client.post('/api/admin/zones',auth=AUTH,json={'city':'أبها','district':'   ','fee_halalas':999,'enabled':True}).status_code in (400,422)
    r=checkout(client,z)
    assert client.put('/api/admin/zones/'+z,auth=AUTH,json={'city':'أبها','district':'المنسك','fee_halalas':2300,'enabled':True}).status_code==200
    historical=client.get('/api/admin/data',auth=AUTH).json()['orders'][0]
    assert historical['shipping']==1100 and historical['total']==2500
    assert historical['city']=='أبها'
    new=checkout(client,z)
    assert new['total']==3700
    assert client.put('/api/admin/zones/'+z,auth=AUTH,json={'city':'أبها','district':'المنسك','fee_halalas':2300,'enabled':False}).status_code==200
    assert client.post('/api/checkout',json={'customer':'س','phone':'0500000000','zone_id':z,'address':'عنوان محلي','method':'bank','items':[{'id':'BAS-ONI-150','quantity':1}]}).status_code in (400,422)
    assert client.get('/api/admin/data',auth=AUTH).json()['audit'][0]['action']=='zone_updated'


def test_store_activation_requires_explicit_server_gate(client,monkeypatch):
    monkeypatch.setattr(m,'ALLOW_CHECKOUT',False)
    body={'shop_active':True,'whatsapp':'966500000000','whatsapp_active':True,'bank_active':False,
          'bank_name':'','bank_iban':'','bank_owner':'','moyasar_active':False,'minimum_halalas':0,'storefront_delivery_policy':'التوصيل في الموعد','storefront_returns_policy':'الاسترجاع خلال يوم','storefront_privacy_policy':'خصوصية بيانات العميل محفوظة','storefront_terms':'شروط الشراء المعتمدة'}
    assert client.put('/api/admin/config',auth=AUTH,json=body).status_code==409
    assert client.get('/api/catalog').json()['shop_active'] is False


def test_catalog_only_has_sellable_products_when_shop_is_open(client):
    z=activate(client)
    assert len(client.get('/api/catalog').json()['products'])==1
    assert client.get('/api/catalog').json()['products'][0]['id']=='BAS-ONI-150'


def test_v4_orders_db_is_migrated_non_destructively(tmp_path, monkeypatch):
    path=tmp_path/'old_v4.sqlite'
    with sqlite3.connect(path) as conn:
        conn.execute('''CREATE TABLE orders (id TEXT PRIMARY KEY, token TEXT UNIQUE NOT NULL, created TEXT NOT NULL,
            customer TEXT NOT NULL, phone TEXT NOT NULL, zone_id TEXT NOT NULL, district TEXT NOT NULL, address TEXT NOT NULL,
            notes TEXT NOT NULL,items_json TEXT NOT NULL,subtotal INTEGER NOT NULL,shipping INTEGER NOT NULL,total INTEGER NOT NULL,
            method TEXT NOT NULL,payment_status TEXT NOT NULL,fulfilment_status TEXT NOT NULL DEFAULT 'new',
            invoice_id TEXT,invoice_url TEXT,invoice_token TEXT UNIQUE)''')
        conn.execute('''INSERT INTO orders (id,token,created,customer,phone,zone_id,district,address,notes,items_json,
             subtotal,shipping,total,method,payment_status) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
             ('OLD001','private','2026-10-01T00:00:00Z','قديم','0500000000','zone0','حي','مكان','', '[]',100,200,300,'bank','awaiting_transfer'))
    monkeypatch.setattr(m,'DB_PATH',path)
    m.start_db()
    with sqlite3.connect(path) as conn:
        row=conn.execute('SELECT id,total,admin_note,delivered_at FROM orders WHERE id=?',('OLD001',)).fetchone()
        assert row==('OLD001',300,'',None)
        assert conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='order_events'").fetchone()
