#!/usr/bin/env python3
"""Apply the reviewed PostgreSQL preview migrations to one dedicated schema.

This is an explicit operator action, never an application startup step. It never
prints the DSN, never creates a schema, and refuses anything that is not a
``leafreef_`` preview schema name.

Usage:
  LEAFREEF_DATABASE_URL=postgresql://... python3 scripts/pg_migrate.py \
      --schema leafreef_preview [--dry-run]

Exit codes: 0 applied/planned, 1 bad usage or refused, 2 conflict, 3 unavailable.
"""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import pg_migrations  # noqa: E402


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Apply leafreef PostgreSQL preview migrations")
    parser.add_argument("--schema", required=True, help="dedicated preview schema, e.g. leafreef_preview")
    parser.add_argument("--dsn", default=None, help="PostgreSQL URL (defaults to LEAFREEF_DATABASE_URL)")
    parser.add_argument("--dry-run", action="store_true", help="report the plan without changing anything")
    return parser.parse_args(argv)


def connect(url):
    try:
        import psycopg
        from psycopg.rows import dict_row
    except ModuleNotFoundError:
        print("psycopg is not installed; PostgreSQL migrations are NOT_RUN here", file=sys.stderr)
        raise SystemExit(3)
    try:
        return psycopg.connect(url, row_factory=dict_row, connect_timeout=5)
    except psycopg.Error:
        # Never echo the DSN, host or credentials.
        print("PostgreSQL connection unavailable", file=sys.stderr)
        raise SystemExit(3)


def main(argv=None) -> int:
    args = parse_args(argv)
    try:
        schema = pg_migrations.validate_schema(args.schema)
    except pg_migrations.MigrationError as error:
        print(str(error), file=sys.stderr)
        return 1
    url = args.dsn or os.environ.get("LEAFREEF_DATABASE_URL", "")
    if not url.startswith(("postgresql://", "postgres://")):
        print("set LEAFREEF_DATABASE_URL or pass --dsn", file=sys.stderr)
        return 1
    connection = connect(url)
    try:
        try:
            # Start the outer transaction before executing any statement so
            # leaving this block commits the migration instead of a savepoint.
            with connection.transaction():
                connection.execute("SET LOCAL search_path = pg_catalog")
                connection.execute("SET LOCAL lock_timeout='5s'")
                connection.execute("SET LOCAL statement_timeout='30s'")
                present = connection.execute(
                    "SELECT 1 FROM pg_namespace WHERE nspname = %s", (schema,)
                ).fetchone()
                if not present:
                    print(f"schema {schema} does not exist; refusing to create it", file=sys.stderr)
                    return 1
                results = pg_migrations.apply(connection, schema, dry_run=args.dry_run)
        except pg_migrations.MigrationError as error:
            print(f"migration refused: {error}", file=sys.stderr)
            return 2
    finally:
        connection.close()
    for result in results:
        print(f"{result['migration']}: {result['action']} ({result['reason']})")
    changed = sum(1 for result in results if result["applied"])
    print(f"schema={schema} applied={changed} planned={len(results)} dry_run={bool(args.dry_run)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
