"""Schema-scoped PostgreSQL migrations with index-definition verification.

Standard-library only: ``scripts/pg_migrate.py`` supplies a DB-API connection,
and every decision here is a pure function over catalog rows, so the migration
contract (schema scoping, idempotency, equivalent/conflicting indexes) is
testable without a PostgreSQL server.

The application never runs these migrations at startup: an imported preview
schema is read-only from the app's point of view (``database.verify_preview_schema``
refuses to migrate), so an operator applies them explicitly with the CLI.
"""
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_RE = re.compile(r"leafreef_[a-z][a-z0-9_]{0,53}\Z")
IDENT_RE = re.compile(r"[a-z_][a-z0-9_]*\Z")

CREATE = "create"
SKIP_EQUIVALENT = "skip_equivalent"
SKIP_RECORDED = "skip_recorded"
CONFLICT = "conflict"

# Orders columns the application requires on PostgreSQL. Startup verifies
# these loudly (database.verify_preview_schema) so a schema that has not run
# migrations 003/004/005 fails before the first request, not during it.
RESERVATION_ORDER_COLUMNS = (
    "payment_mode",
    "reservation_expires_at",
    "reservation_expiry_retry_at",
    "phone_normalized",
)
DELIVERY_ORDER_COLUMNS = (
    "delivery_date",
    "delivery_window_start",
    "delivery_window_end",
    "delivery_city",
)
REFUND_ORDER_COLUMNS = (
    "payment_id",
    "refund_status",
    "refunded_halalas",
    "refund_pending_halalas",
    "refund_claimed_at",
)
# Migration 008 (hardening): epoch columns the operations summary reads.
EPOCH_ORDER_COLUMNS = (
    "created_epoch_us",
    "delivered_epoch_us",
)
CRITICAL_ORDER_COLUMNS = (RESERVATION_ORDER_COLUMNS + DELIVERY_ORDER_COLUMNS
                          + REFUND_ORDER_COLUMNS + EPOCH_ORDER_COLUMNS)
# Named constraints migration 008 must leave validated, with a definition
# fragment each pg_get_constraintdef must contain (a same-named constraint
# with a different definition is a conflict, not a pass).
HARDENING_CONSTRAINTS = (
    ("ck_orders_amounts_nonneg", "subtotal"),
    ("ck_orders_refunded_bounds", "refunded_halalas"),
    ("ck_orders_method", "method"),
    ("ck_orders_payment_status", "payment_status"),
    ("ck_orders_fulfilment_status", "fulfilment_status"),
    ("ck_orders_refund_status", "refund_status"),
    ("ck_products_weight_price", "weight"),
    ("ck_products_flags", "archived"),
    ("ck_categories_enabled", "enabled"),
    ("ck_zones_fee_enabled", "fee_halalas"),
    ("ck_transfer_accounts_kind_enabled", "kind"),
    ("ck_admin_users_role", "role"),
    ("ck_admin_users_flags", "totp_enabled"),
    ("ck_stock_reservations_quantity_state", "quantity"),
    ("fk_orders_zone", "FOREIGN KEY"),
)
HARDENING_INDEXES = (
    "idx_zones_city_district_unique",
    "idx_orders_created_epoch",
    "idx_orders_status_created",
    "idx_products_cat_enabled",
    "idx_audit_log_action_created",
    "idx_order_events_type_created",
    "idx_stock_reservations_product",
)
# Migration 007 (admin accounts). 006 is reserved for the parallel
# subscriptions package expected to merge first; 007 is independent of it.
ADMIN_USER_COLUMNS = (
    "id", "username", "password_hash", "role", "totp_secret_enc",
    "totp_enabled", "totp_last_counter", "recovery_codes_json",
    "enabled", "session_version", "created_at", "updated_at",
    "last_login_at",
)


class MigrationError(RuntimeError):
    """A migration cannot be applied safely (bad schema, bad SQL, conflict)."""


@dataclass(frozen=True)
class Migration:
    name: str
    table: str
    index: str
    columns: tuple[str, ...]
    template: str


@dataclass(frozen=True)
class IndexState:
    """One existing index, reduced to what the conflict check needs."""

    name: str
    table: str | None
    columns: tuple[str, ...]
    unique: bool = False
    partial: bool = False
    expression: bool = False
    method: str | None = "btree"
    usable: bool = True
    default_keys: bool = True
    includes_columns: bool = False
    exclusion: bool = False


@dataclass(frozen=True)
class Decision:
    action: str
    reason: str


MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        name="001_coupon_composite_index",
        table="order_events",
        index="idx_order_events_event_current",
        columns=("event_type", "current"),
        template="app/migrations/001_coupon_composite_index.sql",
    ),
)


@dataclass(frozen=True)
class SqlMigration:
    """A numbered, idempotent DDL template recorded in schema_migrations.

    Numbering note: 002 is the subscription schema installation
    (apply_subscription_schema below), so the next free number is 003.
    """

    name: str
    table: str
    template: str
    verify_columns: tuple[str, ...] = ()
    verify_constraints: tuple = ()
    verify_indexes: tuple[str, ...] = ()


SQL_MIGRATIONS: tuple[SqlMigration, ...] = (
    SqlMigration(
        name="003_reservation_payment_columns",
        table="orders",
        template="app/migrations/003_reservation_payment_columns.sql",
        verify_columns=RESERVATION_ORDER_COLUMNS,
    ),
    SqlMigration(
        name="004_delivery_schedule_columns",
        table="orders",
        template="app/migrations/004_delivery_schedule_columns.sql",
        verify_columns=DELIVERY_ORDER_COLUMNS,
    ),
    SqlMigration(
        name="005_refund_columns",
        table="orders",
        template="app/migrations/005_refund_columns.sql",
        verify_columns=REFUND_ORDER_COLUMNS,
    ),
    # 006 follows the payment package's 005_refund_columns. The template is
    # guarded: schemas that never installed the subscription tables (002)
    # are left untouched, and a later fresh 002 already creates the complete
    # schema, so the anchor table is orders (always present) rather than a
    # subscription table.
    SqlMigration(
        name="006_subscription_completion",
        table="orders",
        template="app/migrations/006_subscription_completion.sql",
    ),
    SqlMigration(
        name="007_admin_accounts",
        table="admin_users",
        template="app/migrations/007_admin_accounts.sql",
        verify_columns=ADMIN_USER_COLUMNS,
    ),
    # 008 hardening: CHECK/FK constraints (NOT VALID + VALIDATE, so
    # violating historical rows fail the whole migration safely), the
    # zones unique index, query-confirmed indexes and epoch columns.
    SqlMigration(
        name="008_hardening_constraints",
        table="orders",
        template="app/migrations/008_hardening_constraints.sql",
        verify_columns=EPOCH_ORDER_COLUMNS,
        verify_constraints=HARDENING_CONSTRAINTS,
        verify_indexes=HARDENING_INDEXES,
    ),
)


def validate_schema(schema: object) -> str:
    """Accept only a dedicated lowercase ``leafreef_`` preview schema name."""
    if not isinstance(schema, str) or not SCHEMA_RE.match(schema):
        raise MigrationError("use a dedicated lowercase leafreef_ preview schema")
    return schema


def quote_identifier(name: object) -> str:
    if not isinstance(name, str) or not IDENT_RE.match(name):
        raise MigrationError("unsafe SQL identifier")
    return '"' + name + '"'


def render_template(template: str, schema: str) -> str:
    """Render a reviewed SQL template with an explicit, quoted schema."""
    validate_schema(schema)
    text = (ROOT / template).read_text(encoding="utf-8")
    if "{schema}" not in text:
        raise MigrationError(f"{template} is not a schema-scoped template")
    rendered = text.replace("{schema_name}", schema)
    rendered = rendered.replace("{schema}", quote_identifier(schema))
    # Regex quantifiers such as {8} are legitimate SQL; only named
    # placeholders ({schema} and friends) must all be resolved.
    if re.search(r"\{[a-z_]+\}", rendered):
        raise MigrationError(f"{template} contains an unresolved placeholder")
    return rendered


def template_checksum(template: str) -> str:
    return hashlib.sha256((ROOT / template).read_bytes()).hexdigest()


def render_sql(migration: Migration, schema: str) -> str:
    """Render the reviewed SQL template with an explicit, quoted schema."""
    rendered = render_template(migration.template, schema)
    qualified = quote_identifier(schema)
    if f"CREATE INDEX {quote_identifier(migration.index)}\n" not in rendered:
        raise MigrationError(f"{migration.template} must use an unqualified index name")
    if f"ON {qualified}." not in rendered:
        raise MigrationError(f"{migration.template} must name the table schema explicitly")
    return rendered


def _equivalent(migration: Migration, state: IndexState) -> bool:
    return (
        state.table == migration.table
        and state.columns == migration.columns
        and state.method == "btree"
        and state.usable
        and state.default_keys
        and not (state.unique or state.partial or state.expression
                 or state.includes_columns or state.exclusion)
    )


