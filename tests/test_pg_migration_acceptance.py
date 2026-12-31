"""Run the real coupon migration against a disposable PostgreSQL engine."""
import os
import uuid

import pytest

from app import pg_migrations
from scripts import pg_migrate

INDEX = 'idx_order_events_event_current'


@pytest.fixture
def engine(tmp_path):
    psycopg = pytest.importorskip('psycopg', reason='real PostgreSQL acceptance requires psycopg')
    schema = 'leafreef_qa_' + uuid.uuid4().hex
    connect_options = {'connect_timeout': 5}
    if os.environ.get('LEAFREEF_PG_TEST_ENGINE') == 'native':
        from native_postgres_harness import native_database

        if not os.environ.get('LEAFREEF_NATIVE_PG_TEST_URL'):
            pytest.skip('explicit loopback LEAFREEF_NATIVE_PG_TEST_URL unavailable')
        setup = tmp_path / 'setup.sql'
        setup.write_text(f'BEGIN; CREATE SCHEMA "{schema}"; COMMIT;')
        with native_database(setup, schema) as url:
            yield lambda **kwargs: psycopg.connect(url, **connect_options, **kwargs), schema
    else:
        pgserver = pytest.importorskip('pgserver', reason='bundled disposable PostgreSQL unavailable')
        from test_postgres_export import temporary_postgres

        with temporary_postgres(pgserver) as options:
            def connect(**kwargs):
                return psycopg.connect(**options, **connect_options, **kwargs)

            with connect() as conn:
                conn.execute(f'CREATE SCHEMA "{schema}"')
            yield connect, schema


@pytest.fixture
def catalog(engine):
    connect, schema = engine
    from psycopg.rows import dict_row

    with connect(row_factory=dict_row) as conn:
        with conn.transaction():
            conn.execute(f'CREATE TABLE "{schema}".order_events (event_type text, "current" text, note text, created text)')
            conn.execute(f'CREATE TABLE "{schema}".other_events (event_type text, "current" text)')
            # Full-enough app schema for migration 008 (constraints/FK/
            # indexes/epoch): a pre-003 import with valid legacy values.
            conn.execute(f'CREATE TABLE "{schema}".categories (id text PRIMARY KEY, name text, emoji text, description text, sort bigint, enabled bigint DEFAULT 1)')
            conn.execute(f'CREATE TABLE "{schema}".products (id text PRIMARY KEY, cat text, name text, weight bigint, unit text, price_halalas bigint, image text, emoji text, enabled bigint DEFAULT 0, sort bigint, archived bigint DEFAULT 0, price_approved bigint DEFAULT 0)')
            conn.execute(f'CREATE TABLE "{schema}".zones (id text PRIMARY KEY, city text, district text, fee_halalas bigint, enabled bigint DEFAULT 0)')
            conn.execute(f'CREATE TABLE "{schema}".config (key text PRIMARY KEY, value text)')
            conn.execute(f'''CREATE TABLE "{schema}".orders (
                id text PRIMARY KEY, token text, created text, customer text,
                phone text, zone_id text, district text, address text,
                notes text, items_json text, subtotal bigint, shipping bigint,
                total bigint, method text, payment_status text,
                fulfilment_status text DEFAULT 'new', invoice_id text,
                invoice_url text, invoice_token text, delivered_at text)''')
            conn.execute(f'CREATE TABLE "{schema}".audit_log (id bigint, created text, action text, target text)')
            conn.execute(f'CREATE TABLE "{schema}".stock_reservations (order_id text, product_id text, variant_id text, quantity bigint, state text)')
            conn.execute(f'CREATE TABLE "{schema}".transfer_accounts (id text PRIMARY KEY, kind text, name text, owner text, reference text, enabled bigint DEFAULT 0)')
            conn.execute(f'CREATE TABLE "{schema}".product_create_requests (request_key text PRIMARY KEY, product_id text)')
            conn.execute(f'CREATE TABLE "{schema}".checkout_requests (request_key text PRIMARY KEY, fingerprint text, order_id text)')
        yield conn, schema, connect


