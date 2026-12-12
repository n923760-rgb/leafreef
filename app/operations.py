"""Read-only operational order counts, independent of the admin list limit."""
from datetime import datetime, timedelta, timezone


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
            "local_date": start.date().isoformat()}