def resolve_index(migration: Migration, catalog) -> Decision:
    """A relation using the reserved name takes precedence over any alias."""
    for state in catalog:
        if state.name == migration.index:
            if _equivalent(migration, state):
                return Decision(SKIP_EQUIVALENT, f"index {state.name} already has the expected definition")
            return Decision(CONFLICT, f"relation {state.name} has an incompatible definition or owner table")
    for state in catalog:
        if _equivalent(migration, state):
            return Decision(SKIP_EQUIVALENT, f"equivalent index {state.name} already covers {migration.columns}")
    return Decision(CREATE, f"index {migration.index} is missing")


def fetch_index_states(conn, schema: str, migration: Migration) -> list[IndexState]:
    """Read target indexes plus any relation occupying the reserved name."""
    validate_schema(schema)
    qualified_table = f"{quote_identifier(schema)}.{quote_identifier(migration.table)}"
    rows = conn.execute(CATALOG_SQL, (schema, qualified_table, migration.index)).fetchall()
    return [
        IndexState(
            name=row["index_name"],
            table=row["table_name"],
            columns=tuple(row["columns"] or ()),
            unique=bool(row["is_unique"]),
            partial=bool(row["is_partial"]),
            expression=bool(row["is_expression"]),
            method=row["method"],
            usable=bool(row["is_usable"]),
            default_keys=bool(row["default_keys"]),
            includes_columns=bool(row["includes_columns"]),
            exclusion=bool(row["is_exclusion"]),
        )
        for row in rows
    ]


def _apply_one(conn, schema: str, migration: Migration, dry_run: bool) -> tuple[Decision, bool]:
    if not dry_run:
        table = f"{quote_identifier(schema)}.{quote_identifier(migration.table)}"
        conn.execute(f"LOCK TABLE {table} IN SHARE UPDATE EXCLUSIVE MODE")
    decision = resolve_index(migration, fetch_index_states(conn, schema, migration))
    if decision.action == CONFLICT:
        raise MigrationError(f"{migration.name}: {decision.reason}; refusing to continue")
    applied = False
    if decision.action == CREATE and not dry_run:
        try:
            # Do not suppress a concurrent collision elsewhere in the schema.
            conn.execute(render_sql(migration, schema))
        except Exception as error:
            unique_catalog_collision = (
                getattr(error, "sqlstate", None) == "23505"
                and getattr(getattr(error, "diag", None), "constraint_name", None)
                == "pg_class_relname_nsp_index"
            )
            if getattr(error, "sqlstate", None) in {"42P07", "42710"} or unique_catalog_collision:
                raise MigrationError(f"{migration.name}: relation name became occupied") from error
            raise
        named = [state for state in fetch_index_states(conn, schema, migration)
                 if state.name == migration.index]
        if len(named) != 1 or not _equivalent(migration, named[0]):
            raise MigrationError(f"{migration.name}: created index definition could not be verified")
        applied = True
    return decision, applied


def _registry_table(schema: str) -> str:
    return f"{quote_identifier(schema)}.{quote_identifier('schema_migrations')}"


def _read_registry(conn, schema: str, *, dry_run: bool) -> dict[str, str]:
    """Return {migration name: checksum}; create the registry unless dry-run.

    A dry run never writes: when the registry table does not exist yet it
    simply reports nothing recorded.
    """
    if dry_run:
        present = conn.execute(
            "SELECT 1 FROM pg_catalog.pg_class c "
            "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = %s AND c.relname = 'schema_migrations'",
            (schema,),
        ).fetchall()
        if not present:
            return {}
    else:
        conn.execute(
            f"CREATE TABLE IF NOT EXISTS {_registry_table(schema)} ("
            "name TEXT PRIMARY KEY, checksum TEXT NOT NULL, "
            "applied_at TIMESTAMPTZ NOT NULL DEFAULT now())"
        )
    rows = conn.execute(
        f"SELECT name, checksum FROM {_registry_table(schema)}"
    ).fetchall()
    return {row["name"]: row["checksum"] for row in rows}


def _check_recorded(name: str, template: str, recorded: dict[str, str]) -> bool:
    """True when already recorded; refuse when the template drifted."""
    checksum = recorded.get(name)
    if checksum is None:
        return False
    if checksum != template_checksum(template):
        raise MigrationError(
            f"{name}: recorded checksum does not match {template}; "
            "the migration template changed after it was applied — refusing"
        )
    return True


def _record(conn, schema: str, name: str, template: str) -> None:
    conn.execute(
        f"INSERT INTO {_registry_table(schema)} (name, checksum) VALUES (%s, %s) "
        "ON CONFLICT (name) DO NOTHING",
        (name, template_checksum(template)),
    )


