"""Read-only subscription management projections; not an HTTP authorization boundary.

Use a trusted PostgreSQL connection with the application schema selected and
tuple rows. No schema installation, state transition, payment or PII logging.
"""
import re
from unicodedata import category
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from .subscription_lifecycle import remaining_balance
from .subscription_snapshots import PlanDraft, decode_agreement

_STATUSES = frozenset(("pending", "active", "paused", "canceled", "completed"))


def _identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", value):
        raise ValueError("Invalid subscription identifier")
    return value


def _page_limit(limit):
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Invalid page size")
    return limit


def normalize_search(value):
    if (not isinstance(value, str) or len(value) > 100
            or any(category(ch) in ("Cc", "Cs") for ch in value)
            or not value.strip()):
        raise ValueError("Invalid subscription search")
    return value.strip()


def list_contracts(conn, *, status=None, customer_id=None, after=None, limit=25,
                   attention=None, today=None, search=None):
    """Return bounded owner-only summaries using stable keyset pagination.

    Renewal queues order by latest exclusive cycle end then contract ID;
    other views retain ID order. The cursor remains the last contract ID.

    Financial totals include only persisted cycles, regardless of contract
    status. Earliest open delivery includes overdue work; neither field implies
    automatic renewal, forgiveness of debt, or permission to fulfil.
    """
    limit = _page_limit(limit)
    today = today if today is not None else datetime.now(ZoneInfo("Asia/Riyadh")).date()
    if type(today) is not date:
        raise ValueError("Invalid attention date")
    renewal_order = attention in ("renewal_due", "renewal_overdue")
    filters, params = [], []
    if status is not None:
        if not isinstance(status, str) or status not in _STATUSES:
            raise ValueError("Invalid contract status")
        filters.append("c.status=%s")
        params.append(status)
    for column, value in (("c.customer_id", customer_id), ("c.id", after)):
        if value is not None:
            if column == "c.id" and renewal_order:
                filters.append("(l.ends,c.id)>(SELECT ends,contract_id FROM latest WHERE contract_id=%s)")
            else:
                filters.append(column + (">%s" if column == "c.id" else "=%s"))
            params.append(_identifier(value))
    if search is not None:
        term = normalize_search(search)
        # Treat SQL wildcards literally, and never interpolate user input.
        literal = term.replace("!", "!!").replace("%", "!%").replace("_", "!_")
        filters.append("(LOWER(u.name) LIKE LOWER(%s) ESCAPE '!' OR c.id=%s)")
        params.extend(("%" + literal + "%", term))
    if attention is not None:
        if not isinstance(attention, str) or attention not in (
                "balance", "renewal_due", "renewal_overdue", "deliveries_today"):
            raise ValueError("Invalid subscription attention filter")
        if attention == "balance":
            filters.append("""EXISTS (
                SELECT 1 FROM subscription_cycles cy WHERE cy.contract_id=c.id
                AND cy.due_halalas>COALESCE((SELECT SUM(p.amount_halalas)
                    FROM subscription_payments p WHERE p.cycle_id=cy.id),0))""")
        else:
            if attention == "deliveries_today":
                filters.append("""EXISTS (
                    SELECT 1 FROM subscription_deliveries d
                    JOIN subscription_cycles cy ON cy.id=d.cycle_id
                    WHERE cy.contract_id=c.id AND d.delivery_date=%s
                    AND d.status IN ('scheduled','preparing','delivering'))""")
                params.append(today.isoformat())
            else:
                filters.append("c.status='active'")
                latest = "l.ends"
                if attention == "renewal_due":
                    filters.append(latest + " BETWEEN %s AND %s")
                    params.extend((today.isoformat(), (today + timedelta(days=7)).isoformat()))
                else:
                    filters.append(latest + " < %s")
                    params.append(today.isoformat())
    where = "WHERE " + " AND ".join(filters) if filters else ""
    params.append(limit + 1)
    order = "l.ends,c.id" if renewal_order else "c.id"
    final_order = "s.latest_end,s.id" if renewal_order else "s.id"
    rows = conn.execute(
        f"""WITH latest AS (
            SELECT contract_id,MAX(end_date) AS ends FROM subscription_cycles GROUP BY contract_id
        ), selected AS (
            SELECT c.id,c.customer_id,c.status,c.terms_json,c.anchor_date,u.name,l.ends AS latest_end
            FROM subscription_contracts c JOIN subscription_customers u ON u.id=c.customer_id
            LEFT JOIN latest l ON l.contract_id=c.id
            {where} ORDER BY {order} LIMIT %s
        ), balances AS (
            SELECT cy.id,cy.contract_id,cy.due_halalas,
                COALESCE((SELECT SUM(p.amount_halalas) FROM subscription_payments p
                          WHERE p.cycle_id=cy.id),0) AS collected
            FROM subscription_cycles cy JOIN selected s ON s.id=cy.contract_id
        ), totals AS (
            SELECT contract_id,COUNT(*) AS cycles,SUM(due_halalas) AS due,
                SUM(collected) AS collected,
                SUM(CASE WHEN collected>due_halalas THEN 1 ELSE 0 END) AS invalid
            FROM balances GROUP BY contract_id
        )
        SELECT s.id,s.customer_id,s.status,s.terms_json,s.anchor_date,s.name,
               COALESCE(t.cycles,0),COALESCE(t.due,0),COALESCE(t.collected,0),
               COALESCE(t.invalid,0),s.latest_end,
               (SELECT MIN(d.delivery_date) FROM subscription_deliveries d
                JOIN subscription_cycles cy ON cy.id=d.cycle_id
                WHERE cy.contract_id=s.id AND d.status IN ('scheduled','preparing','delivering'))
        FROM selected s LEFT JOIN totals t ON t.contract_id=s.id ORDER BY {final_order}""",
        tuple(params)).fetchall()
    items = []
    for cid, uid, state, raw, anchor, name, count, due, paid, invalid, latest_end, earliest in rows[:limit]:
        if invalid or not 0 <= paid <= due:
            raise ValueError("Invalid stored subscription balance")
        agreement = decode_agreement(raw)
        terms = agreement.terms if isinstance(agreement, PlanDraft) else agreement
        days = None
        renewal_state = "inactive"
        if latest_end is not None:
            end = date.fromisoformat(latest_end)
            if end.isoformat() != latest_end:
                raise ValueError("Invalid stored cycle end date")
        if state == "active":
            if latest_end is None:
                renewal_state = "unscheduled"
            else:
                days = (end - today).days
                renewal_state = "overdue" if days < 0 else "due" if days <= 7 else "upcoming"
        items.append({
            "id": cid, "customer_id": uid, "customer_name": name, "status": state,
            "plan_name": terms.plan_name, "plan_id": terms.plan_id,
            "cadence": terms.cadence, "anchor_date": anchor,
            "agreed_cycle_halalas": terms.total_halalas,
            "cycle_count": count, "scheduled_due_halalas": int(due),
            "collected_halalas": int(paid), "remaining_halalas": int(due - paid),
            "earliest_open_delivery": earliest,
            "latest_cycle_end": latest_end,
            "renewal_state": renewal_state, "renewal_days": days,
        })
    return {"items": items, "next_after": items[-1]["id"] if len(rows) > limit else None}


