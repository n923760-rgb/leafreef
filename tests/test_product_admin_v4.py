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
    with TestClient(m.app, headers={'Origin': 'http://testserver'}) as c:
        yield c


def test_seed_prices_are_unapproved(client):
    assert client.get('/api/catalog').json()['products']==[]
    products=client.get('/api/admin/data',auth=AUTH).json()['products']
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
    assert all(p['id']!=pid for p in client.get('/api/catalog').json()['products'])
    p=next(p for p in client.get('/api/admin/data',auth=AUTH).json()['products'] if p['id']==pid)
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


def test_visibility_is_enforced_even_with_checkout_closed(client,monkeypatch):
    monkeypatch.setattr(m,'ALLOW_CHECKOUT',False)
    pid='BAS-ONI-150'
    assert client.get('/api/catalog').json()['products']==[]
    assert client.put('/api/admin/products/'+pid,auth=AUTH,json={'price_halalas':500,'enabled':True}).status_code==200
    assert [p['id'] for p in client.get('/api/catalog').json()['products']]==[pid]
    assert client.get('/api/catalog').json()['shop_active'] is False
    assert client.put('/api/admin/products/'+pid,auth=AUTH,json={'enabled':False}).status_code==200
    assert client.get('/api/catalog').json()['products']==[]
    m.start_db()
    assert client.get('/api/catalog').json()['products']==[]


def test_delete_preserves_real_order_snapshot_and_restore_stays_hidden(client,monkeypatch):
    monkeypatch.setattr(m,"ALLOW_CHECKOUT",True)
    from test_checkout import enable,order
    zone=enable(client)
    result=client.post('/api/checkout',json=order(zone)).json()
    path='/api/orders/'+result['id']+'?token='+result['token']
    before=client.get(path).json()
    pid='BAS-ONI-150'
    assert client.post('/api/admin/products/'+pid+'/archive').status_code==401
    assert client.post('/api/admin/products/'+pid+'/archive',auth=AUTH).status_code==200
    assert client.get(path).json()==before
    assert client.get('/api/catalog').json()['products']==[]
    assert client.post('/api/admin/products/'+pid+'/restore',auth=AUTH).status_code==200
    assert client.get('/api/catalog').json()['products']==[]


def test_catalog_accepts_more_than_bulk_batch_and_preserves_all_products(client):
    initial=client.get('/api/admin/data',auth=AUTH).json()['products']
    created=[]
    for i in range(70):
        response=client.post('/api/admin/products',auth=AUTH,json={
            'name':f'منتج إضافي {i}', 'cat':'basics','weight':150,'unit':'جم',
            'enabled':True,'price_halalas':500})
        assert response.status_code==200,response.text
        created.append(response.json()['id'])
    products=client.get('/api/admin/data',auth=AUTH).json()['products']
    assert len(products)==len(initial)+70
    assert set(created)=={p['id'] for p in client.get('/api/catalog').json()['products']}
    assert all(p['options']['stock'] is None for p in products if p['id'] in created)


def test_uploaded_product_images_keep_orientation_and_white_transparency(client):
    url='/api/admin/products/BAS-ONI-150/image'
    transparent=Image.new('RGBA',(80,100),(0,0,0,0))
    transparent.paste((220,70,30,255),(20,20,60,80))
    stream=BytesIO();transparent.save(stream,format='PNG')
    result=client.post(url,auth=AUTH,files={'image':('pack.png',stream.getvalue(),'image/png')})
    assert result.status_code==200
    with Image.open(BytesIO(client.get(result.json()['image']).content)) as stored:
        assert stored.size==(80,100)
        assert min(stored.getpixel((2,2)))>245
    portrait=Image.new('RGB',(160,80),(40,150,65))
    exif=Image.Exif();exif[274]=6
    stream=BytesIO();portrait.save(stream,format='JPEG',exif=exif)
    result=client.post(url,auth=AUTH,files={'image':('phone.jpg',stream.getvalue(),'image/jpeg')})
    assert result.status_code==200
    with Image.open(BytesIO(client.get(result.json()['image']).content)) as stored:
        assert stored.size==(80,160)
        assert not stored.getexif().get(274)
