import sqlite3
import unittest

from app.subscription_schema import DDL, SUBSCRIPTION_TABLES


class SubscriptionSchemaTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.addCleanup(self.conn.close)
        self.conn.execute("PRAGMA foreign_keys=ON")
        for statement in DDL:
            self.conn.execute(statement)
        self.conn.execute("INSERT INTO subscription_customers VALUES ('u','Test','000','now')")
        self.conn.execute("INSERT INTO subscription_contracts VALUES ('c','u','r','{}','2027-01-01','active','now')")
        self.conn.execute("INSERT INTO subscription_cycles VALUES ('p','c',0,'2027-01-01','2027-02-01',1000)")
        self.conn.commit()

    def test_tables(self):
        names = {r[0] for r in self.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertEqual(names, set(SUBSCRIPTION_TABLES))

    def test_contract_constraints(self):
        for values in (("c2","missing","r2","{}","2027-01-01","active","now"),
                       ("c2","u","r","{}","2027-01-01","active","now"),
                       ("c2","u","r2","{}","2027-01-01","invalid","now")):
            with self.assertRaises(sqlite3.IntegrityError):
                self.conn.execute("INSERT INTO subscription_contracts VALUES (?,?,?,?,?,?,?)", values)

    def test_completed_contract_status_is_allowed(self):
        self.conn.execute("INSERT INTO subscription_contracts VALUES ('c3','u','r3','{}','2027-01-01','completed','now')")
        self.conn.commit()
        self.assertEqual(self.conn.execute("SELECT status FROM subscription_contracts WHERE id='c3'").fetchone()[0], "completed")

    def test_cycle_constraints(self):
        for values in (("p2","c",0,"2027-02-01","2027-03-01",1000),
                       ("p2","c",1,"2027-02-01","2027-02-01",1000),
                       ("p2","c",1,"2027-02-01","2027-03-01",0),
                       ("p2","c",-1,"2027-02-01","2027-03-01",1000)):
            with self.assertRaises(sqlite3.IntegrityError):
                self.conn.execute("INSERT INTO subscription_cycles VALUES (?,?,?,?,?,?)", values)

    def test_delivery_constraints(self):
        self.conn.execute("INSERT INTO subscription_deliveries VALUES ('d','p','2027-01-02','[]','{}','scheduled')")
        for values in (("d2","p","2027-01-02","[]","{}","scheduled"),
                       ("d2","missing","2027-01-03","[]","{}","scheduled"),
                       ("d2","p","2027-01-03","[]","{}","invalid")):
            with self.assertRaises(sqlite3.IntegrityError):
                self.conn.execute("INSERT INTO subscription_deliveries VALUES (?,?,?,?,?,?)", values)

    def test_payment_constraints(self):
        self.conn.execute("INSERT INTO subscription_payments VALUES ('m','p','req',500,'now')")
        for values in (("m2","p","req",500,"now"), ("m2","p","req2",0,"now"),
                       ("m2","p","req2",-1,"now"), ("m2","missing","req2",500,"now")):
            with self.assertRaises(sqlite3.IntegrityError):
                self.conn.execute("INSERT INTO subscription_payments VALUES (?,?,?,?,?)", values)

    def test_transaction_rollback(self):
        with self.assertRaises(sqlite3.IntegrityError):
            with self.conn:
                self.conn.execute("INSERT INTO subscription_payments VALUES ('m','p','req',500,'now')")
                self.conn.execute("INSERT INTO subscription_payments VALUES ('m2','p','req',500,'now')")
        self.assertEqual(self.conn.execute("SELECT count(*) FROM subscription_payments").fetchone()[0], 0)
