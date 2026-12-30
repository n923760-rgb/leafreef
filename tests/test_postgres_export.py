from pathlib import Path
import sqlite3
import stat
import tempfile
import os
import shutil
import subprocess
import json
from contextlib import contextmanager
import pytest
from scripts.export_postgres import export_postgres, literal, TABLES
from app import main as m
from test_checkout import client, enable, order


@contextmanager
def temporary_postgres(pgserver):
    # PostgreSQL refuses root; do not bypass that protection in restricted containers.
    if os.geteuid()==0 and Path('/proc/self/uid_map').exists():
        mapped=sum(int(line.split()[2]) for line in Path('/proc/self/uid_map').read_text().splitlines())
        if mapped==1:
            pytest.skip('Runtime only maps root; PostgreSQL requires an unprivileged uid')
    # Use bundled binaries with an existing unprivileged uid; never create users.
    with tempfile.TemporaryDirectory(prefix='leafreef-pgtest-') as tmp:
        base=Path(tmp);base.chmod(0o755)
        engine=base/'engine'
        shutil.copytree(Path(pgserver.__file__).parent/'pginstall',engine)
        uid,gid=(65534,65534) if os.geteuid()==0 else (os.geteuid(),os.getegid())
        data=base/'data';data.mkdir(mode=0o700);os.chown(data,uid,gid)
        sockets=base/'sockets';sockets.mkdir(mode=0o700);os.chown(sockets,uid,gid)
        def command(*args):
            return subprocess.run(args,user=uid,group=gid,check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30)
        command(str(engine/'bin/initdb'),'-D',str(data),'-U','leafreef_test','-A','trust','--no-locale','-E','UTF8')
        command(str(engine/'bin/pg_ctl'),'-D',str(data),'-l',str(data/'test.log'),'-o',"-k "+str(sockets)+" -c listen_addresses=''",'-w','start')
        try:yield {'host':str(sockets),'dbname':'postgres','user':'leafreef_test'}
        finally:command(str(engine/'bin/pg_ctl'),'-D',str(data),'-m','immediate','-w','stop')


def test_export_is_private_no_clobber_and_preserves_source(client, tmp_path):
    before=m.DB_PATH.read_bytes()
    out=tmp_path/'migration.sql'
    counts=export_postgres(m.DB_PATH,out)
    assert set(counts)==set(TABLES) and counts['products']==34
    assert stat.S_IMODE(out.stat().st_mode)==0o600
    assert m.DB_PATH.read_bytes()==before
    original=out.read_bytes()
    with pytest.raises(FileExistsError):export_postgres(m.DB_PATH,out)
    assert out.read_bytes()==original
    with pytest.raises(ValueError):export_postgres(m.DB_PATH,tmp_path/'unsafe.sql','public')
    assert not (tmp_path/'unsafe.sql').exists()


def test_real_postgres_import_matches_all_source_rows_and_rejects_existing_schema(client,tmp_path):
    pgserver=pytest.importorskip('pgserver')
    psycopg=pytest.importorskip('psycopg')
    zone=enable(client)
    placed=client.post('/api/checkout',json=order(zone))
    assert placed.status_code==200
    with m.db() as conn:
        conn.execute('UPDATE orders SET notes=?,total=?',("تجربة ' ; DROP SCHEMA public; -- \\ \n سطر",5000000000))
        conn.execute('UPDATE products SET options_json=? WHERE id=?',('{"stock":7,"revision":0,"variants":[],"modifiers":[]}','BAS-ONI-150'))
        conn.execute("INSERT INTO stock_reservations VALUES (?,?,'default',2,'held')",(placed.json()['id'],'BAS-ONI-150'))
    out=tmp_path/'migration.sql'
    export_postgres(m.DB_PATH,out)
    with temporary_postgres(pgserver) as connection:
        with psycopg.connect(**connection,autocommit=True) as target:
                target.execute(out.read_text())
                with sqlite3.connect(m.DB_PATH) as source:
                    for table in TABLES:
                        names=[r[1] for r in source.execute('PRAGMA table_info("'+table+'")')]
                        columns=','.join('"'+n+'"' for n in names)
                        expected=source.execute('SELECT '+columns+' FROM "'+table+'"').fetchall()
                        if table=='config':expected=[(key,'0' if key=='shop_active' else value) for key,value in expected]
                        actual=target.execute('SELECT '+columns+' FROM leafreef_import."'+table+'"').fetchall()
                        assert sorted(expected,key=repr)==sorted(actual,key=repr),table
                assert target.execute("SELECT value FROM leafreef_import.config WHERE key='shop_active'").fetchone()[0]=='0'
                max_id=target.execute('SELECT max(id) FROM leafreef_import.order_events').fetchone()[0]
                new_id=target.execute("INSERT INTO leafreef_import.order_events(order_id,created,event_type,previous,current,note) VALUES (%s,'test','admin_note','','','test') RETURNING id",(placed.json()['id'],)).fetchone()[0]
                assert new_id>max_id
                with pytest.raises(psycopg.errors.DuplicateSchema):target.execute(out.read_text())
                target.execute('ROLLBACK')
                assert target.execute('SELECT count(*) FROM leafreef_import.orders').fetchone()[0]==1


def test_export_parses_as_postgresql_and_closes_only_target_intake(client,tmp_path):
    pglast=pytest.importorskip('pglast')
    with m.db() as conn:conn.execute("UPDATE config SET value='1' WHERE key='shop_active'")
    out=tmp_path/'migration.sql'
    export_postgres(m.DB_PATH,out)
    statements=pglast.parse_sql(out.read_text())
    assert len(statements)>34
    assert out.read_text().startswith('-- Leaf reef migration rehearsal')
    with m.db() as conn:assert conn.execute("SELECT value FROM config WHERE key='shop_active'").fetchone()[0]=='1'
    assert 'BIGINT' in out.read_text() and 'CREATE SCHEMA "leafreef_import"' in out.read_text()


