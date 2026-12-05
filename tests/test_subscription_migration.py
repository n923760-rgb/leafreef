import unittest

from app.pg_migrations import apply_subscription_schema, MigrationError
from app.subscription_schema import SUBSCRIPTION_TABLES


class FakeConnection:
    def __init__(self, names=("orders", "config", "products")):
        self.names = names
        self.calls = []

    def execute(self, sql, params=None):
        self.calls.append((sql, params))
        return self

    def fetchall(self):
        return [{"relname": name} for name in self.names]


class SubscriptionMigrationTests(unittest.TestCase):
    def test_default_is_read_only(self):
        conn = FakeConnection()
        result = apply_subscription_schema(conn, "leafreef_test")
        self.assertFalse(result["applied"])
        self.assertEqual(len(conn.calls), 1)
        self.assertTrue(conn.calls[0][0].startswith("SELECT"))

    def test_explicit_install_scopes_tables_and_references(self):
        conn = FakeConnection()
        result = apply_subscription_schema(conn, "leafreef_test", dry_run=False)
        self.assertTrue(result["applied"])
        statements = [sql for sql, _ in conn.calls if sql.startswith("CREATE TABLE")]
        self.assertEqual(len(statements), len(SUBSCRIPTION_TABLES))
        for table, sql in zip(SUBSCRIPTION_TABLES, statements):
            self.assertTrue(sql.startswith('CREATE TABLE "leafreef_test"."' + table + '"'))
            self.assertNotIn("REFERENCES subscription_", sql)
        self.assertIn("pg_advisory_xact_lock", conn.calls[0][0])

    def test_existing_relations_refused(self):
        for extra in (SUBSCRIPTION_TABLES[:1], SUBSCRIPTION_TABLES):
            conn = FakeConnection(("orders", "config", "products") + extra)
            with self.assertRaises(MigrationError):
                apply_subscription_schema(conn, "leafreef_test", dry_run=False)
            self.assertFalse(any(sql.startswith("CREATE") for sql, _ in conn.calls))

    def test_missing_base_refused(self):
        conn = FakeConnection(("orders",))
        with self.assertRaises(MigrationError):
            apply_subscription_schema(conn, "leafreef_test")

    def test_unsafe_schema_refused(self):
        conn = FakeConnection()
        with self.assertRaises(MigrationError):
            apply_subscription_schema(conn, "public", dry_run=False)
        self.assertEqual(conn.calls, [])
