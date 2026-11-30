import os
from pathlib import Path
import subprocess
import socket
import tempfile
import time

import pytest
from fastapi.testclient import TestClient
from app import database as d
from app import main as m
from scripts.export_postgres import export_postgres
from test_checkout import client, AUTH, order


@pytest.mark.parametrize('sql,values,expected',[
    ('SELECT ?',(1,),'SELECT %s'),
    ("SELECT '?' AS literal, ?",('عربي',),"SELECT '?' AS literal, %s"),
    ("SELECT 'it''s ? 50%' WHERE x=?",(1,),"SELECT 'it''s ? 50%%' WHERE x=%s"),
    ('SELECT "col?" WHERE x=?',(1,),'SELECT "col?" WHERE x=%s'),
])
def test_binding_preserves_sql_literals(sql,values,expected):
    assert d.parameter_sql(sql,len(values))==expected


@pytest.mark.parametrize('sql,count',[("SELECT ?",0),("SELECT '?",0),('SELECT ?; DROP TABLE products',1),('SELECT $bad$',0),('SELECT ? -- comment',1),('SELECT /* comment */ ?',1)])
def test_unsupported_binding_is_rejected(sql,count):
    with pytest.raises(ValueError):d.parameter_sql(sql,count)


@pytest.mark.parametrize('changes',[
    {'backend':'other'}, {'backend':'sqlite','url':'postgresql://private'},
    {'url':''},{'schema':'public'},{'schema':'leafreef_test,public'},
    {'checkout':True},{'live_payments':True},{'payment_key':'sk_test_example'},
])
def test_preview_gates_fail_closed(changes):
    args=dict(backend='postgres-preview',url='postgresql://localhost/test',schema='leafreef_test',checkout=False,live_payments=False,payment_key='')
    args.update(changes)
    with pytest.raises(RuntimeError):d.validate_preview(**args)


def test_sqlite_failed_operation_rolls_back(tmp_path):
    path=tmp_path/'leafreef.db'
    with d.sqlite_database(path) as conn:conn.execute('CREATE TABLE sample(id INTEGER PRIMARY KEY)')
    with pytest.raises(RuntimeError):
        with d.sqlite_database(path) as conn:
            d.begin_write(conn)
            conn.execute('INSERT INTO sample VALUES(1)')
            raise RuntimeError('simulated failure')
    with d.sqlite_database(path) as conn:assert conn.execute('SELECT count(*) FROM sample').fetchone()[0]==0


def test_connection_error_does_not_expose_dsn(monkeypatch):
    psycopg=pytest.importorskip('psycopg')
    def unavailable(*args,**kwargs):raise psycopg.OperationalError('private-password-and-host')
    monkeypatch.setattr(psycopg,'connect',unavailable)
    with pytest.raises(RuntimeError) as error:d.connect_postgres('postgresql://private-password-and-host')
    assert 'private' not in str(error.value) and error.value.__suppress_context__


