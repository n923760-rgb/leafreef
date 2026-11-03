"""Category visibility is enforced by catalog and checkout, including legacy carts."""
import json
import sqlite3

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


def test_empty_categories_hidden_in_active_shop_only(client):
    assert len(client.get('/api/catalog').json()['categories'])==8
    enable(client)
    data=client.get('/api/catalog').json()
    assert [c['id'] for c in data['categories']]==['basics']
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
