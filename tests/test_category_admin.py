"""Category visibility is enforced by catalog and checkout, including legacy carts."""
import json
import sqlite3
import pytest

from app import main as m
from test_checkout import AUTH, client, enable, order


def update(c, category='basics', **overrides):
    value = dict(name='أساسيات الطبخ', sort=0, enabled=True)
    value.update(overrides)
    return c.put('/api/admin/categories/'+category, auth=AUTH, json=value)


def test_categories_require_auth_and_validate_names(client):
    payload=dict(name='قسم', sort=0, enabled=True)
    assert client.put('/api/admin/categories/basics', json=payload).status_code==401
    assert update(client, name='   ').status_code==422
    assert update(client, sort=-1).status_code==422
    assert update(client, category='missing').status_code==404
    existing=client.get('/api/admin/data',auth=AUTH).json()['categories'][1]['name']
    assert update(client, name=existing).status_code==409


def test_rename_order_and_audit_persist(client):
    assert update(client, name='  تجهيز الطبخ  ', sort=90).status_code==200
    categories=client.get('/api/catalog').json()['categories']
    assert categories[-1]['id']=='basics'
    assert categories[-1]['name']=='تجهيز الطبخ'
    data=client.get('/api/admin/data',auth=AUTH).json()
    event=data['audit'][0]
    assert event['action']=='category_updated'
    assert json.loads(event['after_json'])['name']=='تجهيز الطبخ'
    assert len(data['categories'])==8



def test_category_icon_and_description_are_owner_editable_and_legacy_updates_preserve_them(client):
    payload = dict(name='صناديق المناسبات', sort=82, enabled=True,
                   emoji=' 🎁 ', description='  تجهيزات خاصة حسب المناسبة  ')
    created = client.post('/api/admin/categories', auth=AUTH, json=payload)
    assert created.status_code == 200, created.text
    cid = created.json()['id']

    def read_admin():
        categories = client.get('/api/admin/data', auth=AUTH).json()['categories']
        return next(category for category in categories if category['id'] == cid)

    category = read_admin()
    assert category['emoji'] == '🎁'
    assert category['description'] == 'تجهيزات خاصة حسب المناسبة'
    assert any(c['id'] == cid and c['emoji'] == '🎁'
               and c['description'] == category['description']
               for c in client.get('/api/catalog').json()['categories'])

    legacy_update = dict(name='صناديق المناسبات الجديدة', sort=83, enabled=True)
    assert client.put('/api/admin/categories/' + cid, auth=AUTH, json=legacy_update).status_code == 200
    assert read_admin()['emoji'] == '🎁'
    assert read_admin()['description'] == 'تجهيزات خاصة حسب المناسبة'

    edited = dict(legacy_update, emoji='🥕', description='  خلطات جديدة  ')
    assert client.put('/api/admin/categories/' + cid, auth=AUTH, json=edited).status_code == 200
    assert read_admin()['emoji'] == '🥕'
    assert read_admin()['description'] == 'خلطات جديدة'

    edited.update(emoji=' ', description='   ')
    assert client.put('/api/admin/categories/' + cid, auth=AUTH, json=edited).status_code == 200
    assert read_admin()['emoji'] == '🌿'
    assert read_admin()['description'] == ''
    assert client.put('/api/admin/categories/' + cid, auth=AUTH,
                      json={**edited, 'emoji': 'x' * 9}).status_code == 422
    assert client.put('/api/admin/categories/' + cid, auth=AUTH,
                      json={**edited, 'description': 'x' * 301}).status_code == 422

    events = client.get('/api/admin/data', auth=AUTH).json()['audit']
    assert any(e['action'] == 'category_updated' and e['target'] == cid
               and json.loads(e['after_json'])['emoji'] == '🥕'
               for e in events)


def test_new_category_default_icon_and_empty_description(client):
    payload = dict(name='قسم جديد مرن', sort=999, enabled=False)
    response = client.post('/api/admin/categories', auth=AUTH, json=payload)
    assert response.status_code == 200, response.text
    cid = response.json()['id']
    categories = client.get('/api/admin/data', auth=AUTH).json()['categories']
    saved = next(c for c in categories if c['id'] == cid)
    assert saved['emoji'] == '🌿'
    assert saved['description'] == ''
    assert saved['enabled'] == 0


def test_hidden_category_blocks_stale_cart_and_can_be_restored(client):
    zone=enable(client)
    assert update(client, enabled=False).status_code==200
    catalog=client.get('/api/catalog').json()
    assert all(c['id']!='basics' for c in catalog['categories'])
    assert all(p['cat']!='basics' for p in catalog['products'])
    assert client.post('/api/checkout',json=order(zone)).status_code==409
    assert len(client.get('/api/admin/data',auth=AUTH).json()['products'])==34
    assert update(client, enabled=True).status_code==200
    assert client.post('/api/checkout',json=order(zone)).status_code==200


def test_enabled_categories_remain_visible_even_when_empty(client):
    assert len(client.get('/api/catalog').json()['categories'])==8
    enable(client)
    data=client.get('/api/catalog').json()
    assert len(data['categories'])==8
    assert update(client,category='cut',name='خضار مقطعة',enabled=False).status_code==200
    assert all(c['id']!='cut' for c in client.get('/api/catalog').json()['categories'])
    assert len(client.get('/api/admin/data',auth=AUTH).json()['categories'])==8


def test_hiding_category_preserves_existing_order(client):
    zone=enable(client)
    result=client.post('/api/checkout',json=order(zone)).json()
    path=f"/api/orders/{result['id']}?token={result['token']}"
    before=client.get(path).json()
    assert update(client, name='اسم جديد', enabled=False).status_code==200
    assert client.get(path).json()==before


