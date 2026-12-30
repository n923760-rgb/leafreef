"""Read-only operational order counts, independent of the admin list limit.

Counts are computed in SQL over indexed columns. "Today" and delivered-
unpaid age use the epoch-microsecond columns added by migration 008
(``created_epoch_us`` / ``delivered_epoch_us``), backfilled from the ISO
text timestamps with their offsets honoured, so no query scans or parses
every order row in Python. Rows whose text timestamp is missing an
offset or unparseable keep a NULL epoch: they count in
``invalid_created_count`` and never in today's count, exactly as the
previous parse-every-row implementation treated them.
"""
from datetime import datetime, timedelta, timezone

# Delivered but never genuinely paid: a collectible claim. test_paid is
# not genuine payment but also not a customer debt, and refunded money
# was returned, so neither is a claim.
DELIVERED_UNPAID_PAYMENT_STATUSES = (
    "awaiting_payment", "awaiting_transfer", "awaiting_confirmation",
    "payment_setup_failed", "expired", "canceled",
)
DELIVERED_UNPAID_OVERDUE = timedelta(hours=48)


def epoch_us(value):
    """Epoch microseconds for an aware datetime / ISO text, else None."""
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return None
    if not isinstance(value, datetime) or value.tzinfo is None:
        return None
    delta = value.astimezone(timezone.utc) - datetime(1970, 1, 1, tzinfo=timezone.utc)
    return (delta.days * 86_400 + delta.seconds) * 1_000_000 + delta.microseconds


def backfill_order_epochs(conn):
    """Fill NULL epoch columns from ISO text (SQLite boot / tests).

    Only rows still missing an epoch are read, so steady-state boots do
    not scan history. PostgreSQL gets the same backfill in migration 008.
    """
    for text_col, epoch_col in (("created", "created_epoch_us"),
                                ("delivered_at", "delivered_epoch_us")):
        rows = conn.execute(
            f"SELECT id, {text_col} AS stamp FROM orders "
            f"WHERE {epoch_col} IS NULL AND {text_col} IS NOT NULL").fetchall()
        for row in rows:
            stamp = epoch_us(row["stamp"])
            if stamp is not None:
                conn.execute(
                    f"UPDATE orders SET {epoch_col}=? WHERE id=?",
                    (stamp, row["id"]))


def delivered_unpaid_summary(conn, now=None):
    """Count/amount/age of delivered-unpaid claims over ALL orders.

    Independent of the admin list's 250-order window: an old claim stays
    visible until collected. Age runs from delivered_at, falling back
    to the order creation time for legacy rows without one.
    """
    now = datetime.now(timezone.utc) if now is None else now
    if now.tzinfo is None:
        raise ValueError("timezone-aware datetime required")
    placeholders = ",".join("?" for _ in DELIVERED_UNPAID_PAYMENT_STATUSES)
    effective = "COALESCE(delivered_epoch_us, created_epoch_us)"
    row = conn.execute(
        "SELECT COUNT(*) AS count, COALESCE(SUM(total),0) AS total_halalas, "
        f"COUNT(CASE WHEN {effective} IS NOT NULL AND {effective} < ? "
        "THEN 1 END) AS over_48h_count "
        "FROM orders WHERE fulfilment_status='delivered' "
        f"AND payment_status IN ({placeholders})",
        (epoch_us(now - DELIVERED_UNPAID_OVERDUE),
         *DELIVERED_UNPAID_PAYMENT_STATUSES)).fetchone()
    oldest = conn.execute(
        "SELECT delivered_at, created FROM orders "
        "WHERE fulfilment_status='delivered' "
        f"AND payment_status IN ({placeholders}) "
        f"AND {effective} IS NOT NULL "
        f"ORDER BY {effective} ASC, id ASC LIMIT 1",
        DELIVERED_UNPAID_PAYMENT_STATUSES).fetchone()
    return {"count": row["count"], "total_halalas": int(row["total_halalas"]),
            "oldest_delivered_at": (oldest["delivered_at"] or oldest["created"])
            if oldest else None,
            "over_48h_count": row["over_48h_count"]}


def order_summary(conn, now=None):
    """Count all orders by current state; today's count uses Saudi local time.

    Collection counts exclude canceled orders and test payments. They are
    order counts, not cash-flow or profit measurements.
    """
    now = datetime.now(timezone.utc) if now is None else now
    if now.tzinfo is None:
        raise ValueError("timezone-aware datetime required")
    saudi = timezone(timedelta(hours=3))
    start = now.astimezone(saudi).replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=1)
    row = conn.execute("""
        SELECT COUNT(*) AS total_orders,
          COUNT(CASE WHEN fulfilment_status IN ('new','accepted','preparing','delivering') THEN 1 END) AS open_orders,
          COUNT(CASE WHEN fulfilment_status='delivered' THEN 1 END) AS delivered_orders,
          COUNT(CASE WHEN fulfilment_status='preparing' THEN 1 END) AS preparing_orders,
          COUNT(CASE WHEN fulfilment_status='new' THEN 1 END) AS new_orders,
          COUNT(CASE WHEN fulfilment_status<>'canceled' AND payment_status IN ('awaiting_transfer','awaiting_confirmation','awaiting_payment') THEN 1 END) AS pending_collection_orders,
          COUNT(CASE WHEN fulfilment_status IN ('new','accepted','preparing','delivering') AND payment_status IN ('payment_setup_failed','expired','canceled','refunded') THEN 1 END) AS electronic_payment_review_orders,
          COUNT(CASE WHEN fulfilment_status<>'canceled' AND payment_status='paid' THEN 1 END) AS paid_orders,
          COUNT(CASE WHEN created_epoch_us>=? AND created_epoch_us<? THEN 1 END) AS today_orders,
          COUNT(CASE WHEN created_epoch_us IS NULL THEN 1 END) AS invalid_created_count
        FROM orders
    """, (epoch_us(start), epoch_us(end))).fetchone()
    result = dict(row)
    return {**result,
            "local_date": start.date().isoformat(),
            "delivered_unpaid": delivered_unpaid_summary(conn, now)}
