import sqlite3
from datetime import datetime, timezone
import unittest

from app.operations import order_summary


class OperationsTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("CREATE TABLE orders (created TEXT, fulfilment_status TEXT, payment_status TEXT)")
        self.addCleanup(self.conn.close)

    def test_all_orders_and_saudi_day(self):
        rows = [
            ("2026-12-04T20:59:59+00:00", "new", "awaiting_transfer"),
            ("2026-12-04T21:00:00+00:00", "preparing", "paid"),
            ("2026-12-05T23:59:59+03:00", "delivered", "test_paid"),
            ("2026-12-05T21:00:00+00:00", "canceled", "awaiting_confirmation"),
            ("invalid", "canceled", "paid"),
        ]
        rows += [("2026-12-01T00:00:00+00:00", "delivered", "paid")] * 300
        self.conn.executemany("INSERT INTO orders VALUES (?,?,?)", rows)
        result = order_summary(self.conn, datetime(2026,12,5,12,tzinfo=timezone.utc))
        expected = dict(total_orders=305, open_orders=2, delivered_orders=301,
                        preparing_orders=1, new_orders=1, pending_collection_orders=1,
                        paid_orders=301, today_orders=2, invalid_created_count=1,
                        local_date="2026-12-05")
        self.assertEqual(result, expected)

    def test_empty(self):
        result = order_summary(self.conn, datetime(2026,12,5,tzinfo=timezone.utc))
        self.assertTrue(all(value == 0 for key,value in result.items() if key != "local_date"))

    def test_naive_clock_rejected(self):
        with self.assertRaises(ValueError):
            order_summary(self.conn, datetime(2026,12,5))
