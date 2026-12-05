"""Opt-in acceptance against a disposable PostgreSQL database only."""
import os
import unittest
import uuid

from app.pg_migrations import apply_subscription_schema, MigrationError
from app.subscription_schema import SUBSCRIPTION_TABLES


@unittest.skipUnless(os.getenv("LEAFREEF_SUBSCRIPTION_TEST_DSN"), "Disposable PostgreSQL required")
class SubscriptionNativeTests(unittest.TestCase):
    def test_install_constraints_and_rollback(self):
        import psycopg
        from psycopg.rows import dict_row
        schema = "leafreef_qa_" + uuid.uuid4().hex
        with psycopg.connect(os.environ["LEAFREEF_SUBSCRIPTION_TEST_DSN"], row_factory=dict_row) as conn:
            self.assertEqual(conn.info.server_version // 10000, 17)
            self.assertEqual(conn.info.dbname, "leafreef_subscription_qa")
            with conn.transaction(force_rollback=True):
                conn.execute(f'CREATE SCHEMA "{schema}"')
                for name in ("orders", "config", "products"):
                    conn.execute(f'CREATE TABLE "{schema}"."{name}" (id TEXT PRIMARY KEY)')
                self.assertFalse(apply_subscription_schema(conn, schema)["applied"])
                self.assertTrue(apply_subscription_schema(conn, schema, dry_run=False)["applied"])
                rows = conn.execute("SELECT tablename FROM pg_tables WHERE schemaname=%s", (schema,)).fetchall()
                self.assertEqual({r["tablename"] for r in rows}, set(SUBSCRIPTION_TABLES) | {"orders","config","products"})
                with self.assertRaises(MigrationError):
                    apply_subscription_schema(conn, schema, dry_run=False)
                conn.execute("SELECT set_config('search_path',%s,true)", ('"'+schema+'",pg_catalog',))
                conn.execute("INSERT INTO subscription_customers VALUES ('u','Test','000','now')")
                conn.execute("INSERT INTO subscription_contracts VALUES ('c','u','r','{}','2027-01-01','active','now')")
                conn.execute("INSERT INTO subscription_cycles VALUES ('p','c',0,'2027-01-01','2027-02-01',1000)")
                with self.assertRaises(psycopg.errors.CheckViolation):
                    with conn.transaction():
                        conn.execute("INSERT INTO subscription_payments VALUES ('m','p','req',0,'now')")
                with self.assertRaises(psycopg.errors.ForeignKeyViolation):
                    with conn.transaction():
                        conn.execute("INSERT INTO subscription_payments VALUES ('m','missing','req',100,'now')")
                self.assertEqual(conn.execute("SELECT count(*) AS n FROM subscription_payments").fetchone()["n"], 0)
            self.assertIsNone(conn.execute("SELECT 1 FROM pg_namespace WHERE nspname=%s", (schema,)).fetchone())


    def test_runtime_permissions(self):
        import psycopg
        from psycopg.rows import dict_row
        from app.subscription_permissions import grant_statements
        schema = "leafreef_qa_" + uuid.uuid4().hex
        with psycopg.connect(os.environ["LEAFREEF_SUBSCRIPTION_TEST_DSN"], row_factory=dict_row) as conn:
            self.assertEqual(conn.info.dbname, "leafreef_subscription_qa")
            self.assertEqual(conn.info.server_version // 10000, 17)
            with conn.transaction(force_rollback=True):
                self.assertIsNone(conn.execute("SELECT 1 FROM pg_roles WHERE rolname='leafreef_app'").fetchone())
                conn.execute("CREATE ROLE leafreef_app NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT")
                conn.execute(f'CREATE SCHEMA "{schema}"')
                for name in ("orders", "config", "products"):
                    conn.execute(f'CREATE TABLE "{schema}"."{name}" (id TEXT PRIMARY KEY)')
                apply_subscription_schema(conn, schema, dry_run=False)
                conn.execute(f'GRANT USAGE ON SCHEMA "{schema}" TO leafreef_app')
                for statement in grant_statements(schema):
                    conn.execute(statement)
                conn.execute("SET LOCAL ROLE leafreef_app")
                conn.execute("SELECT set_config('search_path',%s,true)", ('"'+schema+'",pg_catalog',))
                conn.execute("INSERT INTO subscription_customers VALUES ('u','Test','000','now')")
                conn.execute("INSERT INTO subscription_contracts VALUES ('c','u','r','{}','2027-01-01','active','now')")
                conn.execute("INSERT INTO subscription_cycles VALUES ('p','c',0,'2027-01-01','2027-02-01',1000)")
                conn.execute("INSERT INTO subscription_payments VALUES ('m','p','pay',100,'now')")
                conn.execute("UPDATE subscription_contracts SET status='paused' WHERE id='c'")
                for sql in (
                    "UPDATE subscription_contracts SET terms_json='changed'",
                    "UPDATE subscription_cycles SET due_halalas=1",
                    "UPDATE subscription_payments SET amount_halalas=1",
                    "DELETE FROM subscription_payments",
                    "DROP TABLE subscription_payments",
                ):
                    with self.subTest(sql=sql), self.assertRaises(psycopg.errors.InsufficientPrivilege):
                        with conn.transaction():
                            conn.execute(sql)
                self.assertEqual(conn.execute("SELECT amount_halalas FROM subscription_payments").fetchone()["amount_halalas"], 100)
