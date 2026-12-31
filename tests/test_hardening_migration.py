"""Migration 008 hardening: SQLite fresh constraints, export CHECK
transfer, PG template contract, operations epoch summary."""
import os
import sqlite3

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault('ADMIN_PASSWORD', 'TEST_STRONG_PASSWORD_32_CHARACTERS')
from app import main as m  # noqa: E402
from app import pg_migrations  # noqa: E402
from scripts.export_postgres import check_expressions, export_postgres, validate_check  # noqa: E402
from test_checkout import AUTH, client, enable  # noqa: F401,E402


def test_fresh_sqlite_constraints_enforced(client):
    zone = enable(client)
    with m.db() as conn:
        # UNIQUE(city,district)
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO zones VALUES ('dup','أبها','المنسك',1,1)")
    with m.db() as conn:
        # FK orders.zone_id -> zones(id)
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO orders (id,token,created,customer,phone,zone_id,"
                "district,address,notes,items_json,subtotal,shipping,total,"
                "method,payment_status) VALUES ('o1','t1','2026-01-01T00:00:00+00:00',"
                "'c','0500000000','missing-zone','d','a','','[]',1,1,2,"
                "'bank','awaiting_transfer')")
    with m.db() as conn:
        # Amount/status CHECKs
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO orders (id,token,created,customer,phone,zone_id,"
                "district,address,notes,items_json,subtotal,shipping,total,"
                "method,payment_status) VALUES ('o2','t2','2026-01-01T00:00:00+00:00',"
                "'c','0500000000',?,'d','a','','[]',-1,1,2,"
                "'bank','awaiting_transfer')", (zone,))
    with m.db() as conn:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE zones SET fee_halalas=-5 WHERE id=?", (zone,))
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE products SET enabled=2 WHERE id='BAS-ONI-150'")


def test_existing_sqlite_with_duplicate_zones_still_boots(tmp_path, monkeypatch):
    monkeypatch.setattr(m, 'DB_PATH', tmp_path / 'leafreef.db')
    monkeypatch.setattr(m, 'MEDIA_PATH', tmp_path / 'media')
    monkeypatch.setattr(m, 'ADMIN_PASS', AUTH[1])
    with TestClient(m.app, headers={'Origin': 'http://testserver'}):
        pass
    raw = sqlite3.connect(tmp_path / 'leafreef.db')
    # Simulate a pre-008 database: no UNIQUE constraint/index at all.
    raw.execute('DROP INDEX idx_zones_city_district_unique')
    raw.execute('ALTER TABLE zones RENAME TO zones_fresh')
    raw.execute('CREATE TABLE zones (id TEXT PRIMARY KEY, city TEXT NOT NULL, '
                'district TEXT NOT NULL, fee_halalas INTEGER NOT NULL, '
                'enabled INTEGER NOT NULL DEFAULT 0)')
    raw.execute('DROP TABLE zones_fresh')
    raw.executemany("INSERT INTO zones VALUES (?,?,?,?,?)",
                    [('z1', 'أبها', 'المنسك', 100, 1),
                     ('z2', 'أبها', 'المنسك', 200, 1)])
    raw.commit(); raw.close()
    # Boot must not break on legacy duplicates; plain index fallback.
    with TestClient(m.app, headers={'Origin': 'http://testserver'}) as c:
        assert c.get('/api/health').status_code == 200
    raw = sqlite3.connect(tmp_path / 'leafreef.db')
    indexes = {row[1] for row in raw.execute("PRAGMA index_list('zones')")}
    raw.close()
    assert 'idx_zones_city_district' in indexes


def test_export_transfers_check_constraints(client, tmp_path):
    enable(client)
    out = tmp_path / 'export.sql'
    export_postgres(m.DB_PATH, out)
    sql = out.read_text(encoding='utf-8')
    for fragment in ("payment_status IN ('awaiting_payment'",
                     'refunded_halalas>=0 AND refunded_halalas<=total',
                     "kind IN ('bank','wallet')",
                     "role IN ('owner','operator','viewer')",
                     'quantity>0',
                     'created_epoch_us',
                     'FOREIGN KEY ("zone_id")'):
        assert fragment in sql, fragment


