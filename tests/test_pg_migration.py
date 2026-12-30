#!/usr/bin/env python3
"""PostgreSQL migration contract tests (LEAFREEF-SECURITY-005-R2).

Standard-library only: the migration contract is a pure function of catalog
rows, so schema scoping, idempotent re-execution, equivalent-index detection and
conflicting-definition refusal are all exercised without a PostgreSQL server.
No database is contacted and no production DSN is used.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import pg_migrations  # noqa: E402

MIGRATION = pg_migrations.MIGRATIONS[0]
SCHEMA = "leafreef_preview"


class FakeCursor:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._rows[0] if self._rows else None


class FakeConnection:
    """Minimal catalog stand-in: records migration DDL, tracks created
    indexes, the schema_migrations registry and the orders columns."""

    def __init__(self, rows=()):
        self.rows = list(rows)
        self.executed = []
        self.locks = []
        self.registry = {}
        self.registry_exists = False
        self.orders_columns = {"id", "phone", "created"}
        self.tables = {"orders", "order_events", "audit_log"}
        self.table_columns = {"admin_users": set(), "audit_log": {"id"}}

    def execute(self, sql, params=None):
        if sql.startswith("SELECT conname"):
            return FakeCursor(
                [{"conname": name, "convalidated": True,
                  "definition": "CHECK (" + fragment + ")"}
                 for name, fragment in pg_migrations.HARDENING_CONSTRAINTS])
        if sql.startswith("SELECT indexname"):
            return FakeCursor([{"indexname": name}
                               for name in pg_migrations.HARDENING_INDEXES])
        if "pg_index" in sql:
            assert params == (SCHEMA, f'"{SCHEMA}"."{MIGRATION.table}"', MIGRATION.index)
            return FakeCursor([dict(row) for row in self.rows])
        if sql.startswith("LOCK TABLE"):
            self.locks.append(sql)
            return FakeCursor([])
        if "schema_migrations" in sql:
            if sql.startswith("CREATE TABLE IF NOT EXISTS"):
                self.registry_exists = True
                return FakeCursor([])
            if "pg_catalog.pg_class" in sql:  # dry-run presence probe
                return FakeCursor([{"?column?": 1}] if self.registry_exists else [])
            if sql.startswith("SELECT name, checksum"):
                return FakeCursor(
                    [{"name": name, "checksum": checksum}
                     for name, checksum in self.registry.items()])
            if sql.startswith("INSERT INTO"):
                self.registry.setdefault(params[0], params[1])
                return FakeCursor([])
        if "pg_catalog.pg_class" in sql and params and len(params) == 2:
            return FakeCursor([{"?column?": 1}] if params[1] in self.tables else [])
        if "information_schema.columns" in sql:
            table = params[1] if params and len(params) > 1 else "orders"
            columns = (self.orders_columns if table == "orders"
                       else self.table_columns.get(table, set()))
            return FakeCursor([{"column_name": c} for c in sorted(columns)])
        self.executed.append(sql)
        if "ck_orders_amounts_nonneg" in sql:
            self.orders_columns.update(pg_migrations.CRITICAL_ORDER_COLUMNS)
        if "admin_users" in sql:
            self.tables.add("admin_users")
            self.table_columns["admin_users"].update(
                pg_migrations.ADMIN_USER_COLUMNS)
            self.table_columns["audit_log"].update({"actor", "ip"})
        elif "ADD COLUMN" in sql:
            self.orders_columns.update(pg_migrations.CRITICAL_ORDER_COLUMNS)
        else:
            self.rows.append(catalog_row())
        return FakeCursor([])


def catalog_row(**changes):
    return {
        "index_name": MIGRATION.index,
        "table_name": MIGRATION.table,
        "method": "btree",
        "is_unique": False,
        "is_partial": False,
        "is_expression": False,
        "is_usable": True,
        "default_keys": True,
        "includes_columns": False,
        "is_exclusion": False,
        "columns": list(MIGRATION.columns),
        **changes,
    }


def state(name=MIGRATION.index, table=MIGRATION.table, columns=MIGRATION.columns, **flags):
    return pg_migrations.IndexState(name=name, table=table, columns=tuple(columns), **flags)


def test_registry_templates_exist_and_are_schema_templates():
    assert pg_migrations.MIGRATIONS
    for migration in pg_migrations.MIGRATIONS:
        template = pg_migrations.ROOT / migration.template
        assert template.is_file(), migration.template
        assert "{schema}" in template.read_text(encoding="utf-8")


def test_schema_validation_is_strict():
    assert pg_migrations.validate_schema(SCHEMA) == SCHEMA
    for bad in ("public", "leafreef", "Leafreef_preview", "leafreef_",
                "leafreef_preview;drop", "leafreef_preview ", "1leafreef_x",
                "leafreef_" + "a" * 60, None, 5, ["leafreef_preview"]):
        with pytest.raises(pg_migrations.MigrationError):
            pg_migrations.validate_schema(bad)


def test_rendered_sql_is_explicitly_schema_scoped():
    sql = pg_migrations.render_sql(MIGRATION, SCHEMA)
    assert f'CREATE INDEX "{MIGRATION.index}"\n' in sql
    assert f'ON "{SCHEMA}"."{MIGRATION.table}" USING btree ("event_type", "current");' in sql
    assert "IF NOT EXISTS" not in sql
    assert "{" not in sql and "}" not in sql
    assert sql.count(";") == 1
    assert sql.count("CREATE INDEX ") == 1


def test_render_refuses_unvalidated_schema():
    for bad in ("public", "leafreef_preview; DROP TABLE orders", "", None):
        with pytest.raises(pg_migrations.MigrationError):
            pg_migrations.render_sql(MIGRATION, bad)


def test_resolve_creates_when_the_index_is_absent():
    decision = pg_migrations.resolve_index(MIGRATION, [])
    assert decision.action == pg_migrations.CREATE


def test_resolve_skips_an_index_with_the_expected_definition():
    decision = pg_migrations.resolve_index(MIGRATION, [state()])
    assert decision.action == pg_migrations.SKIP_EQUIVALENT


def test_resolve_detects_an_equivalent_index_under_another_name():
    decision = pg_migrations.resolve_index(MIGRATION, [state(name="migr_order_events_2")])
    assert decision.action == pg_migrations.SKIP_EQUIVALENT
    assert "migr_order_events_2" in decision.reason


def test_resolve_refuses_a_conflicting_definition_with_the_same_name():
    decision = pg_migrations.resolve_index(MIGRATION, [state(columns=("event_type",))])
    assert decision.action == pg_migrations.CONFLICT


def test_resolve_refuses_an_index_with_the_same_name_but_other_flags():
    for flags in ({"unique": True}, {"partial": True}, {"expression": True}, {"method": "hash"},
                  {"usable": False}, {"default_keys": False}, {"includes_columns": True}, {"exclusion": True}):
        decision = pg_migrations.resolve_index(MIGRATION, [state(**flags)])
        assert decision.action == pg_migrations.CONFLICT, flags


def test_resolve_ignores_indexes_on_other_tables():
    other = state(name="idx_other", table="orders", columns=("event_type", "current"))
    assert pg_migrations.resolve_index(MIGRATION, [other]).action == pg_migrations.CREATE


def test_apply_is_idempotent_across_repeated_runs():
    conn = FakeConnection()
    first = pg_migrations.apply(conn, SCHEMA)
    assert first[0]["action"] == pg_migrations.CREATE
    assert first[0]["applied"] is True
    assert first[1]["migration"] == "003_reservation_payment_columns"
    assert first[1]["action"] == pg_migrations.CREATE
    assert first[1]["applied"] is True
    assert first[2]["migration"] == "004_delivery_schedule_columns"
    assert first[2]["action"] == pg_migrations.CREATE
    assert first[2]["applied"] is True
    assert first[3]["migration"] == "005_refund_columns"
    assert first[3]["action"] == pg_migrations.CREATE
    assert first[3]["applied"] is True
    assert first[4]["migration"] == "006_subscription_completion"
    assert first[4]["action"] == pg_migrations.CREATE
    assert first[4]["applied"] is True
    assert first[5]["migration"] == "007_admin_accounts"
    assert first[5]["action"] == pg_migrations.CREATE
    assert first[5]["applied"] is True
    assert first[6]["migration"] == "008_hardening_constraints"
    assert first[6]["action"] == pg_migrations.CREATE
    assert first[6]["applied"] is True
    assert len(conn.executed) == 7, "001 index DDL plus 003/004/005/006/007/008 DDL"
    assert set(conn.registry) == {"001_coupon_composite_index",
                                  "003_reservation_payment_columns",
                                  "004_delivery_schedule_columns",
                                  "005_refund_columns",
                                  "006_subscription_completion",
                                  "007_admin_accounts",
                                  "008_hardening_constraints"}
    second = pg_migrations.apply(conn, SCHEMA)
    assert second[0]["action"] == pg_migrations.SKIP_EQUIVALENT
    assert second[0]["applied"] is False
    assert second[1]["action"] == pg_migrations.SKIP_RECORDED
    assert second[1]["applied"] is False
    assert second[2]["action"] == pg_migrations.SKIP_RECORDED
    assert second[2]["applied"] is False
    assert second[3]["action"] == pg_migrations.SKIP_RECORDED
    assert second[3]["applied"] is False
    assert second[4]["action"] == pg_migrations.SKIP_RECORDED
    assert second[4]["applied"] is False
    assert second[5]["action"] == pg_migrations.SKIP_RECORDED
    assert second[5]["applied"] is False
    assert second[6]["action"] == pg_migrations.SKIP_RECORDED
    assert second[6]["applied"] is False
    assert len(conn.executed) == 7, "repeated execution must not run the DDL twice"
    assert conn.locks == [
        f'LOCK TABLE "{SCHEMA}"."{MIGRATION.table}" IN SHARE UPDATE EXCLUSIVE MODE',
        f'LOCK TABLE "{SCHEMA}"."orders" IN SHARE UPDATE EXCLUSIVE MODE',
        f'LOCK TABLE "{SCHEMA}"."orders" IN SHARE UPDATE EXCLUSIVE MODE',
        f'LOCK TABLE "{SCHEMA}"."orders" IN SHARE UPDATE EXCLUSIVE MODE',
        f'LOCK TABLE "{SCHEMA}"."orders" IN SHARE UPDATE EXCLUSIVE MODE',
        f'LOCK TABLE "{SCHEMA}"."orders" IN SHARE UPDATE EXCLUSIVE MODE',
        f'LOCK TABLE "{SCHEMA}"."{MIGRATION.table}" IN SHARE UPDATE EXCLUSIVE MODE',
    ]


def test_apply_dry_run_never_executes_ddl():
    conn = FakeConnection()
    result = pg_migrations.apply(conn, SCHEMA, dry_run=True)
    assert result[0]["action"] == pg_migrations.CREATE
    assert result[0]["applied"] is False
    assert result[1]["action"] == pg_migrations.CREATE
    assert result[1]["applied"] is False
    assert result[2]["migration"] == "004_delivery_schedule_columns"
    assert result[2]["action"] == pg_migrations.CREATE
    assert result[2]["applied"] is False
    assert conn.executed == []
    assert conn.locks == []
    assert conn.registry_exists is False, "dry run must not create the registry"


def test_apply_aborts_on_a_conflict_without_executing_anything():
    conn = FakeConnection(rows=[catalog_row(columns=["event_type"])])
    with pytest.raises(pg_migrations.MigrationError):
        pg_migrations.apply(conn, SCHEMA)
    assert conn.executed == []


def test_catalog_query_is_schema_scoped_and_parameterized():
    sql = pg_migrations.CATALOG_SQL
    assert "n.nspname = %s" in sql
    assert "::regclass" in sql
    assert "indnkeyatts" in sql
    assert SCHEMA not in sql



@pytest.mark.parametrize("table", ["orders", None])
def test_reserved_name_in_schema_conflicts_even_with_equivalent_alias(table):
    desired = state(name="idx_alternate")
    occupied = state(table=table)
    assert pg_migrations.resolve_index(MIGRATION, [desired, occupied]).action == pg_migrations.CONFLICT


def test_concurrent_ddl_collision_is_a_failure():
    class DuplicateRelation(Exception):
        sqlstate = "42P07"

    class ChangedCatalog(FakeConnection):
        def execute(self, sql, params=None):
            if "CREATE INDEX " in sql:
                raise DuplicateRelation()
            return super().execute(sql, params)

    with pytest.raises(pg_migrations.MigrationError) as error:
        pg_migrations.apply(ChangedCatalog(), SCHEMA)
    assert "relation name became occupied" in str(error.value)


def test_apply_refuses_unverified_creation():
    class ChangedCatalog(FakeConnection):
        def execute(self, sql, params=None):
            if "CREATE INDEX " in sql:
                self.rows[:] = [catalog_row(is_usable=False)]
                return FakeCursor([])
            return super().execute(sql, params)

    with pytest.raises(pg_migrations.MigrationError) as error:
        pg_migrations.apply(ChangedCatalog(), SCHEMA)
    assert "could not be verified" in str(error.value)


def test_apply_classifies_missing_table_with_a_safe_message():
    class UndefinedTable(Exception):
        sqlstate = "42P01"

    class MissingTable(FakeConnection):
        def execute(self, sql, params=None):
            if sql.startswith("LOCK TABLE"):
                raise UndefinedTable()
            return super().execute(sql, params)

    with pytest.raises(pg_migrations.MigrationError) as error:
        pg_migrations.apply(MissingTable(), SCHEMA)
    assert "missing from schema" in str(error.value)
    assert "order_events" in str(error.value)
