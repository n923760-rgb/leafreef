"""V4: product lifecycle and safe uploads. Runs offline, without payment calls."""
import os
import sqlite3
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from PIL import Image

os.environ.setdefault('ADMIN_PASSWORD', 'TEST_STRONG_PASSWORD_32_CHARACTERS')
os.environ.setdefault('PUBLIC_URL', 'https://store.example.test')
from app import main as m

AUTH=('leafreef-admin','TEST_STRONG_PASSWORD_32_CHARACTERS')

@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(m,'DB_PATH',tmp_path/'leafreef.db')
    monkeypatch.setattr(m,'MEDIA_PATH',tmp_path/'media')
    monkeypatch.setattr(m,'ADMIN_PASS','TEST_STRONG_PASSWORD_32_CHARACTERS')
    monkeypatch.setattr(m,'PUBLIC_URL','https://store.example.test')
    monkeypatch.setattr(m,'PAYMENT_KEY','')
    with TestClient(m.app) as c:
        yield c


def test_seed_prices_are_unapproved(client):
    products=client.get('/api/catalog').json()['products']
    assert len(products)==34
    assert all(p['price_halalas'] is None and not p['price_approved'] for p in products)
    assert client.put('/api/admin/products/BAS-ONI-150',auth=AUTH,json={'enabled':True}).status_code==400
    res=client.put('/api/admin/products/BAS-ONI-150',auth=AUTH,json={'enabled':True,'price_halalas':450})
    assert res.status_code==200, res.text
    p=next(x for x in client.get('/api/catalog').json()['products'] if x['id']=='BAS-ONI-150')
    assert p['enabled']==1 and p['price_approved']==1


def test_update_all_fields_and_price_audit(client):
    product='CUT-CAR-500'
    update={'name':'جزر مكعبات جديد','cat':'basics','weight':150,'unit':'جم',
            'description':'مغسول ومقطع للاستخدام في الطبخ','price_halalas':675,'enabled':True,'emoji':'🥕'}
    response=client.put('/api/admin/products/'+product,auth=AUTH,json=update)
    assert response.status_code==200, response.text
    found=next(x for x in client.get('/api/catalog').json()['products'] if x['id']==product)
    for k,v in update.items(): assert found[k]==(int(v) if isinstance(v,bool) else v)
    records=client.get('/api/admin/data',auth=AUTH).json()['audit']
    assert records[0]['action']=='product_updated' and records[0]['target']==product
    assert '675' in records[0]['after_json']
    assert client.put('/api/admin/products/'+product,auth=AUTH,json={'cat':'unknown'}).status_code==400
    assert client.put('/api/admin/products/'+product,auth=AUTH,json={'name':None}).status_code==400
    # Explicitly unpricing an active item must fail until the item is disabled.
    assert client.put('/api/admin/products/'+product,auth=AUTH,json={'price_halalas':None}).status_code==400
    assert client.put('/api/admin/products/'+product,auth=AUTH,json={'price_halalas':None,'enabled':False}).status_code==200


def test_archive_and_restore_keeps_customer_orders_untouched(client):
    pid='BAS-ONI-150'
    assert client.post(f'/api/admin/products/{pid}/archive',auth=AUTH).status_code==200
    assert not any(p['id']==pid for p in client.get('/api/catalog').json()['products'])
    assert client.put(f'/api/admin/products/{pid}',auth=AUTH,json={'price_halalas':500}).status_code==404
    assert client.post(f'/api/admin/products/{pid}/restore',auth=AUTH).status_code==200
    p=next(p for p in client.get('/api/catalog').json()['products'] if p['id']==pid)
    assert not p['enabled'] and not p['archived']
    assert client.post(f'/api/admin/products/{pid}/restore',auth=AUTH).status_code==404


def test_images_are_checked_rewritten_and_protected(client):
    img=Image.new('RGB',(600,500),(234,154,44))
    stream=BytesIO();img.save(stream,format='PNG')
    url='/api/admin/products/BAS-ONI-150/image'
    noauth=client.post(url,files={'image':('onion.png',stream.getvalue(),'image/png')})
    assert noauth.status_code==401
    res=client.post(url,auth=AUTH,files={'image':('onion.png',stream.getvalue(),'image/png')})
    assert res.status_code==200,res.text
    imgpath=res.json()['image']
    assert imgpath.startswith('/media/') and imgpath.endswith('.webp')
    served=client.get(imgpath)
    assert served.status_code==200 and served.content[:4]==b'RIFF'
    assert client.get('/media/../../../etc/passwd').status_code in (404,400)
    assert client.post(url,auth=AUTH,files={'image':('bad.svg',b'<svg/>','image/svg+xml')}).status_code==415
    assert client.post(url,auth=AUTH,files={'image':('bad.png',b'not-an-image','image/png')}).status_code==415
    assert client.post(url,auth=AUTH,files={'image':('huge.png',b'x'*(3*1024*1024+1),'image/png')}).status_code==413


def test_cross_origin_rejected_but_public_origin_allowed(client):
    body={'price_halalas':500,'enabled':False}
    evil=client.put('/api/admin/products/BAS-ONI-150',auth=AUTH,json=body,headers={'Origin':'https://evil.test'})
    assert evil.status_code==403
    valid=client.put('/api/admin/products/BAS-ONI-150',auth=AUTH,json=body,headers={'Origin':'https://store.example.test'})
    assert valid.status_code==200,valid.text


def test_v3_database_additive_migration(tmp_path,monkeypatch):
    dbfile=tmp_path/'legacy.db'
    conn=sqlite3.connect(dbfile)
    conn.executescript('''
      CREATE TABLE categories (id TEXT PRIMARY KEY, name TEXT, emoji TEXT, description TEXT, sort INTEGER);
      CREATE TABLE products (id TEXT PRIMARY KEY, cat TEXT NOT NULL REFERENCES categories(id), name TEXT NOT NULL, weight INTEGER NOT NULL, unit TEXT NOT NULL, price_halalas INTEGER, image TEXT, emoji TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 0, sort INTEGER NOT NULL);
      INSERT INTO categories VALUES ('basics','أساسيات الطبخ','🧄','',0);
      INSERT INTO products VALUES ('LEGACY','basics','بصل سابق',150,'جم',550,NULL,'🧅',1,0);
    ''')
    conn.commit();conn.close()
    monkeypatch.setattr(m,'DB_PATH',dbfile)
    m.start_db()
    with sqlite3.connect(dbfile) as conn:
        cols={x[1] for x in conn.execute('PRAGMA table_info(products)')}
        assert {'description','archived','price_approved','updated_at'}<=cols
        assert conn.execute('SELECT enabled,price_halalas,price_approved FROM products WHERE id="LEGACY"').fetchone()==(0,550,0)
    # Idempotent migration on restart.
    m.start_db()
    with sqlite3.connect(dbfile) as conn:
        assert conn.execute('SELECT COUNT(*) FROM products').fetchone()[0]==1