def test_export_refuses_unportable_check():
    assert check_expressions("CREATE TABLE t (a INTEGER CHECK(a>0 AND a<10))") == ['a>0 AND a<10']
    assert validate_check("a IN (1,2) AND b IS NULL", {'a', 'b'})
    with pytest.raises(ValueError):
        validate_check('length(a)>0', {'a'})
    with pytest.raises(ValueError):
        validate_check('missing>0', {'a'})


def test_008_template_contract():
    sql = pg_migrations.render_template(
        'app/migrations/008_hardening_constraints.sql', 'leafreef_preview')
    assert '{schema}' not in sql and '{schema_name}' not in sql
    assert sql.count('NOT VALID') >= len(pg_migrations.HARDENING_CONSTRAINTS)
    assert sql.count('VALIDATE CONSTRAINT') == len(pg_migrations.HARDENING_CONSTRAINTS)
    assert 'CREATE UNIQUE INDEX IF NOT EXISTS "idx_zones_city_district_unique"' in sql
    for index in pg_migrations.HARDENING_INDEXES:
        assert f'"{index}"' in sql
    pglast = pytest.importorskip('pglast')
    assert len(pglast.parse_sql(sql)) == 43
    migration = pg_migrations.SQL_MIGRATIONS[-1]
    assert migration.name == '008_hardening_constraints'
    assert migration.verify_constraints == pg_migrations.HARDENING_CONSTRAINTS
    assert migration.verify_indexes == pg_migrations.HARDENING_INDEXES
    assert migration.verify_columns == pg_migrations.EPOCH_ORDER_COLUMNS


def test_008_verification_refuses_missing_constraints():
    from test_pg_migration import FakeConnection, SCHEMA

    class Missing(FakeConnection):
        def execute(self, sql, params=None):
            if sql.startswith('SELECT conname'):
                from test_pg_migration import FakeCursor
                return FakeCursor([])
            return super().execute(sql, params)

    with pytest.raises(pg_migrations.MigrationError, match='ck_orders_amounts_nonneg'):
        pg_migrations.apply(Missing(), SCHEMA)


def test_delivered_unpaid_epoch_summary_mixed_offsets():
    from datetime import datetime, timezone

    from app.operations import backfill_order_epochs, delivered_unpaid_summary
    conn = sqlite3.connect(':memory:')
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE orders (id TEXT PRIMARY KEY, created TEXT, "
                 "delivered_at TEXT, fulfilment_status TEXT, "
                 "payment_status TEXT, total INTEGER, "
                 "created_epoch_us INTEGER, delivered_epoch_us INTEGER)")
    rows = [
        # Delivered 2026-12-01T00:00+03 == 2026-11-30T21:00Z (oldest, >48h)
        ('a', '2026-11-29T00:00:00+00:00', '2026-12-01T00:00:00+03:00',
         'delivered', 'awaiting_transfer', 500),
        # No delivered_at: falls back to created (also >48h at `now`)
        ('b', '2026-12-02T12:00:00+00:00', None,
         'delivered', 'expired', 700),
        # Recent claim, not overdue
        ('c', '2026-12-04T00:00:00+00:00', '2026-12-05T11:00:00+00:00',
         'delivered', 'awaiting_payment', 300),
        # Paid/test-paid are not claims
        ('d', '2026-11-01T00:00:00+00:00', '2026-11-02T00:00:00+00:00',
         'delivered', 'paid', 999),
        ('e', '2026-11-01T00:00:00+00:00', '2026-11-02T00:00:00+00:00',
         'delivered', 'test_paid', 999),
    ]
    conn.executemany("INSERT INTO orders (id,created,delivered_at,"
                     "fulfilment_status,payment_status,total) "
                     "VALUES (?,?,?,?,?,?)", rows)
    backfill_order_epochs(conn)
    result = delivered_unpaid_summary(
        conn, datetime(2026, 12, 5, 12, tzinfo=timezone.utc))
    assert result == {'count': 3, 'total_halalas': 1500,
                      'oldest_delivered_at': '2026-12-01T00:00:00+03:00',
                      'over_48h_count': 2}