def run_migration(conn, schema, **kwargs):
    with conn.transaction():
        return pg_migrations.apply(conn, schema, **kwargs)[0]


def test_real_postgres_cli_commits_and_repeat_is_idempotent(catalog, monkeypatch):
    conn, schema, connect = catalog
    from psycopg.rows import dict_row

    # A pre-003/004 imported schema: orders has none of the critical
    # columns yet, and a legacy order waits for the phone backfill.
    with conn.transaction():
        conn.execute(f'INSERT INTO "{schema}".zones VALUES (%s,%s,%s,%s,%s)',
                     ('zone-1', 'أبها', '', 1000, 1))
        conn.execute(
            f'INSERT INTO "{schema}".orders (id, token, created, customer, '
            'phone, zone_id, district, address, notes, items_json, subtotal, '
            'shipping, total, method, payment_status, fulfilment_status) '
            'VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
            ('legacy-1', 'tok', '2026-01-01T00:00:00+00:00', 'legacy',
             '0500000000', 'zone-1', 'أبها', 'addr', '', '[]', 1000, 1000,
             2000, 'bank', 'awaiting_transfer', 'new'))
    assert run_migration(conn, schema, dry_run=True)['action'] == pg_migrations.CREATE
    # Use the harness-owned local connection, never an arbitrary DSN.
    monkeypatch.setattr(pg_migrate, 'connect', lambda _: connect(row_factory=dict_row))
    assert pg_migrate.main(['--schema', schema, '--dsn', 'postgresql://unused.invalid/test']) == 0
    assert run_migration(conn, schema)['action'] == pg_migrations.SKIP_EQUIVALENT
    with conn.transaction():
        results = pg_migrations.apply(conn, schema)
        assert [r['migration'] for r in results] == [
            '001_coupon_composite_index',
            '003_reservation_payment_columns',
            '004_delivery_schedule_columns',
            '005_refund_columns',
            '006_subscription_completion',
            '007_admin_accounts',
            '008_hardening_constraints']
        assert [r['action'] for r in results] == [
            pg_migrations.SKIP_EQUIVALENT, pg_migrations.SKIP_RECORDED,
            pg_migrations.SKIP_RECORDED, pg_migrations.SKIP_RECORDED,
            pg_migrations.SKIP_RECORDED, pg_migrations.SKIP_RECORDED,
            pg_migrations.SKIP_RECORDED]
        columns = {row['column_name'] for row in conn.execute(
            'SELECT column_name FROM information_schema.columns '
            'WHERE table_schema=%s AND table_name=%s', (schema, 'orders')).fetchall()}
        assert set(pg_migrations.CRITICAL_ORDER_COLUMNS) <= columns
        legacy = conn.execute(
            f'SELECT phone_normalized, payment_mode, reservation_expires_at, '
            f'delivery_date, delivery_window_start, delivery_window_end, '
            f'delivery_city '
            f'FROM "{schema}".orders WHERE id=%s', ('legacy-1',)).fetchone()
        assert legacy['phone_normalized'] == '966500000000'
        # Legacy orders keep NULL mode/deadline/slot on purpose.
        assert legacy['payment_mode'] is None
        assert legacy['reservation_expires_at'] is None
        assert legacy['delivery_date'] is None
        assert legacy['delivery_window_start'] is None
        assert legacy['delivery_window_end'] is None
        assert legacy['delivery_city'] is None
        # 008: epoch backfilled from the offset-aware text, constraints
        # validated, and the zones unique index present.
        epoch = conn.execute(
            f'SELECT created_epoch_us FROM "{schema}".orders WHERE id=%s',
            ('legacy-1',)).fetchone()
        assert epoch['created_epoch_us'] == 1767225600000000
        validated = {row['conname'] for row in conn.execute(
            'SELECT conname FROM pg_catalog.pg_constraint '
            'WHERE connamespace=(SELECT oid FROM pg_catalog.pg_namespace '
            'WHERE nspname=%s) AND convalidated', (schema,)).fetchall()}
        assert {name for name, _ in pg_migrations.HARDENING_CONSTRAINTS} <= validated
        recorded = {row['name'] for row in conn.execute(
            f'SELECT name FROM "{schema}".schema_migrations').fetchall()}
        assert recorded == {'001_coupon_composite_index',
                            '003_reservation_payment_columns',
                            '004_delivery_schedule_columns',
                            '005_refund_columns',
                            '006_subscription_completion',
                            '007_admin_accounts',
                            '008_hardening_constraints'}
    with conn.transaction():
        catalog = pg_migrations.fetch_index_states(conn, schema, pg_migrations.MIGRATIONS[0])
        assert [(entry.name, entry.method, entry.usable) for entry in catalog] == [
            (INDEX, 'btree', True), ('idx_order_events_type_created', 'btree', True)]


