"""Disposable PostgreSQL service recovery rehearsal; no production backup CLI."""
from contextlib import contextmanager
import os
import re
import stat
import subprocess
import uuid
from urllib.parse import unquote, urlsplit, urlunsplit

import pytest
from fastapi.testclient import TestClient

from app import main as m
from native_postgres_harness import native_database, validate_test_url
from scripts.export_postgres import TABLES, export_postgres
from scripts.postgres_bundle import create, stage
from test_checkout import AUTH, client, enable, order

native_only = pytest.mark.skipif(os.environ.get('LEAFREEF_PG_TEST_ENGINE') != 'native',
                                reason='Requires disposable native PostgreSQL service and Docker client')


def cli_scope(url, container):
    database = validate_test_url(url)
    user = unquote(urlsplit(url).username)
    if not re.fullmatch(r'[a-f0-9]{64}', container or ''):
        raise ValueError('Use the explicit disposable CI service container ID')
    if not re.fullmatch(r'[a-z_][a-z0-9_]{0,62}', user):
        raise ValueError('Use a simple dedicated test role')
    return database, user


def pg_tool(container, tool, user, database, *options, data=None):
    result = subprocess.run(['docker', 'exec', '-i', container, tool,
                             '--no-password', '--username=' + user, '--dbname=' + database,
                             *options], input=data, capture_output=True, timeout=45)
    # Never expose database dumps, DSNs or diagnostic rows in test output.
    return result


@contextmanager
def fresh_database(url, name):
    validate_test_url(url)
    if not re.fullmatch(r'leafreef_test_r_[a-f0-9]{32}', name):
        raise ValueError('Use a fresh random recovery test database')
    import psycopg
    from psycopg.sql import SQL, Identifier
    parsed = urlsplit(url)
    target_url = urlunsplit(parsed._replace(path='/' + name))
    validate_test_url(target_url)
    with psycopg.connect(url, autocommit=True, connect_timeout=5) as control:
        if control.execute('SELECT 1 FROM pg_database WHERE datname=%s', (name,)).fetchone():
            raise RuntimeError('Recovery target already exists; refusing to replace or clean it')
        control.execute(SQL('CREATE DATABASE {} TEMPLATE template0').format(Identifier(name)))
        try:
            yield target_url
        finally:
            # Drop only this context's database. No FORCE or termination of other sessions.
            control.execute(SQL('DROP DATABASE {}').format(Identifier(name)))


@pytest.mark.parametrize('container', ['', 'postgres', '-' + 'a' * 63, 'A' * 64])
def test_recovery_rejects_ambiguous_container(container):
    with pytest.raises(ValueError):
        cli_scope('postgresql://leafreef_qa@127.0.0.1/leafreef_test_ci', container)


@pytest.mark.parametrize('url', ['postgresql://leafreef_qa@remote.example/leafreef_test_ci',
                                 'postgresql://leafreef_qa@127.0.0.1/production',
                                 'postgresql://bad%20role@127.0.0.1/leafreef_test_ci'])
def test_recovery_rejects_unsafe_connection(url):
    with pytest.raises(ValueError):
        cli_scope(url, 'a' * 64)


