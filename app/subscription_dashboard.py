"""Owner-only aggregate metrics; no customer PII or financial mutations."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


def subscription_summary(cursor, *, today=None):
    today = today if today is not None else datetime.now(ZoneInfo("Asia/Riyadh")).date()
    row = cursor.execute(
        """WITH balances AS (
            SELECT c.id,c.contract_id,c.due_halalas,
                   COALESCE((SELECT SUM(p.amount_halalas) FROM subscription_payments p
                             WHERE p.cycle_id=c.id),0) AS paid
            FROM subscription_cycles c
        ), latest AS (
            SELECT contract_id,MAX(end_date) AS ends FROM subscription_cycles GROUP BY contract_id
        )
        SELECT
          (SELECT COUNT(*) FROM subscription_contracts WHERE status='active'),
          (SELECT COUNT(*) FROM subscription_contracts WHERE status='pending'),
          (SELECT COUNT(*) FROM subscription_contracts WHERE status='paused'),
          (SELECT COUNT(*) FROM latest l JOIN subscription_contracts c ON c.id=l.contract_id
           WHERE c.status='active' AND l.ends BETWEEN %s AND %s),
          (SELECT COUNT(*) FROM latest l JOIN subscription_contracts c ON c.id=l.contract_id
           WHERE c.status='active' AND l.ends < %s),
          (SELECT COALESCE(SUM(due_halalas),0) FROM balances),
          (SELECT COALESCE(SUM(paid),0) FROM balances),
          (SELECT COALESCE(SUM(due_halalas-paid),0) FROM balances),
          (SELECT COUNT(DISTINCT contract_id) FROM balances WHERE due_halalas>paid),
          (SELECT COUNT(*) FROM subscription_deliveries WHERE delivery_date=%s
           AND status IN ('scheduled','preparing','delivering'))
        """, (today.isoformat(), (today+timedelta(days=7)).isoformat(),
              today.isoformat(), today.isoformat())).fetchone()
    keys = ("active", "pending", "paused", "renewal_due", "renewal_overdue",
            "due_halalas", "collected_halalas", "remaining_halalas",
            "contracts_with_balance", "open_deliveries_today")
    return {"as_of": today.isoformat(), **dict(zip(keys, map(int, row)))}
