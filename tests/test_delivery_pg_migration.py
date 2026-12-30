#!/usr/bin/env python3
"""Migration 004 (delivery schedule columns) and the startup schema check.

No PostgreSQL server is contacted: the migration contract is exercised over
the catalog stand-in from test_pg_migration, and the rendered template is
checked as text, mirroring test_reservation_pg_migration for 003.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import database, pg_migrations  # noqa: E402
from test_pg_migration import FakeConnection, SCHEMA  # noqa: E402
from test_reservation_pg_migration import SchemaConn  # noqa: E402

SQL_MIGRATION = pg_migrations.SQL_MIGRATIONS[1]


def test_004_is_numbered_after_003():
    assert [m.name for m in pg_migrations.SQL_MIGRATIONS] == [
        "003_reservation_payment_columns",
        "004_delivery_schedule_columns",
        "005_refund_columns",
        "006_subscription_completion",
        "007_admin_accounts",
        "008_hardening_constraints",
    ]
    assert SQL_MIGRATION.verify_columns == pg_migrations.DELIVERY_ORDER_COLUMNS
    assert set(pg_migrations.CRITICAL_ORDER_COLUMNS) == (
        set(pg_migrations.RESERVATION_ORDER_COLUMNS)
        | set(pg_migrations.DELIVERY_ORDER_COLUMNS)
        | set(pg_migrations.REFUND_ORDER_COLUMNS)
        | set(pg_migrations.EPOCH_ORDER_COLUMNS))


def test_004_template_is_idempotent_and_schema_scoped():
    sql = pg_migrations.render_template(SQL_MIGRATION.template, SCHEMA)
    for column in pg_migrations.DELIVERY_ORDER_COLUMNS:
        assert f'ADD COLUMN IF NOT EXISTS "{column}" TEXT' in sql
    assert sql.count(f'"{SCHEMA}"."orders"') >= 5
    assert "{schema}" not in sql
    # Legacy orders keep NULL delivery columns; nothing is backfilled.
    assert "UPDATE" not in sql
    assert 'CREATE INDEX IF NOT EXISTS "idx_orders_delivery_slot"' in sql


def test_apply_records_checksum_and_skips_recorded_004():
    conn = FakeConnection()
    results = pg_migrations.apply(conn, SCHEMA)
    assert results[2]["migration"] == "004_delivery_schedule_columns"
    assert results[2]["applied"] is True
    assert conn.registry["004_delivery_schedule_columns"] == (
        pg_migrations.template_checksum(SQL_MIGRATION.template))
    assert set(pg_migrations.CRITICAL_ORDER_COLUMNS) <= conn.orders_columns
    executed = list(conn.executed)
    again = pg_migrations.apply(conn, SCHEMA)
    assert again[2]["action"] == pg_migrations.SKIP_RECORDED
    assert conn.executed == executed


def test_apply_refuses_drifted_recorded_004_template():
    conn = FakeConnection()
    pg_migrations.apply(conn, SCHEMA)
    conn.registry["004_delivery_schedule_columns"] = "0" * 64
    with pytest.raises(pg_migrations.MigrationError, match="checksum"):
        pg_migrations.apply(conn, SCHEMA)


@pytest.mark.parametrize("missing", pg_migrations.DELIVERY_ORDER_COLUMNS)
def test_startup_schema_check_fails_loudly_without_delivery_column(missing):
    columns = [c for c in pg_migrations.CRITICAL_ORDER_COLUMNS if c != missing]
    with pytest.raises(RuntimeError, match=missing) as error:
        database.verify_preview_schema(SchemaConn(columns), require_closed=True)
    assert "pg_migrate" in str(error.value)
