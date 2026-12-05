"""Schema-scoped PostgreSQL migrations with index-definition verification.

Standard-library only: ``scripts/pg_migrate.py`` supplies a DB-API connection,
and every decision here is a pure function over catalog rows, so the migration
contract (schema scoping, idempotency, equivalent/conflicting indexes) is
testable without a PostgreSQL server.

The application never runs these migrations at startup: an imported preview
schema is read-only from the app's point of view (``database.verify_preview_schema``
refuses to migrate), so an operator applies them explicitly with the CLI.
"""
import re
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_RE = re.compile(r"leafreef_[a-z][a-z0-9_]{0,53}\Z")
IDENT_RE = re.compile(r"[a-z_][a-z0-9_]*\Z")

CREATE = "create"
SKIP_EQUIVALENT = "skip_equivalent"
CONFLICT = "conflict"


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


def validate_schema(schema: object) -> str:
    """Accept only a dedicated lowercase ``leafreef_`` preview schema name."""
    if not isinstance(schema, str) or not SCHEMA_RE.match(schema):
        raise MigrationError("use a dedicated lowercase leafreef_ preview schema")
    return schema


def quote_identifier(name: object) -> str:
    if not isinstance(name, str) or not IDENT_RE.match(name):
        raise MigrationError("unsafe SQL identifier")
    return '"' + name + '"'


def render_sql(migration: Migration, schema: str) -> str:
    """Render the reviewed SQL template with an explicit, quoted schema."""
    validate_schema(schema)
    text = (ROOT / migration.template).read_text(encoding="utf-8")
    if "{schema}" not in text:
        raise MigrationError(f"{migration.template} is not a schema-scoped template")
    rendered = text.replace("{schema}", quote_identifier(schema))
    if "{" in rendered or "}" in rendered:
        raise MigrationError(f"{migration.template} contains an unresolved placeholder")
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


def apply(conn, schema: str, migrations=MIGRATIONS, *, dry_run: bool = False) -> list[dict]:
    """Plan and (unless ``dry_run``) apply every migration inside the caller's transaction."""
    validate_schema(schema)
    results = []
    for migration in migrations:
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
        results.append(
            {
                "migration": migration.name,
                "index": migration.index,
                "action": decision.action,
                "reason": decision.reason,
                "applied": applied,
            }
        )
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
                r"(CREATE TABLE |REFERENCES )(subscription_[a-z]+)",
                lambda match: match[1] + qualified + "." + quote_identifier(match[2]),
                statement,
            )
            conn.execute(scoped)
        for table in SUBSCRIPTION_TABLES:
            conn.execute("SELECT * FROM " + qualified + "." + quote_identifier(table) + " LIMIT 0")
    return {"migration": "002_subscription_schema", "action": "create",
            "reason": "Initial subscription schema installation", "applied": not dry_run}
