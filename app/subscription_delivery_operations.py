"""Owner-confirmed, monotonic delivery operations.

Caller owns authorization and a READ COMMITTED transaction with trusted search
path. No automatic fulfilment, stock changes, refunds, or payment writes.
"""
from datetime import datetime, timezone
from uuid import uuid4
from .subscription_admin_read import _identifier

_NEXT = {
    "scheduled": "preparing",
    "preparing": "delivering",
    "delivering": "delivered",
}


def advance_delivery(conn, contract_id, cycle_id, delivery_id, expected, target, *, confirmed,
                     require_payment=False, payment_override=False,
                     credit_limit_halalas=0, on_transition=None):
    """Advance exactly one scoped delivery; exact retries do not duplicate events.

    Cancellation is deliberately excluded until its financial and delivery
    policy is agreed. A stale action after a later transition is rejected.
    """
    for value in (contract_id, cycle_id, delivery_id):
        _identifier(value)
    if (confirmed is not True or not isinstance(expected, str)
            or not isinstance(target, str) or _NEXT.get(expected) != target):
        raise ValueError("Invalid or unconfirmed delivery transition")

    # Same lock as contract status management, activation and renewal.
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                 ("leafreef-subscription-contract:" + contract_id,))
    row = conn.execute(
        """SELECT d.status,c.status
           FROM subscription_deliveries d
           JOIN subscription_cycles cy ON cy.id=d.cycle_id
           JOIN subscription_contracts c ON c.id=cy.contract_id
           WHERE c.id=%s AND cy.id=%s AND d.id=%s""",
        (contract_id, cycle_id, delivery_id)).fetchone()
    if row is None:
        raise ValueError("Unknown delivery")
    event = f"delivery:{delivery_id}:{expected}:{target}"
    # A target state alone is not proof that this operation was recorded.
    if row[0] == target:
        recorded = conn.execute(
            "SELECT 1 FROM subscription_events WHERE contract_id=%s AND event_type=%s LIMIT 1",
            (contract_id, event)).fetchone()
        if recorded is not None:
            return target
    if row[1] != "active" or row[0] != expected:
        raise ValueError("Delivery state changed; refresh before retry")
    if require_payment and target == "preparing":
        # Preparation only after this delivery's cycle is paid (or within
        # the owner's credit limit / explicit recorded admin override).
        from .subscription_complete import enforce_payment_gate
        enforce_payment_gate(conn, contract_id, cycle_id,
                             credit_limit_halalas=credit_limit_halalas,
                             override=payment_override,
                             scope=f"preparing:{delivery_id}")
    if on_transition is not None:
        on_transition(conn, delivery_id, target)
    changed = conn.execute(
        """UPDATE subscription_deliveries SET status=%s
           WHERE id=%s AND cycle_id=%s AND status=%s RETURNING id""",
        (target, delivery_id, cycle_id, expected)).fetchone()
    if changed is None:
        raise ValueError("Delivery state changed; refresh before retry")
    conn.execute(
        "INSERT INTO subscription_events (id,contract_id,event_type,created) VALUES (%s,%s,%s,%s)",
        (uuid4().hex, contract_id, event, datetime.now(timezone.utc).isoformat()))
    return target