def _apply_sql_migration(conn, schema: str, migration: SqlMigration,
                         recorded: dict[str, str], dry_run: bool) -> dict:
    if _check_recorded(migration.name, migration.template, recorded):
        return {"migration": migration.name, "index": None,
                "action": SKIP_RECORDED,
                "reason": "already recorded in schema_migrations",
                "applied": False}
    if dry_run:
        return {"migration": migration.name, "index": None, "action": CREATE,
                "reason": "not recorded in schema_migrations; would apply",
                "applied": False}
    table = f"{quote_identifier(schema)}.{quote_identifier(migration.table)}"
    # A migration that creates its table (007) cannot lock it first; lock
    # only when it already exists, the idempotent DDL converges either way.
    present = conn.execute(
        "SELECT 1 FROM pg_catalog.pg_class c "
        "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = %s AND c.relname = %s",
        (schema, migration.table),
    ).fetchall()
    if present:
        conn.execute(f"LOCK TABLE {table} IN SHARE UPDATE EXCLUSIVE MODE")
    # The template is idempotent DDL (IF NOT EXISTS / empty-only backfill),
    # so a schema partially migrated by hand converges instead of failing.
    conn.execute(render_template(migration.template, schema))
    if migration.verify_columns:
        rows = conn.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = %s AND table_name = %s",
            (schema, migration.table),
        ).fetchall()
        present = {row["column_name"] for row in rows}
        missing = [c for c in migration.verify_columns if c not in present]
        if missing:
            raise MigrationError(
                f"{migration.name}: columns still missing after applying: "
                + ", ".join(missing)
            )
    if migration.verify_constraints:
        rows = conn.execute(
            "SELECT conname, convalidated, pg_get_constraintdef(oid) AS definition "
            "FROM pg_catalog.pg_constraint WHERE connamespace = "
            "(SELECT oid FROM pg_catalog.pg_namespace WHERE nspname = %s)",
            (schema,),
        ).fetchall()
        found = {row["conname"]: row for row in rows}
        problems = [
            name for name, fragment in migration.verify_constraints
            if name not in found or not found[name]["convalidated"]
            or fragment not in (found[name]["definition"] or "")
        ]
        if problems:
            raise MigrationError(
                f"{migration.name}: constraints missing, unvalidated or "
                "with unexpected definitions: " + ", ".join(problems))
    if migration.verify_indexes:
        rows = conn.execute(
            "SELECT indexname FROM pg_catalog.pg_indexes "
            "WHERE schemaname = %s",
            (schema,),
        ).fetchall()
        present = {row["indexname"] for row in rows}
        missing = [name for name in migration.verify_indexes
                   if name not in present]
        if missing:
            raise MigrationError(
                f"{migration.name}: indexes still missing after applying: "
                + ", ".join(missing))
    _record(conn, schema, migration.name, migration.template)
    return {"migration": migration.name, "index": None, "action": CREATE,
            "reason": "applied and recorded in schema_migrations",
            "applied": True}


def apply(conn, schema: str, migrations=MIGRATIONS, sql_migrations=SQL_MIGRATIONS,
          *, dry_run: bool = False) -> list[dict]:
    """Plan and (unless ``dry_run``) apply every migration inside the caller's transaction.

    Index migrations (001) keep their equivalence/conflict verification on
    every run; SQL migrations (003+) are skipped once recorded. Both kinds
    are recorded in the schema's ``schema_migrations`` registry with the
    template checksum, and a drifted template is refused.
    """
    validate_schema(schema)
    recorded = _read_registry(conn, schema, dry_run=dry_run)
    results = []
    for migration in migrations:
        _check_recorded(migration.name, migration.template, recorded)
        try:
            decision, applied = _apply_one(conn, schema, migration, dry_run)
        except MigrationError:
            raise
        except Exception as error:
            # A schema can exist while its table is absent (an export from an
            # older tool). Refuse with a safe, non-diagnostic message instead of
            # an unclassified driver traceback.
            if getattr(error, "sqlstate", None) in {"42P01", "3F000"}:
                raise MigrationError(
                    f"{migration.name}: table '{migration.table}' is missing from schema "
                    f"'{schema}' — export with the current migration tool before applying"
                ) from error
            raise
        if not dry_run and migration.name not in recorded:
            _record(conn, schema, migration.name, migration.template)
        results.append(
            {
                "migration": migration.name,
                "index": migration.index,
                "action": decision.action,
                "reason": decision.reason,
                "applied": applied,
            }
        )
    for migration in sql_migrations:
        try:
            results.append(
                _apply_sql_migration(conn, schema, migration, recorded, dry_run)
            )
        except MigrationError:
            raise
        except Exception as error:
            if getattr(error, "sqlstate", None) in {"42P01", "3F000"}:
                raise MigrationError(
                    f"{migration.name}: table '{migration.table}' is missing from schema "
                    f"'{schema}' — export with the current migration tool before applying"
                ) from error
            raise
    return results