def test_legacy_migration_and_backup_restore(client, tmp_path, monkeypatch):
    with sqlite3.connect(m.DB_PATH) as conn:
        conn.execute("UPDATE categories SET name='اسم محفوظ' WHERE id='basics'")
        conn.execute('ALTER TABLE categories DROP COLUMN enabled')
    legacy_backup=tmp_path/'legacy-backup.db'
    with sqlite3.connect(m.DB_PATH) as src, sqlite3.connect(legacy_backup) as dest:
        src.backup(dest)
    for path in (m.DB_PATH, legacy_backup):
        monkeypatch.setattr(m,'DB_PATH',path)
        m.start_db()
        m.start_db()
        with sqlite3.connect(path) as conn:
            assert conn.execute('SELECT count(*) FROM categories').fetchone()[0]==8
            assert conn.execute('SELECT count(*) FROM products').fetchone()[0]==34
            assert conn.execute("SELECT name,enabled FROM categories WHERE id='basics'").fetchone()==('اسم محفوظ',1)



def test_archive_restore_preserves_products_orders_and_original_ids(client):
    zone=enable(client)
    placed=client.post('/api/checkout',json=order(zone)).json()
    tracking=f"/api/orders/{placed['id']}?token={placed['token']}"
    before=client.get(tracking).json()
    for _ in range(2): assert client.post('/api/admin/categories/basics/archive',auth=AUTH).status_code==200
    data=client.get('/api/admin/data',auth=AUTH).json()
    assert len(data['categories'])==8 and len(data['products'])==34
    category=next(c for c in data['categories'] if c['id']=='basics')
    assert category['archived'] and not category['enabled']
    assert client.get(tracking).json()==before
    assert not client.get('/api/catalog').json()['products']
    assert client.post('/api/checkout',json=order(zone)).status_code==409
    assert client.put('/api/admin/categories/basics/visibility',auth=AUTH,json={'enabled':True}).status_code==409
    assert update(client).status_code==409
    for _ in range(2): assert client.post('/api/admin/categories/basics/restore',auth=AUTH).status_code==200
    category=next(c for c in client.get('/api/admin/data',auth=AUTH).json()['categories'] if c['id']=='basics')
    assert not category['archived'] and not category['enabled']
    assert client.put('/api/admin/categories/basics/visibility',auth=AUTH,json={'enabled':True}).status_code==200
    assert client.post('/api/checkout',json=order(zone)).status_code==200
    with m.db() as conn:
        assert conn.execute("SELECT count(*) FROM audit_log WHERE action='category_archived' AND target='basics'").fetchone()[0]==1
        assert conn.execute("SELECT count(*) FROM audit_log WHERE action='category_restored' AND target='basics'").fetchone()[0]==1


def test_archive_and_visibility_auth_validation_and_product_assignment(client):
    for action in ('archive','restore'):
        assert client.post('/api/admin/categories/basics/'+action).status_code==401
        assert client.post('/api/admin/categories/missing/'+action,auth=AUTH).status_code==404
    assert client.put('/api/admin/categories/basics/visibility',json={'enabled':False}).status_code==401
    assert client.put('/api/admin/categories/basics/visibility',auth=AUTH,json={}).status_code==422
    assert client.post('/api/admin/categories/basics/archive',auth=AUTH).status_code==200
    product=dict(name='منتج تجريبي',cat='basics',weight=150)
    assert client.post('/api/admin/products',auth=AUTH,json=product).status_code==409
    assert client.put('/api/admin/products/CUT-CAR-500',auth=AUTH,json={'cat':'basics'}).status_code==409
    assert client.put('/api/admin/products/bulk',auth=AUTH,json={'ids':['CUT-CAR-500'],'action':'move','category_id':'basics'}).status_code==409
    assert client.post('/api/admin/products/BAS-ONI-150/duplicate',auth=AUTH).status_code==409
    # Existing products remain editable and can leave the archived category.
    assert client.put('/api/admin/products/BAS-ONI-150',auth=AUTH,json={'cat':'basics','description':'وصف جديد'}).status_code==200
    assert client.put('/api/admin/products/BAS-ONI-150',auth=AUTH,json={'cat':'cut'}).status_code==200


def test_archive_survives_restart_and_config_save(client):
    assert client.post('/api/admin/categories/basics/archive',auth=AUTH).status_code==200
    m.start_db()
    cfg=dict(shop_active=False,whatsapp_active=False,bank_active=False,moyasar_active=False,minimum_halalas=0)
    assert client.put('/api/admin/config',auth=AUTH,json=cfg).status_code==200
    data=client.get('/api/admin/data',auth=AUTH).json()
    assert next(c for c in data['categories'] if c['id']=='basics')['archived']
    assert all(c['id']!='basics' for c in client.get('/api/catalog').json()['categories'])


def test_archive_rolls_back_metadata_and_visibility_if_audit_fails(client,monkeypatch):
    def fail(*args,**kwargs): raise RuntimeError('synthetic audit failure')
    monkeypatch.setattr(m,'audit',fail)
    with pytest.raises(RuntimeError,match='synthetic audit failure'):
        client.post('/api/admin/categories/basics/archive',auth=AUTH)
    category=next(c for c in client.get('/api/admin/data',auth=AUTH).json()['categories'] if c['id']=='basics')
    assert not category['archived'] and category['enabled']==1
    assert any(c['id']=='basics' for c in client.get('/api/catalog').json()['categories'])
