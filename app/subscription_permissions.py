"""Explicit grants for existing subscription tables; never run at startup."""
from app.pg_migrations import validate_schema, quote_identifier
from app.subscription_schema import SUBSCRIPTION_TABLES


def grant_statements(schema):
    prefix = quote_identifier(validate_schema(schema)) + "."
    role = '"leafreef_app"'
    statements = []
    for table in SUBSCRIPTION_TABLES:
        target = prefix + quote_identifier(table)
        statements.append(f"REVOKE ALL ON TABLE {target} FROM PUBLIC, {role}")
        statements.append(f"GRANT SELECT, INSERT ON TABLE {target} TO {role}")
    for table, columns in (
        ("subscription_customers", "name, phone"),
        ("subscription_contracts", "status"),
        ("subscription_deliveries", "status"),
    ):
        target = prefix + quote_identifier(table)
        statements.append(f"GRANT UPDATE ({columns}) ON TABLE {target} TO {role}")
    return tuple(statements)