def list_contract_cycles(conn, contract_id, *, after_index=None, limit=25, payment_state=None):
    """One contract's persisted financial periods; no payment instrument data."""
    _identifier(contract_id)
    limit = _page_limit(limit)
    if after_index is not None and (type(after_index) is not int or after_index < 0):
        raise ValueError("Invalid cycle cursor")
    states = {
        "outstanding": "paid<due_halalas",
        "unpaid": "paid=0",
        "partial": "paid>0 AND paid<due_halalas",
        "paid": "paid=due_halalas",
    }
    where = ""
    if payment_state is not None:
        if not isinstance(payment_state, str) or payment_state not in states:
            raise ValueError("Invalid cycle payment state")
        # Never mask an inconsistent stored balance behind a financial filter.
        where = "WHERE (" + states[payment_state] + ") OR paid>due_halalas OR paid<0 OR due_halalas<=0"
    rows = conn.execute(
        f"""WITH balances AS (
            SELECT cy.id,cy.cycle_index,cy.start_date,cy.end_date,cy.due_halalas,
                   COALESCE((SELECT SUM(p.amount_halalas) FROM subscription_payments p
                             WHERE p.cycle_id=cy.id),0) AS paid
            FROM subscription_cycles cy WHERE cy.contract_id=%s AND cy.cycle_index>%s
        ), selected AS (
            SELECT * FROM balances {where} ORDER BY cycle_index LIMIT %s
        )
        SELECT cy.id,cy.cycle_index,cy.start_date,cy.end_date,cy.due_halalas,cy.paid,
               (SELECT COUNT(*) FROM subscription_deliveries d WHERE d.cycle_id=cy.id),
               (SELECT COUNT(*) FROM subscription_deliveries d WHERE d.cycle_id=cy.id AND d.status='delivered'),
               (SELECT COUNT(*) FROM subscription_deliveries d WHERE d.cycle_id=cy.id AND d.status='canceled'),
               (SELECT COUNT(*) FROM subscription_deliveries d WHERE d.cycle_id=cy.id AND d.status='skipped'),
               (SELECT COUNT(*) FROM subscription_deliveries d WHERE d.cycle_id=cy.id
                 AND d.status IN ('scheduled','preparing','delivering'))
        FROM selected cy ORDER BY cy.cycle_index""",
        (contract_id, -1 if after_index is None else after_index, limit + 1)).fetchall()
    items = []
    for cid, index, start, end, due, paid, delivery_count, delivered, canceled, skipped, opened in rows[:limit]:
        if not 0 <= delivery_count <= 64 or delivered + canceled + skipped + opened != delivery_count:
            raise ValueError("Invalid stored delivery counts")
        items.append({"id": cid, "index": index, "start_date": start, "end_date": end,
                      "due_halalas": due, "collected_halalas": paid,
                      "remaining_halalas": remaining_balance(due, paid),
                      "delivery_count": delivery_count, "delivered_count": delivered,
                      "canceled_count": canceled, "skipped_count": skipped, "open_count": opened})
    return {"items": items, "next_after": items[-1]["index"] if len(rows) > limit else None}