def test_pre_003_004_source_is_refused_instead_of_exporting_unusable_schema(client,tmp_path):
    from app.pg_migrations import CRITICAL_ORDER_COLUMNS
    from scripts.export_postgres import CRITICAL_ORDER_COLUMNS as EXPORT_CRITICAL
    assert EXPORT_CRITICAL == CRITICAL_ORDER_COLUMNS
    with m.db() as conn:conn.execute('ALTER TABLE orders DROP COLUMN payment_mode')
    out=tmp_path/'migration.sql'
    with pytest.raises(ValueError,match='missing reservation/payment/delivery columns: payment_mode'):
        export_postgres(m.DB_PATH,out)
    assert not out.exists()


def test_unsupported_schema_leaves_no_export(client,tmp_path):
    with m.db() as conn:conn.execute('CREATE TABLE unexpected (id TEXT PRIMARY KEY)')
    out=tmp_path/'migration.sql'
    with pytest.raises(ValueError,match='Unexpected source tables'):
        export_postgres(m.DB_PATH,out)
    assert not out.exists()


@pytest.mark.parametrize('value',[True,1.5,2**63,-(2**63)-1,'bad\x00text'])
def test_export_rejects_unrepresentable_values(value):
    with pytest.raises(ValueError):literal(value)


@pytest.mark.parametrize('watermark',[2**63-1,'invalid'])
def test_invalid_or_exhausted_identity_does_not_publish(client,tmp_path,watermark):
    with m.db() as conn:
        conn.execute("INSERT INTO audit_log(created,action,target) VALUES ('test','test','test')")
        conn.execute("UPDATE sqlite_sequence SET seq=? WHERE name='audit_log'",(watermark,))
    out=tmp_path/'migration.sql'
    with pytest.raises(ValueError):export_postgres(m.DB_PATH,out)
    assert not out.exists()


def test_embedded_postgres_import_values_constraints_and_rollback(client,tmp_path):
    module=os.environ.get('LEAFREEF_PGLITE_MODULE')
    if not module:
        pytest.skip('Set LEAFREEF_PGLITE_MODULE to the optional PGlite ESM entry')
    zone=enable(client)
    payload=order(zone)
    payload['request_key']='a'*32
    placed=client.post('/api/checkout',json=payload)
    assert placed.status_code==200
    with m.db() as conn:
        conn.execute('UPDATE orders SET notes=?,total=?',("عربي 🌿 ' \\ ; DROP SCHEMA public; --\nالسطر التالي",2**60+1))
        conn.execute("UPDATE products SET options_json=? WHERE id=?",('{"stock":7,"revision":0,"variants":[],"modifiers":[]}','BAS-ONI-150'))
        conn.execute("INSERT INTO stock_reservations VALUES (?,?,'default',2,'held')",(placed.json()['id'],'BAS-ONI-150'))
        conn.execute("INSERT INTO product_create_requests VALUES (?,?)",('b'*32,'BAS-ONI-150'))
        conn.execute("INSERT INTO transfer_accounts VALUES ('z-wallet','wallet','تجربة','تجربة','0500000000',0)")
        conn.execute("INSERT INTO transfer_accounts VALUES ('a-wallet','wallet','تجربة ثانية','تجربة','0500000001',0)")
        # Exercise identity continuation above a large existing explicit id.
        conn.execute("UPDATE order_events SET id=9000000000")
        conn.execute("INSERT INTO audit_log(id,created,action,target) VALUES (9000000001,'test','test','test')")
        conn.execute('DELETE FROM audit_log WHERE id=9000000001')
    # Mixed case exercises correctly quoted schema names in sequence resolution.
    schema='leafreef_Rehearsal'
    out=tmp_path/'rehearsal.sql'
    export_postgres(m.DB_PATH,out,schema)
    expected={'schema':schema,'order_id':placed.json()['id'],'tables':{}}
    with sqlite3.connect(m.DB_PATH) as source:
        expected['audit_watermark']=str(source.execute("SELECT seq FROM sqlite_sequence WHERE name='audit_log'").fetchone()[0])
        expected['account_order']=[[aid,str(position)] for aid,position in source.execute('SELECT id,rowid FROM transfer_accounts ORDER BY rowid')]
        for table in TABLES:
            info=source.execute('PRAGMA table_info("'+table+'")').fetchall()
            names=[r[1] for r in info]
            types=[r[2] for r in info]
            rows=source.execute('SELECT '+','.join('"'+n+'"' for n in names)+' FROM "'+table+'"').fetchall()
            if table=='config':rows=[(k,'0' if k=='shop_active' else v) for k,v in rows]
            # Decimal strings avoid any lossy bigint conversion through JavaScript Number.
            rows=[[str(v) if typ=='INTEGER' and v is not None else v for v,typ in zip(row,types)] for row in rows]
            expected['tables'][table]={'columns':names,'types':types,'rows':rows}
    fixture=tmp_path/'expected.json'
    fixture.write_text(json.dumps(expected,ensure_ascii=False))
    result=subprocess.run(['node',str(Path(__file__).with_name('postgres_rehearsal.mjs')),str(fixture),str(out)],capture_output=True,text=True,timeout=90)
    # Full engine diagnostics may contain SQL/fixture values, so don't print stderr.
    assert result.returncode==0,'Embedded PostgreSQL rehearsal failed; inspect privately'
    assert 'PASS:' in result.stdout