def test_real_postgres_detects_equivalent_alias(catalog):
    conn, schema, _ = catalog
    with conn.transaction():
        conn.execute(f'CREATE INDEX alias_events ON "{schema}".order_events (event_type, "current")')
    result = run_migration(conn, schema)
    assert result['action'] == pg_migrations.SKIP_EQUIVALENT and not result['applied']


@pytest.mark.parametrize('definition', [
    'ON "{schema}".other_events (event_type, "current")',
    'ON "{schema}".order_events USING hash (event_type)',
    'ON "{schema}".order_events (event_type text_pattern_ops, "current")',
    'ON "{schema}".order_events (event_type DESC, "current")',
    'ON "{schema}".order_events (event_type COLLATE "C", "current")',
    'ON "{schema}".order_events (event_type, "current") INCLUDE (note)',
    'ON "{schema}".order_events (event_type, "current") WHERE note IS NOT NULL',
])
def test_real_postgres_refuses_conflicting_indexes(catalog, definition):
    conn, schema, _ = catalog
    with conn.transaction():
        conn.execute(f'CREATE INDEX {INDEX} ' + definition.format(schema=schema))
    with pytest.raises(pg_migrations.MigrationError, match='incompatible'):
        run_migration(conn, schema)


def test_real_postgres_refuses_reserved_name_held_by_another_relation(catalog):
    conn, schema, _ = catalog
    with conn.transaction():
        conn.execute(f'CREATE VIEW "{schema}".{INDEX} AS SELECT 1 AS val')
    with pytest.raises(pg_migrations.MigrationError, match='incompatible'):
        run_migration(conn, schema)


def test_real_postgres_reports_collision_after_catalog_read(catalog, monkeypatch):
    conn, schema, connect = catalog
    original = pg_migrations.fetch_index_states

    def after_read(*args):
        result = original(*args)
        with connect() as other:
            other.execute(f'CREATE VIEW "{schema}".{INDEX} AS SELECT 1 AS val')
        return result

    monkeypatch.setattr(pg_migrations, 'fetch_index_states', after_read)
    with pytest.raises(pg_migrations.MigrationError, match='became occupied'):
        run_migration(conn, schema)


def test_real_postgres_invalid_index_is_not_equivalent(catalog):
    conn, schema, _ = catalog
    with conn.transaction():
        conn.execute(f'ALTER TABLE "{schema}".order_events RENAME TO unused_events')
        conn.execute(f'CREATE TABLE "{schema}".order_events (event_type text, "current" text) '
                     'PARTITION BY LIST (event_type)')
        conn.execute(f'CREATE TABLE "{schema}".event_partition PARTITION OF "{schema}".order_events '
                     "FOR VALUES IN ('coupon')")
        conn.execute(f'CREATE INDEX {INDEX} ON ONLY "{schema}".order_events (event_type, "current")')
        states = pg_migrations.fetch_index_states(conn, schema, pg_migrations.MIGRATIONS[0])
        assert len(states) == 1 and not states[0].usable
    with pytest.raises(pg_migrations.MigrationError, match='incompatible'):
        run_migration(conn, schema)
