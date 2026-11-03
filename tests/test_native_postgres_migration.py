"""Full synthetic SQLite migration qualification on an explicit native test DB."""
import os
import sqlite3
import uuid

import pytest

from app import main as m
from scripts.export_postgres import TABLES, export_postgres
from native_postgres_harness import native_database
from test_checkout import client, enable, order


pytestmark = pytest.mark.skipif(
    os.environ.get('LEAFREEF_PG_TEST_ENGINE') != 'native',
    reason='Requires explicit standalone PostgreSQL qualification',
)


def test_native_migration_rows_identities_constraints_and_atomicity(client, tmp_path):
    import psycopg
    from psycopg.sql import SQL, Identifier

    zone = enable(client)
    payload = {**order(zone), 'request_key': 'c' * 32}
    placed = client.post('/api/checkout', json=payload)
    assert placed.status_code == 200
    order_id = placed.json()['id']
    with m.db() as source:
        source.execute('UPDATE orders SET notes=?,total=?', (
            "عربي 🌿 ' \\ ; DROP SCHEMA public; --\nالسطر التالي", 2**60 + 1))
        source.execute('UPDATE products SET options_json=? WHERE id=?', (
            '{"stock":7,"revision":0,"variants":[],"modifiers":[]}', 'BAS-ONI-150'))
        source.execute("INSERT INTO stock_reservations VALUES (?,?,'default',2,'held')",
                       (order_id, 'BAS-ONI-150'))
        source.execute('INSERT INTO product_create_requests VALUES (?,?)',
                       ('b' * 32, 'BAS-ONI-150'))
        source.execute("INSERT INTO transfer_accounts VALUES ('z-wallet','wallet','تجربة','تجربة','0500000000',0)")
        source.execute("INSERT INTO transfer_accounts VALUES ('a-wallet','wallet','تجربة ثانية','تجربة','0500000001',0)")
        source.execute('UPDATE order_events SET id=9000000000')
        source.execute("INSERT INTO audit_log(id,created,action,target) VALUES (9000000001,'test','test','test')")
        source.execute('DELETE FROM audit_log WHERE id=9000000001')

    schema = 'leafreef_qa_' + uuid.uuid4().hex
    out = tmp_path / 'migration.sql'
    before = m.DB_PATH.read_bytes()
    export_postgres(m.DB_PATH, out, schema)
    assert m.DB_PATH.read_bytes() == before
    with native_database(out, schema) as url:
        with psycopg.connect(url, autocommit=True, connect_timeout=5) as target:
            def table(name):
                return SQL('{}.{}').format(Identifier(schema), Identifier(name))

            target.execute("SET statement_timeout='30s'")
            with sqlite3.connect(m.DB_PATH) as source:
                for name in TABLES:
                    names = [row[1] for row in source.execute('PRAGMA table_info("' + name + '")')]
                    columns = SQL(',').join(map(Identifier, names))
                    expected = source.execute('SELECT ' + ','.join('"' + col + '"' for col in names)
                                              + ' FROM "' + name + '"').fetchall()
                    if name == 'config':
                        expected = [(key, '0' if key == 'shop_active' else value) for key, value in expected]
                    actual = target.execute(SQL('SELECT {} FROM {}').format(columns, table(name))).fetchall()
                    assert sorted(expected, key=repr) == sorted(actual, key=repr), name
                accounts = source.execute('SELECT id,rowid FROM transfer_accounts ORDER BY rowid').fetchall()
                assert target.execute(SQL('SELECT id,legacy_rowid FROM {} ORDER BY legacy_rowid')
                                      .format(table('transfer_accounts'))).fetchall() == accounts
                watermark = source.execute("SELECT seq FROM sqlite_sequence WHERE name='audit_log'").fetchone()[0]

            new_id = target.execute(SQL("INSERT INTO {}(order_id,created,event_type,previous,current,note) "
                                        "VALUES (%s,'test','admin_note','','','test') RETURNING id")
                                    .format(table('order_events')), (order_id,)).fetchone()[0]
            assert new_id > 9000000000
            audit_id = target.execute(SQL("INSERT INTO {}(created,action,target) VALUES ('test','test','test') RETURNING id")
                                      .format(table('audit_log'))).fetchone()[0]
            assert audit_id > watermark
            with pytest.raises(psycopg.errors.DuplicateSchema):
                target.execute(out.read_text())
            target.execute('ROLLBACK')
            assert target.execute(SQL('SELECT count(*) FROM {}').format(table('orders'))).fetchone()[0] == 1

            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                target.execute(SQL("INSERT INTO {}(order_id,created,event_type,previous,current) "
                                   "VALUES ('missing','test','test','','')").format(table('order_events')))
            with pytest.raises(psycopg.errors.CheckViolation):
                target.execute(SQL("INSERT INTO {} VALUES (%s,'BAS-ONI-150','invalid',0,'held')")
                               .format(table('stock_reservations')), (order_id,))
            with pytest.raises(psycopg.errors.UniqueViolation):
                target.execute(SQL('INSERT INTO {} SELECT * FROM {}').format(table('orders'), table('orders')))

            broken_schema = 'leafreef_qa_' + uuid.uuid4().hex
            broken = tmp_path / 'broken.sql'
            broken.write_text(out.read_text().replace('"' + schema + '"', '"' + broken_schema + '"')
                              .replace('COMMIT;', 'INSERT INTO "' + broken_schema + '".orders(id) VALUES (\'invalid\');\nCOMMIT;'))
            with pytest.raises(psycopg.errors.NotNullViolation):
                with native_database(broken, broken_schema):
                    pytest.fail('Invalid import must not publish a schema')
            assert target.execute('SELECT 1 FROM pg_namespace WHERE nspname=%s', (broken_schema,)).fetchone() is None
            assert target.execute(SQL('SELECT count(*) FROM {}').format(table('orders'))).fetchone()[0] == 1
    assert m.DB_PATH.read_bytes() == before
