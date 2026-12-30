import unittest

from app.subscription_schema import SUBSCRIPTION_TABLES
from scripts import prepare_release_backup as backup


class SubscriptionBackupTests(unittest.TestCase):
    def test_legacy_and_complete_schema(self):
        self.assertEqual(backup.verified_tables(backup.TABLES), backup.TABLES)
        complete = backup.TABLES + SUBSCRIPTION_TABLES
        self.assertEqual(backup.verified_tables(reversed(complete)), complete)

    def test_migrated_schema_with_registry_accepted(self):
        # pg_migrate creates schema_migrations; a migrated schema (with or
        # without subscriptions) is expected state, not an unknown table,
        # and the registry rows are hashed into the backup summary.
        migrated = backup.TABLES + backup.OPTIONAL_TABLES
        self.assertEqual(backup.verified_tables(reversed(migrated)), migrated)
        complete = backup.TABLES + SUBSCRIPTION_TABLES + backup.OPTIONAL_TABLES
        self.assertEqual(backup.verified_tables(reversed(complete)), complete)
        sql = backup.summary_sql("leafreef_test", True, tables=migrated)
        self.assertIn('FROM "leafreef_test"."schema_migrations" t)', sql)
        self.assertNotIn("schema_migrations", backup.summary_sql("leafreef_test"))

    def test_partial_and_unknown_schema_refused(self):
        for tables in ((), backup.TABLES[:-1], backup.TABLES + SUBSCRIPTION_TABLES[:-1],
                       backup.TABLES + ("unexpected",),
                       backup.TABLES + SUBSCRIPTION_TABLES + ("unexpected",)):
            with self.subTest(tables=tables), self.assertRaises(backup.BackupError):
                backup.verified_tables(tables)

    def test_subscription_hash_coverage(self):
        complete = backup.TABLES + SUBSCRIPTION_TABLES
        sql = backup.summary_sql("leafreef_test", True, tables=complete)
        legacy = backup.summary_sql("leafreef_test")
        for table in complete:
            self.assertIn('FROM "leafreef_test"."' + table + '" t)', sql)
        for table in SUBSCRIPTION_TABLES:
            self.assertNotIn(table, legacy)
        self.assertIn("pg_export_snapshot()", sql)

    def test_unsafe_schema_refused(self):
        with self.assertRaises(backup.BackupError):
            backup.summary_sql("public", tables=backup.TABLES + SUBSCRIPTION_TABLES)
