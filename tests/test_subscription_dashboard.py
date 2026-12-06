import sqlite3
import unittest
from datetime import date
from app.subscription_dashboard import subscription_summary


class Cursor:
    def __init__(self, conn):
        self.conn = conn

    def execute(self, sql, args):
        return self.conn.execute(sql.replace("%s","?"),args)


class DashboardTests(unittest.TestCase):
    def test_summary(self):
        with sqlite3.connect(":memory:") as conn:
            conn.executescript("""
                CREATE TABLE subscription_contracts(id TEXT,status TEXT);
                CREATE TABLE subscription_cycles(id TEXT,contract_id TEXT,due_halalas INTEGER,end_date TEXT);
                CREATE TABLE subscription_payments(cycle_id TEXT,amount_halalas INTEGER);
                CREATE TABLE subscription_deliveries(delivery_date TEXT,status TEXT);
                INSERT INTO subscription_contracts VALUES ('a','active'),('b','active'),('c','pending'),('d','paused');
                INSERT INTO subscription_cycles VALUES ('x','a',10000,'2027-01-05'),('y','b',5000,'2026-12-31'),('z','a',10000,'2026-12-05');
                INSERT INTO subscription_payments VALUES ('x',2000),('x',3000),('z',10000);
                INSERT INTO subscription_deliveries VALUES ('2027-01-01','scheduled'),('2027-01-01','delivered');
            """)
            result = subscription_summary(Cursor(conn),today=date(2027,1,1))
            self.assertEqual(result,dict(as_of="2027-01-01",active=2,pending=1,paused=1,
                renewal_due=1,renewal_overdue=1,due_halalas=25000,collected_halalas=15000,
                remaining_halalas=10000,contracts_with_balance=2,open_deliveries_today=1))
