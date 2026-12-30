import sqlite3
from datetime import datetime, timezone
import unittest

from app.operations import backfill_order_epochs, order_summary


class OperationsTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("CREATE TABLE orders (id TEXT PRIMARY KEY, created TEXT, fulfilment_status TEXT, payment_status TEXT, total INTEGER NOT NULL DEFAULT 0, delivered_at TEXT, created_epoch_us INTEGER, delivered_epoch_us INTEGER)")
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
        rows += [("2026-12-01T00:00:00+00:00", "new", state) for state in ("payment_setup_failed", "expired", "canceled", "refunded")]
        rows += [("2026-12-01T00:00:00+00:00", "canceled", "expired")]
        self.conn.executemany("INSERT INTO orders (id,created,fulfilment_status,payment_status) VALUES (?,?,?,?)",
                              [(str(i), *row) for i, row in enumerate(rows)])
        backfill_order_epochs(self.conn)  # mixed offsets honoured, invalid stays NULL
        result = order_summary(self.conn, datetime(2026,12,5,12,tzinfo=timezone.utc))
        expected = dict(total_orders=310, open_orders=6, delivered_orders=301,
                        preparing_orders=1, new_orders=5, pending_collection_orders=1,
                        electronic_payment_review_orders=4,
                        paid_orders=301, today_orders=2, invalid_created_count=1,
                        local_date="2026-12-05",
                        delivered_unpaid=dict(count=0, total_halalas=0,
                                              oldest_delivered_at=None,
                                              over_48h_count=0))
        self.assertEqual(result, expected)

    def test_empty(self):
        result = order_summary(self.conn, datetime(2026,12,5,tzinfo=timezone.utc))
        self.assertTrue(all(value == 0 for key,value in result.items()
                            if key not in ("local_date", "delivered_unpaid")))
        self.assertEqual(result["delivered_unpaid"],
                         dict(count=0, total_halalas=0,
                              oldest_delivered_at=None, over_48h_count=0))

    def test_naive_clock_rejected(self):
        with self.assertRaises(ValueError):
            order_summary(self.conn, datetime(2026,12,5))


    def test_admin_query_preserves_old_open_orders(self):
        # Execute the actual SQL used by admin_data against synthetic history.
        import ast
        from pathlib import Path
        source = Path(__file__).resolve().parents[1] / "app" / "main.py"
        tree = ast.parse(source.read_text(encoding="utf-8"))
        route = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                     and n.name == "admin_data")
        queries = [n.value for n in ast.walk(route)
                   if isinstance(n, ast.Constant) and isinstance(n.value, str)
                   and n.value.startswith("SELECT o.id,")]
        self.assertEqual(len(queries), 1)
        # Explicit admin column list (M8): synthetic schema carries every
        # column the query selects, and none of the token columns.
        for column in ("id","zone_id","district","customer","phone","address",
                       "notes","items_json","subtotal","shipping","method",
                       "review_due_at","admin_note",
                       "transfer_account_json","invoice_id","delivery_date",
                       "delivery_window_start","delivery_window_end","delivery_city",
                       "reservation_expires_at","payment_mode","refund_status",
                       "refunded_halalas","refund_pending_halalas"):
            if column != "id":
                self.conn.execute(f"ALTER TABLE orders ADD COLUMN {column} TEXT")
        self.conn.execute("CREATE TABLE zones (id TEXT, district TEXT, city TEXT)")
        self.conn.executemany(
            "INSERT INTO orders (id,created,fulfilment_status,payment_status) VALUES (?,?,?,?)",
            [(f"recent-{i:03}", "2026-12-05T12:00:00+00:00", "delivered", "paid")
             for i in range(300)] +
            [("old-open", "2026-11-01T12:00:00+00:00", "preparing", "paid"),
             ("old-closed", "2026-11-01T12:00:00+00:00", "delivered", "paid"),
             ("recent-open", "2026-12-05T13:00:00+00:00", "new", "awaiting_transfer")])
        self.conn.execute(
            "INSERT INTO orders (id,created,fulfilment_status,payment_status) "
            "VALUES (?,?,?,?)",
            ("old-claim", "2026-10-01T12:00:00+00:00", "delivered",
             "awaiting_confirmation"))
        ids = [row["id"] for row in self.conn.execute(queries[0])]
        self.assertEqual(len(ids), 252)
        self.assertEqual(len(set(ids)), len(ids))
        self.assertIn("old-open", ids)
        self.assertIn("old-claim", ids)  # delivered-unpaid ignores the window
        self.assertNotIn("old-closed", ids)
        self.assertEqual(ids[0], "recent-open")