# Compare B-tree key defaults against the underlying columns. Operator classes
# must be catalog defaults, and column options on the index would parameterize
# the operator class. B-tree option bits encode ordering and NULL placement.
CATALOG_SQL = """
SELECT c.relname AS index_name,
       t.relname AS table_name,
       am.amname AS method,
       i.indisunique AS is_unique,
       i.indisexclusion AS is_exclusion,
       (i.indpred IS NOT NULL) AS is_partial,
       (i.indexprs IS NOT NULL) AS is_expression,
       (c.relkind IN ('i', 'I') AND i.indisvalid AND i.indisready
        AND i.indislive AND NOT i.indcheckxmin) AS is_usable,
       (i.indnatts <> i.indnkeyatts) AS includes_columns,
       ARRAY(
         SELECT a.attname
         FROM unnest(i.indkey::smallint[]) WITH ORDINALITY AS k(attnum, ord)
         JOIN pg_catalog.pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = k.attnum
         WHERE k.ord <= i.indnkeyatts
         ORDER BY k.ord
       ) AS columns,
       NOT EXISTS (
         SELECT 1
         FROM unnest(i.indkey::smallint[], i.indclass::oid[], i.indcollation::oid[],
                     i.indoption::smallint[]) WITH ORDINALITY
              AS k(attnum, opclass, collation_oid, options, ord)
         LEFT JOIN pg_catalog.pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = k.attnum
         LEFT JOIN pg_catalog.pg_attribute ia ON ia.attrelid = c.oid AND ia.attnum = k.ord
         LEFT JOIN pg_catalog.pg_opclass oc ON oc.oid = k.opclass
         WHERE k.ord <= i.indnkeyatts
           AND (k.options IS DISTINCT FROM 0 OR k.collation_oid IS DISTINCT FROM a.attcollation
                OR oc.opcdefault IS DISTINCT FROM TRUE OR ia.attoptions IS NOT NULL
                OR pg_catalog.pg_get_indexdef(c.oid, k.ord::integer, false)
                    IS DISTINCT FROM pg_catalog.quote_ident(a.attname))
       ) AS default_keys
FROM pg_catalog.pg_class c
JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
LEFT JOIN pg_catalog.pg_index i ON i.indexrelid = c.oid
LEFT JOIN pg_catalog.pg_class t ON t.oid = i.indrelid
LEFT JOIN pg_catalog.pg_am am ON am.oid = c.relam
WHERE n.nspname = %s AND (i.indrelid = %s::regclass OR c.relname = %s)
ORDER BY c.relname
"""


def apply_subscription_schema(conn, schema, *, dry_run=True):
    """Initial installation only; refuse existing or partial subscription schemas.

    Caller must own the transaction and use an isolated qualification database
    until backup, runtime grants and schema verification are qualified.
    """
    from app.subscription_schema import DDL, SUBSCRIPTION_TABLES

    validate_schema(schema)
    qualified = quote_identifier(schema)
    if not dry_run:
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(current_database() || %s,0))",
                     ("." + schema,))
    rows = conn.execute(
        "SELECT c.relname FROM pg_catalog.pg_class c "
        "JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace "
        "WHERE n.nspname=%s", (schema,)
    ).fetchall()
    occupied = {row["relname"] for row in rows}
    if occupied.intersection(SUBSCRIPTION_TABLES):
        raise MigrationError("Subscription relations already exist; refusing unverified installation")
    if not {"orders", "config", "products"}.issubset(occupied):
        raise MigrationError("Required existing application relations are missing")
    if not dry_run:
        # DDL is static and reviewed; scope both tables and foreign keys.
        for statement in DDL:
            scoped = re.sub(
                r"(CREATE TABLE |REFERENCES )(subscription_[a-z_]+)",
                lambda match: match[1] + qualified + "." + quote_identifier(match[2]),
                statement,
            )
            conn.execute(scoped)
        for table in SUBSCRIPTION_TABLES:
            conn.execute("SELECT * FROM " + qualified + "." + quote_identifier(table) + " LIMIT 0")
    return {"migration": "002_subscription_schema", "action": "create",
            "reason": "Initial subscription schema installation", "applied": not dry_run}