def list_cycle_deliveries(conn, contract_id, cycle_id):
    """Read delivery dates/states scoped to the owning contract, without addresses."""
    _identifier(contract_id)
    _identifier(cycle_id)
    rows = conn.execute(
        """SELECT d.id,d.delivery_date,d.status FROM subscription_deliveries d
           JOIN subscription_cycles cy ON cy.id=d.cycle_id
           WHERE cy.contract_id=%s AND cy.id=%s ORDER BY d.delivery_date LIMIT 65""",
        (contract_id, cycle_id)).fetchall()
    if len(rows) > 64:
        raise ValueError("Invalid stored delivery count")
    return [{"id": cid, "date": day, "status": state} for cid, day, state in rows]

def list_contract_payments(conn, contract_id, *, cycle_id=None, after=None, limit=25):
    """Immutable receipt history scoped to one contract (or one of its cycles).

    Cursor is a payment ID from the same scope. Created and ID form the stable
    descending order, including payments recorded at the same instant.
    No payment request IDs, customer data, or write privileges are needed.
    """
    _identifier(contract_id)
    limit = _page_limit(limit)
    filters, params = ["cy.contract_id=%s"], [contract_id]
    if cycle_id is not None:
        filters.append("cy.id=%s")
        params.append(_identifier(cycle_id))
    cursor_filter = ""
    if after is not None:
        cursor_filter = "WHERE (created,id) < (SELECT created,id FROM scoped WHERE id=%s)"
        params.append(_identifier(after))
    params.append(limit + 1)
    rows = conn.execute(
        f"""WITH scoped AS (
            SELECT p.id,p.amount_halalas,p.created,cy.cycle_index,cy.start_date,cy.end_date
            FROM subscription_payments p JOIN subscription_cycles cy ON cy.id=p.cycle_id
            WHERE {" AND ".join(filters)}
        )
        SELECT id,amount_halalas,created,cycle_index,start_date,end_date FROM scoped
        {cursor_filter} ORDER BY created DESC,id DESC LIMIT %s""",
        tuple(params)).fetchall()
    items = []
    for pid, amount, created, index, start, end in rows[:limit]:
        if type(amount) is not int or amount <= 0 or type(index) is not int or index < 0:
            raise ValueError("Invalid stored receipt")
        items.append({"id": _identifier(pid), "amount_halalas": amount, "created": created,
                      "cycle_index": index, "start_date": start, "end_date": end})
    return {"items": items, "next_after": items[-1]["id"] if len(rows) > limit else None}
