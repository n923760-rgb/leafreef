from datetime import date
import json
import sqlite3
import unittest
from unittest.mock import patch

from app.subscription_daily_operations import daily_subscription_operations
from app.subscription_schema import DDL


class Cursor:
    def __init__(self, db):
        self.db = db

    def execute(self, query, params):
        self.assert_read(query)
        return self.db.execute(query.replace("%s", "?"), params)

    @staticmethod
    def assert_read(query):
        assert query.lstrip().startswith("SELECT")
        assert "address_json" not in query and "subscription_customers" not in query


def line(**overrides):
    return dict(product_id="abc", variant_id="pack", modifier_id="", name="خضار",
                variant_name="عبوة", weight=150, unit="g", modifiers=[], quantity=2) | overrides


def populate(db):
    for stmt in DDL:
        db.execute(stmt)
    db.execute("INSERT INTO subscription_customers VALUES ('u','PRIVATE','SECRET','now')")
    db.execute("INSERT INTO subscription_contracts VALUES ('c','u','r','{}','2027-01-01','active','now')")
    db.execute("INSERT INTO subscription_cycles VALUES ('cy','c',0,'2027-01-01','2027-02-01',5000)")


def delivery(db, did, day, state, menu):
    db.execute("INSERT INTO subscription_deliveries VALUES (%s,%s,%s,%s,%s,%s)"
               if not isinstance(db, sqlite3.Connection) else
               "INSERT INTO subscription_deliveries VALUES (?,?,?,?,?,?)",
               (did, "cy", day, json.dumps(menu, ensure_ascii=False), "PRIVATE ADDRESS", state))


class DailyOperationsTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        populate(self.db)

    def report(self):
        return daily_subscription_operations(Cursor(self.db), day=date(2027, 1, 6))

    def test_totals_and_overdue_without_pii(self):
        delivery(self.db, "a", "2027-01-03", "scheduled", [line()])
        delivery(self.db, "b", "2027-01-06", "preparing", [line(quantity=3)])
        delivery(self.db, "c", "2027-01-04", "delivering", [line(quantity=20)])
        delivery(self.db, "d", "2027-01-02", "delivered", [line()])
        delivery(self.db, "e", "2027-01-07", "scheduled", [line()])
        delivery(self.db, "f", "2027-01-05", "canceled", [line()])
        result = self.report()
        self.assertEqual(result["counts"], dict(scheduled=1, preparing=1, delivering=1))
        self.assertEqual(result["overdue"], 2)
        self.assertEqual(result["preparation"][0]["quantity"], 5)
        self.assertEqual(result["preparation"][0]["total_weight"], 750)
        self.assertTrue(result["preparation_complete"])
        self.assertNotIn("PRIVATE", str(result))
        self.assertNotIn("SECRET", str(result))

    def test_historical_packages_and_preparations_separate(self):
        delivery(self.db, "a", "2027-01-03", "scheduled", [
            line(), line(modifier_id="cut", modifiers=["مقطع"])])
        delivery(self.db, "b", "2027-01-06", "preparing", [line(weight=250)])
        result = self.report()
        self.assertEqual(len(result["preparation"]), 3)
        self.assertEqual(sorted(row["total_weight"] for row in result["preparation"]), [300, 300, 500])

    def test_legacy_or_corrupt_snapshot_withholds_totals(self):
        delivery(self.db, "a", "2027-01-03", "scheduled", [line()])
        delivery(self.db, "b", "2027-01-06", "preparing", [{"product_id": "abc"}])
        result = self.report()
        self.assertFalse(result["preparation_complete"])
        self.assertEqual(result["requires_review"], 1)
        self.assertEqual(result["preparation"], [])
        self.assertTrue(result["deliveries"][1]["requires_review"])

    def test_inactive_open_delivery_warns(self):
        delivery(self.db, "a", "2027-01-03", "scheduled", [line()])
        self.db.execute("UPDATE subscription_contracts SET status='paused'")
        self.assertEqual(self.report()["requires_review"], 1)

    def test_never_returns_truncated_workload(self):
        delivery(self.db, "a", "2027-01-03", "scheduled", [line()])
        delivery(self.db, "b", "2027-01-06", "scheduled", [line()])
        with patch("app.subscription_daily_operations._MAX_DELIVERIES", 1):
            with self.assertRaises(ValueError):
                self.report()

    def test_invalid_quantities_and_duplicate_selection(self):
        for menu in ([line(quantity=True)], [line(weight=0)], [line(), line()]):
            with self.subTest(menu=menu):
                self.db.execute("DELETE FROM subscription_deliveries")
                delivery(self.db, "a", "2027-01-03", "scheduled", menu)
                self.assertFalse(self.report()["preparation_complete"])

    def test_empty_and_bad_date(self):
        result = self.report()
        self.assertTrue(result["preparation_complete"])
        self.assertEqual(result["deliveries"], [])
        with self.assertRaises(ValueError):
            daily_subscription_operations(Cursor(self.db), day="2027-01-06")
