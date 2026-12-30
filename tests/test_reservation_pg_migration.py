#!/usr/bin/env python3
"""Migration 003 (reservation/payment columns) and the startup schema check.

No PostgreSQL server is contacted: the migration contract is exercised over
a catalog stand-in, and the rendered template is checked as text. Real-engine
application is covered by test_pg_migration_acceptance.py when a disposable
PostgreSQL is available.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import database, pg_migrations  # noqa: E402
from test_pg_migration import FakeConnection, SCHEMA  # noqa: E402

SQL_MIGRATION = pg_migrations.SQL_MIGRATIONS[0]


def test_003_is_numbered_after_subscription_schema():
    # 002 is the subscription schema installation name; 003 must not reuse it.
    assert SQL_MIGRATION.name == "003_reservation_payment_columns"
    assert SQL_MIGRATION.verify_columns == pg_migrations.RESERVATION_ORDER_COLUMNS


def test_003_template_is_idempotent_and_schema_scoped():
    sql = pg_migrations.render_template(SQL_MIGRATION.template, SCHEMA)
    for column in pg_migrations.RESERVATION_ORDER_COLUMNS:
        assert f'ADD COLUMN IF NOT EXISTS "{column}" TEXT' in sql
    assert sql.count(f'"{SCHEMA}"."orders"') >= 5
    assert "{schema}" not in sql
    # Backfill only fills empty phone_normalized; legacy payment_mode and
    # reservation_expires_at stay NULL on purpose.
    assert '"phone_normalized" IS NULL OR "phone_normalized" = \'\'' in sql
    assert "SET \"payment_mode\"" not in sql
    assert "SET \"reservation_expires_at\"" not in sql
    assert 'CREATE INDEX IF NOT EXISTS "idx_orders_phone_created"' in sql
    assert 'CREATE INDEX IF NOT EXISTS "idx_orders_reservation_expiry"' in sql


def test_003_backfill_mirrors_normalize_phone_formats():
    sql = pg_migrations.render_template(SQL_MIGRATION.template, SCHEMA)
    assert "'^05[0-9]{8}$'" in sql
    assert "'^9665[0-9]{8}$'" in sql
    assert "'^(\\+|00)'" in sql  # +966... and 00966... prefixes
    assert "٠١٢٣٤٥٦٧٨٩" in sql  # Arabic-Indic digits


def test_apply_records_checksum_and_skips_recorded_003():
    conn = FakeConnection()
    pg_migrations.apply(conn, SCHEMA)
    assert conn.registry["003_reservation_payment_columns"] == (
        pg_migrations.template_checksum(SQL_MIGRATION.template))
    assert set(pg_migrations.RESERVATION_ORDER_COLUMNS) <= conn.orders_columns
    executed = list(conn.executed)
    again = pg_migrations.apply(conn, SCHEMA)
    assert again[1]["action"] == pg_migrations.SKIP_RECORDED
    assert conn.executed == executed


def test_apply_refuses_drifted_recorded_template():
    conn = FakeConnection()
    pg_migrations.apply(conn, SCHEMA)
    conn.registry["003_reservation_payment_columns"] = "0" * 64
    with pytest.raises(pg_migrations.MigrationError, match="checksum"):
        pg_migrations.apply(conn, SCHEMA)


def test_apply_003_missing_orders_table_is_a_safe_refusal():
    class MissingOrders(FakeConnection):
        def execute(self, sql, params=None):
            if sql.startswith("LOCK TABLE") and '"orders"' in sql:
                error = Exception("undefined table")
                error.sqlstate = "42P01"
                raise error
            return super().execute(sql, params)

    with pytest.raises(pg_migrations.MigrationError, match="orders.*missing"):
        pg_migrations.apply(MissingOrders(), SCHEMA)


def test_apply_003_verifies_columns_after_ddl():
    class ColumnsNeverAppear(FakeConnection):
        def execute(self, sql, params=None):
            result = super().execute(sql, params)
            if "ADD COLUMN" in sql:
                self.orders_columns.difference_update(
                    pg_migrations.CRITICAL_ORDER_COLUMNS)
            return result

    with pytest.raises(pg_migrations.MigrationError, match="still missing"):
        pg_migrations.apply(ColumnsNeverAppear(), SCHEMA)


class SchemaConn:
    """verify_preview_schema stand-in with a configurable orders column set."""

    def __init__(self, order_columns):
        self.order_columns = order_columns
        self.last = ""
        self.sql = []

    def execute(self, sql):
        self.sql.append(sql)
        self.last = sql
        return self

    def fetchall(self):
        if "table_name='orders'" in self.last:
            return [{"column_name": c} for c in self.order_columns]
        if "table_name='admin_users'" in self.last:
            return [{"column_name": c}
                    for c in pg_migrations.ADMIN_USER_COLUMNS]
        if "table_name='audit_log'" in self.last:
            return [{"column_name": c} for c in ("actor", "ip")]
        return []

    def fetchone(self):
        if "is_identity" in self.last:
            return {"is_identity": "YES"}
        return {"value": "0"}


def test_startup_schema_check_passes_with_critical_columns():
    conn = SchemaConn(["id", "phone", *pg_migrations.CRITICAL_ORDER_COLUMNS])
    database.verify_preview_schema(conn, require_closed=True)
    assert all(s.startswith("SELECT") for s in conn.sql), "check must not write"


@pytest.mark.parametrize("missing", pg_migrations.CRITICAL_ORDER_COLUMNS)
def test_startup_schema_check_fails_loudly_when_a_column_is_missing(missing):
    columns = [c for c in pg_migrations.CRITICAL_ORDER_COLUMNS if c != missing]
    with pytest.raises(RuntimeError, match=missing) as error:
        database.verify_preview_schema(SchemaConn(columns), require_closed=True)
    assert "pg_migrate" in str(error.value)
