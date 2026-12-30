"""Read-only operational order counts, independent of the admin list limit."""
from datetime import datetime, timedelta, timezone

# Delivered but never genuinely paid: a collectible claim. test_paid is
# not genuine payment but also not a customer debt, and refunded money
# was returned, so neither is a claim.
DELIVERED_UNPAID_PAYMENT_STATUSES = (
    "awaiting_payment", "awaiting_transfer", "awaiting_confirmation",
    "payment_setup_failed", "expired", "canceled",
)
DELIVERED_UNPAID_OVERDUE = timedelta(hours=48)


def _parse_time(value):
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo is not None else None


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
    rows = conn.execute(
        "SELECT total, delivered_at, created FROM orders "
        "WHERE fulfilment_status='delivered' "
        f"AND payment_status IN ({placeholders})",
        DELIVERED_UNPAID_PAYMENT_STATUSES).fetchall()
    total_halalas = 0
    oldest = None
    oldest_text = None
    over_48h = 0
    for row in rows:
        total_halalas += int(row["total"] or 0)
        stamp = _parse_time(row["delivered_at"]) or _parse_time(row["created"])
        if stamp is None:
            continue
        if oldest is None or stamp < oldest:
            oldest = stamp
            oldest_text = row["delivered_at"] or row["created"]
        if now - stamp > DELIVERED_UNPAID_OVERDUE:
            over_48h += 1
    return {"count": len(rows), "total_halalas": total_halalas,
            "oldest_delivered_at": oldest_text, "over_48h_count": over_48h}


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
          COUNT(CASE WHEN fulfilment_status<>'canceled' AND payment_status='paid' THEN 1 END) AS paid_orders
        FROM orders
    """).fetchone()
    result = dict(row)
    # Parse historical ISO timestamps rather than comparing mixed offset strings.
    today = invalid = 0
    for item in conn.execute("SELECT created FROM orders"):
        try:
            created = datetime.fromisoformat(item["created"])
            if created.tzinfo is None:
                raise ValueError("missing timezone")
        except (TypeError, ValueError):
            invalid += 1
            continue
        today += int(start <= created < end)
    return {**result, "today_orders": today, "invalid_created_count": invalid,
            "local_date": start.date().isoformat(),
            "delivered_unpaid": delivered_unpaid_summary(conn, now)}