@native_only
@pytest.mark.parametrize('corrupt', [False, True], ids=['restore', 'reject-truncated'])
def test_native_backup_restore(client, tmp_path, monkeypatch, corrupt):
    import psycopg
    from psycopg.sql import SQL, Identifier

    url = os.environ.get('LEAFREEF_NATIVE_PG_TEST_URL', '')
    container = os.environ.get('LEAFREEF_PG_TEST_CONTAINER', '')
    source_name, user = cli_scope(url, container)
    zone = enable(client)
    placed = client.post('/api/checkout', json={**order(zone), 'request_key': 'e' * 32})
    assert placed.status_code == 200
    order_id = placed.json()['id']
    with m.db() as conn:
        conn.execute('UPDATE orders SET notes=?,total=?', ("استعادة 🌿 ' \\ \n بيانات اختبار", 2**60 + 1))
        conn.execute("INSERT INTO transfer_accounts VALUES ('z','wallet','تجربة','تجربة','0500000000',0)")
        conn.execute("INSERT INTO transfer_accounts VALUES ('a','bank','تجربة ثانية','تجربة','SA0000000000000000000000',0)")
        conn.execute('UPDATE order_events SET id=9000000000')
        conn.execute("INSERT INTO audit_log(id,created,action,target) VALUES (9000000001,'test','test','test')")
        conn.execute('DELETE FROM audit_log WHERE id=9000000001')
        conn.execute("INSERT INTO stock_reservations VALUES (?,?,'default',2,'held')", (order_id, 'BAS-ONI-150'))
        conn.execute('INSERT INTO product_create_requests VALUES (?,?)', ('f' * 32, 'BAS-ONI-150'))
    before = m.DB_PATH.read_bytes()
    schema = 'leafreef_qa_' + uuid.uuid4().hex
    sql = tmp_path / 'source.sql'
    export_postgres(m.DB_PATH, sql, schema)

    def table(name):
        return SQL('{}.{}').format(Identifier(schema), Identifier(name))

    def snapshot(conn):
        rows = {name: sorted(conn.execute(SQL('SELECT * FROM {}').format(table(name))).fetchall(), key=repr)
                for name in TABLES}
        sequences = conn.execute('SELECT sequencename,last_value FROM pg_sequences WHERE schemaname=%s ORDER BY sequencename',
                                 (schema,)).fetchall()
        return rows, sequences

    with native_database(sql, schema):
        with psycopg.connect(url, autocommit=True, connect_timeout=5) as source:
            expected = snapshot(source)
            dump = pg_tool(container, 'pg_dump', user, source_name,
                           '--format=custom', '--no-owner', '--no-privileges', '--schema=' + schema)
            assert dump.returncode == 0, 'Disposable database dump failed; diagnostics withheld'
            assert dump.stdout.startswith(b'PGDMP')
            backup = tmp_path / 'private.dump'
            fd = os.open(backup, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, 'wb') as output:
                output.write(dump.stdout)
            assert stat.S_IMODE(backup.stat().st_mode) == 0o600
            media = tmp_path / 'source-media'
            media.mkdir()
            (media / 'synthetic.webp').write_bytes(b'synthetic image bytes')
            private = tmp_path / 'synthetic.env'
            private.write_text('SYNTHETIC_SETTINGS=only\n')
            private.chmod(0o600)
            bundle = tmp_path / 'recovery.zip'
            create(backup, media, private, bundle)
            recovered = tmp_path / 'recovery-stage'
            stage(bundle, recovered)
            assert (recovered / 'private.env').read_bytes() == private.read_bytes()
            assert (recovered / 'media/synthetic.webp').read_bytes() == (media / 'synthetic.webp').read_bytes()
            assert (recovered / 'database.dump').read_bytes() == backup.read_bytes()
            backup = recovered / 'database.dump'
            target_name = 'leafreef_test_r_' + uuid.uuid4().hex
            with fresh_database(url, target_name) as target_url:
                with pytest.raises(RuntimeError, match='already exists'):
                    with fresh_database(url, target_name):
                        pytest.fail('Existing database must never be replaced')
                with psycopg.connect(target_url, autocommit=True, connect_timeout=5) as target:
                    assert target.execute('SELECT 1 FROM pg_namespace WHERE nspname=%s', (schema,)).fetchone() is None
                    archive = backup.read_bytes()
                    if corrupt:
                        archive = archive[:len(archive) // 2]
                    restored = pg_tool(container, 'pg_restore', user, target_name,
                                       '--exit-on-error', '--single-transaction', '--no-owner', '--no-privileges', data=archive)
                    if corrupt:
                        assert restored.returncode != 0, 'Truncated archive must fail restoration'
                        assert target.execute('SELECT 1 FROM pg_namespace WHERE nspname=%s', (schema,)).fetchone() is None
                    else:
                        assert restored.returncode == 0, 'Disposable database restore failed; diagnostics withheld'
                        assert snapshot(target) == expected
                        assert target.execute(SQL("SELECT value FROM {} WHERE key='shop_active'").format(table('config'))).fetchone()[0] == '0'
                        new_id = target.execute(SQL("INSERT INTO {}(created,action,target) VALUES ('test','test','test') RETURNING id")
                                                .format(table('audit_log'))).fetchone()[0]
                        assert new_id > 9000000001
                        event_id = target.execute(SQL("INSERT INTO {}(order_id,created,event_type,previous,current) VALUES (%s,'test','test','','') RETURNING id")
                                                  .format(table('order_events')), (order_id,)).fetchone()[0]
                        assert event_id > 9000000000
                        with pytest.raises(psycopg.errors.ForeignKeyViolation):
                            target.execute(SQL("INSERT INTO {}(order_id,created,event_type,previous,current) VALUES ('missing','test','test','','')")
                                           .format(table('order_events')))
                        with pytest.raises(psycopg.errors.CheckViolation):
                            target.execute(SQL("INSERT INTO {} VALUES (%s,'BAS-ONI-150','bad',0,'held')")
                                           .format(table('stock_reservations')), (order_id,))
                        with pytest.raises(psycopg.errors.UniqueViolation):
                            target.execute(SQL('INSERT INTO {} SELECT * FROM {}').format(table('orders'), table('orders')))
                if not corrupt:
                    for name, value in {'DB_BACKEND': 'postgres-preview', 'DATABASE_URL': target_url,
                                        'PG_SCHEMA': schema, 'ALLOW_CHECKOUT': False,
                                        'ALLOW_LIVE_PAYMENTS': False, 'PAYMENT_KEY': ''}.items():
                        monkeypatch.setattr(m, name, value)
                    with TestClient(m.app, headers={'Origin': 'http://testserver'}) as admin:
                        assert admin.get('/api/admin/data').status_code == 401
                        data = admin.get('/api/admin/data', auth=AUTH)
                        assert data.status_code == 200
                        assert len(data.json()['orders']) == 1
                        assert admin.post('/api/checkout', json=order(zone)).status_code == 409
            assert snapshot(source) == expected
    assert m.DB_PATH.read_bytes() == before
