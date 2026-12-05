import json
import sqlite3
import unittest
from unittest.mock import patch
from app import subscriptions, config_documents
from app.subscription_plan_drafts import prepare_plan_draft


class PlanDraftTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.addCleanup(self.conn.close)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("CREATE TABLE config (key TEXT PRIMARY KEY, value TEXT)")
        self.line = {"product_id": "abc", "variant_id": "base", "modifier_id": "", "quantity": 2}
        self.plan = {"id": "week", "name": "Weekly", "description": "Test plan",
                     "cadence": "weekly", "deliveries": 2, "price_halalas": 5000,
                     "delivery_included": False, "enabled": True, "contents": [self.line]}
        self.cities = [{"id": "a", "enabled": 1, "district": "", "fee_halalas": 1000}]
        self.products = [{"id": "abc"}]

    def save(self, **changes):
        plan = {**self.plan, **changes}
        offers = subscriptions.Offers(enabled=True, plans=[plan])
        config_documents.write_items(self.conn, subscriptions.KEY, [offers.model_dump()])
        return subscriptions.read(self.conn)["revision"]

    def draft(self, revision, selected=()):
        return prepare_plan_draft(self.conn, "week", revision, "a", self.products, self.cities, selected)

    @patch("app.subscriptions.resolve_line", return_value={"name": "Test", "quantity": 2})
    def test_snapshot_and_fee(self, resolve):
        rev = self.save()
        draft = self.draft(rev)
        self.assertEqual(draft.terms.total_halalas, 7000)
        self.assertEqual(len(draft.delivery_snapshots), 2)
        self.assertEqual(json.loads(draft.delivery_snapshots[0])[0]["product_id"], "abc")
        self.save(price_halalas=6000)
        self.assertEqual(draft.terms.total_halalas, 7000)
        with self.assertRaises(ValueError):
            self.draft(rev)

    @patch("app.subscriptions.resolve_line", return_value={"name": "Test"})
    def test_selection_and_menus(self, resolve):
        choice = {**self.line, "product_id": "def"}
        extra = {**self.line, "product_id": "ghi"}
        rev = self.save(selection={"pick_count": 1, "choices": [choice]},
                        delivery_menus=[[extra], [{**extra, "quantity": 3}]])
        draft = self.draft(rev, (("def", "base", ""),))
        self.assertEqual(draft.terms.deliveries, 2)
        self.assertNotEqual(*draft.delivery_snapshots)
        with self.assertRaises(ValueError):
            self.draft(rev)
        with self.assertRaises(ValueError):
            self.draft(rev, (("unknown", "base", ""),))

    def test_city_scope(self):
        with self.assertRaises(ValueError):
            self.draft(self.save(city_ids=["b"]))

    def test_unschedulable_legacy_month(self):
        with self.assertRaises(ValueError):
            self.draft(self.save(cadence="monthly", deliveries=31))

    def test_empty_plan(self):
        with self.assertRaises(ValueError):
            self.draft(self.save(contents=[]))

    @patch("app.subscriptions.resolve_line", side_effect=ValueError("Unavailable product"))
    def test_unavailable(self, resolve):
        with self.assertRaises(ValueError):
            self.draft(self.save())

    @patch("app.subscriptions.resolve_line", return_value={"name": "Test"})
    def test_included_delivery(self, resolve):
        self.assertEqual(self.draft(self.save(delivery_included=True)).terms.total_halalas, 5000)

    def test_real_catalog_resolution(self):
        self.products = [{"id": "abc", "name": "Test", "unit": "g",
                          "options_json": json.dumps({"package_mode": "explicit",
                              "variants": [{"id": "base", "name": "Pack", "enabled": True,
                                            "price_halalas": 200, "weight": 150}],
                              "modifiers": []})}]
        rev = self.save()
        snapshot = json.loads(self.draft(rev).delivery_snapshots[0])[0]
        self.assertEqual((snapshot["name"], snapshot["weight"], snapshot["quantity"]),
                         ("Test", 150, 2))
        self.products = []
        from fastapi import HTTPException
        with self.assertRaises(HTTPException):
            self.draft(rev)

    def test_disabled_city(self):
        self.cities[0]["enabled"] = 0
        with self.assertRaises(ValueError):
            self.draft(self.save())
