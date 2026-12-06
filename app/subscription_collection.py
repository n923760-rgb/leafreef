"""Transactional PostgreSQL collection recording; no payment provider calls.

Caller must authenticate the operator, verify actual receipt, and own a
READ COMMITTED transaction which rolls back on any exception.
"""
from uuid import uuid4
from datetime import datetime, timezone
from .subscription_lifecycle import validate_collection
import re


def record_collection(conn, cycle_id: str, request_id: str, amount_halalas: int,
                      *, receipt_verified: bool) -> str:
    if receipt_verified is not True:
        raise ValueError("Verified receipt required")
    for value in (cycle_id, request_id):
        if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", value):
            raise ValueError("Invalid collection identifier")
    if type(amount_halalas) is not int or amount_halalas <= 0:
        raise ValueError("Invalid collection amount")
    # Serialize request identifiers across cycles before acquiring the cycle lock.
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                 ("leafreef-subscription-payment-request:" + request_id,))
    # A transaction-scoped lock serializes all writes for this cycle, without
    # granting UPDATE privileges on immutable cycle records.
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                 ("leafreef-subscription-cycle:" + cycle_id,))
    existing = conn.execute(
        "SELECT id, cycle_id, amount_halalas FROM subscription_payments WHERE request_id=%s",
        (request_id,)).fetchone()
    if existing is not None:
        if existing[1] != cycle_id or existing[2] != amount_halalas:
            raise ValueError("Collection request conflict")
        return existing[0]
    row = conn.execute("SELECT due_halalas FROM subscription_cycles WHERE id=%s",
                       (cycle_id,)).fetchone()
    if row is None:
        raise ValueError("Unknown cycle")
    paid = conn.execute(
        "SELECT COALESCE(SUM(amount_halalas),0) FROM subscription_payments WHERE cycle_id=%s",
        (cycle_id,)).fetchone()[0]
    validate_collection(row[0], paid, amount_halalas)
    payment_id = uuid4().hex
    conn.execute(
        "INSERT INTO subscription_payments (id,cycle_id,request_id,amount_halalas,created) "
        "VALUES (%s,%s,%s,%s,%s)",
        (payment_id, cycle_id, request_id, amount_halalas,
         datetime.now(timezone.utc).isoformat()))
    return payment_id