def test_postgres_preview_admin_over_real_driver(client,tmp_path,monkeypatch):
    if not all(os.environ.get(k) for k in ('LEAFREEF_PGLITE_MODULE','LEAFREEF_PGLITE_SOCKET_MODULE')):
        pytest.skip('Set optional embedded PostgreSQL and socket module paths')
    pytest.importorskip('psycopg')
    sql=tmp_path/'source.sql'
    export_postgres(m.DB_PATH,sql)
    # Bind only loopback; no external listener or real credentials.
    with tempfile.TemporaryDirectory(prefix='leafreef-wire-') as temp:
        root=Path(temp);ready=root/'ready'
        with socket.socket() as probe:
            probe.bind(('127.0.0.1',0));port=probe.getsockname()[1]
        process=subprocess.Popen(['node',str(Path(__file__).with_name('postgres_preview_server.mjs')),str(sql),str(port),str(ready)],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        try:
            deadline=time.monotonic()+30
            while not ready.exists() and process.poll() is None and time.monotonic()<deadline:time.sleep(.05)
            assert ready.exists(),'Embedded wire server did not become ready'
            monkeypatch.setattr(m,'DB_BACKEND','postgres-preview')
            monkeypatch.setattr(m,'DATABASE_URL',f'postgresql://postgres@127.0.0.1:{port}/postgres?sslmode=disable')
            monkeypatch.setattr(m,'PG_SCHEMA','leafreef_import')
            monkeypatch.setattr(m,'ALLOW_CHECKOUT',False)
            monkeypatch.setattr(m,'ALLOW_LIVE_PAYMENTS',False)
            monkeypatch.setattr(m,'PAYMENT_KEY','')
            with TestClient(m.app, headers={'Origin': 'http://testserver'}) as pg:
                assert pg.get('/api/admin/data').status_code==401
                initial=pg.get('/api/admin/data',auth=AUTH)
                assert initial.status_code==200
                assert len(initial.json()['products'])==34
                catalog=pg.get('/api/catalog')
                assert catalog.status_code==200 and catalog.json()['shop_active'] is False
                settings={'shop_active':False,'whatsapp_active':False,'bank_active':False,'moyasar_active':False,'minimum_halalas':5000}
                assert pg.put('/api/admin/config',auth=AUTH,json=settings).status_code==200
                assert pg.get('/api/catalog').json()['minimum_halalas']==5000
                assert pg.put('/api/admin/config',auth=AUTH,json={**settings,'shop_active':True}).status_code==409
                category=pg.post('/api/admin/categories',auth=AUTH,json={'name':'قسم تجريبي','sort':100,'enabled':False})
                assert category.status_code==200
                product=pg.post('/api/admin/products',auth=AUTH,json={'name':"منتج عربي ' 🌿",'cat':category.json()['id'],'weight':150,'price_halalas':750,'description':'وصف\nتجريبي','enabled':False})
                assert product.status_code==200
                pid=product.json()['id']
                assert pg.put('/api/admin/products/'+pid,auth=AUTH,json={'price_halalas':950}).status_code==200
                account={'name':'محفظة اختبار','owner':'تجربة','reference':'0500000000','enabled':False}
                assert pg.post('/api/admin/transfer-accounts',auth=AUTH,json=account).status_code==200
                account['name']='محفظة ثانية'
                assert pg.post('/api/admin/transfer-accounts',auth=AUTH,json=account).status_code==200
                current=pg.get('/api/admin/data',auth=AUTH).json()
                assert [a['name'] for a in current['transfer_accounts']]==['محفظة اختبار','محفظة ثانية']
                assert all('legacy_rowid' not in a for a in current['transfer_accounts'])
                product=next(p for p in current['products'] if p['id']==pid)
                assert product['price_halalas']==950 and product['description']=='وصف\nتجريبي'
                assert pg.post('/api/checkout',json=order('none')).status_code==409
                # A failure after a write rolls back the whole PostgreSQL transaction.
                with pytest.raises(RuntimeError):
                    with m.db() as conn:
                        d.begin_write(conn)
                        conn.execute('UPDATE products SET price_halalas=? WHERE id=?',(1,pid))
                        raise RuntimeError('test rollback')
                with pytest.raises(RuntimeError,match='transaction rolled back') as error:
                    with m.db() as conn:conn.execute('SELECT missing_private_column FROM products')
                assert 'missing_private_column' not in str(error.value)
            # New lifespan + new connections must see the committed data.
            with TestClient(m.app, headers={'Origin': 'http://testserver'}) as restarted:
                data=restarted.get('/api/admin/data',auth=AUTH).json()
                assert next(p for p in data['products'] if p['id']==pid)['price_halalas']==950
            with m.db() as conn:conn.execute("UPDATE config SET value='1' WHERE key='shop_active'")
            with pytest.raises(RuntimeError,match='closed imported store'):
                with TestClient(m.app, headers={'Origin': 'http://testserver'}):pass
            with m.db() as conn:
                assert conn.execute("SELECT value FROM config WHERE key='shop_active'").fetchone()[0]=='1'
                conn.execute("UPDATE config SET value='0' WHERE key='shop_active'")
                conn.execute('ALTER TABLE transfer_accounts ALTER COLUMN legacy_rowid DROP IDENTITY')
            with pytest.raises(RuntimeError,match='Re-export'):
                with TestClient(m.app, headers={'Origin': 'http://testserver'}):pass
            # The original SQLite data remains separate.
            with d.sqlite_database(m.DB_PATH) as source:
                assert source.execute('SELECT 1 FROM products WHERE id=?',(pid,)).fetchone() is None
        finally:
            process.terminate()
            try:process.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill();process.communicate(timeout=5)
