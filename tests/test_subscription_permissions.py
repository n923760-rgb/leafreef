import unittest
from app.subscription_permissions import grant_statements
from app.subscription_schema import SUBSCRIPTION_TABLES
from app.pg_migrations import MigrationError


class SubscriptionPermissionTests(unittest.TestCase):
    def test_all_tables_scoped(self):
        sql = grant_statements("leafreef_test")
        for table in SUBSCRIPTION_TABLES:
            target = '"leafreef_test"."' + table + '"'
            self.assertIn(f'REVOKE ALL ON TABLE {target} FROM PUBLIC, "leafreef_app"', sql)
            self.assertIn(f'GRANT SELECT, INSERT ON TABLE {target} TO "leafreef_app"', sql)

    def test_only_selected_columns_mutable(self):
        updates = [s for s in grant_statements("leafreef_test") if s.startswith("GRANT UPDATE")]
        self.assertEqual(updates, [
            'GRANT UPDATE (name, phone) ON TABLE "leafreef_test"."subscription_customers" TO "leafreef_app"',
            'GRANT UPDATE (status) ON TABLE "leafreef_test"."subscription_contracts" TO "leafreef_app"',
            'GRANT UPDATE (status, delivery_date) ON TABLE "leafreef_test"."subscription_deliveries" TO "leafreef_app"',
            'GRANT UPDATE (start_date, end_date) ON TABLE "leafreef_test"."subscription_cycles" TO "leafreef_app"',
            'GRANT UPDATE (address_json, city_name, window_start, window_end, payment_method, transfer_account_json, purchase_fingerprint, paused_from, shift_days, cancel_effective_date, credit_halalas, invoice_id, invoice_url, invoice_token_hash, payment_mode) ON TABLE "leafreef_test"."subscription_contract_details" TO "leafreef_app"',
            'GRANT UPDATE (skip_reason, credit_halalas) ON TABLE "leafreef_test"."subscription_delivery_details" TO "leafreef_app"',
            'GRANT UPDATE (token_hash, created, revoked_at) ON TABLE "leafreef_test"."subscription_customer_tokens" TO "leafreef_app"',
            'GRANT UPDATE (delivery_id, quantity, state) ON TABLE "leafreef_test"."subscription_stock_holds" TO "leafreef_app"',
        ])

    def test_invalid_schema(self):
        with self.assertRaises(MigrationError):
            grant_statements("public")
