"""Subscription completion core: customer link, skip, pause/resume, cancel,
payment gates and inventory/capacity binding.

Two connection shapes meet here, exactly as in the rest of the app:
``cursor`` is the native PostgreSQL tuple cursor used by every subscription
helper (``%s`` placeholders, advisory locks), while ``conn`` is the app
adapter (qmark SQL, dict rows) that owns products/config/orders.  Both wrap
the same underlying transaction; the caller owns authorization, the
transaction boundary and rollback on any exception.  Portable SQLite tests
pass a qmark-translating cursor over the same connection.

Money is integer halalas.  A delivery's allocated value inside its cycle is
``due_halalas // planned_deliveries`` (floor; the remainder stays with the
cycle), and credit is only ever granted up to the amount actually paid for
that cycle.  No automatic recurring charge exists anywhere in this module.
"""
import hashlib
import json
import re
import secrets
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from . import delivery as delivery_schedule
from . import options as product_options
from .subscription_contracts import change_contract_status
from .subscription_snapshots import PlanDraft, decode_agreement

RIYADH = ZoneInfo("Asia/Riyadh")
_ID = re.compile(r"[A-Za-z0-9_-]{1,100}\Z")
_DETAIL_COLUMNS = (
    "contract_id,address_json,city_name,window_start,window_end,payment_method,"
    "transfer_account_json,purchase_fingerprint,paused_from,shift_days,"
    "cancel_effective_date,credit_halalas,invoice_id,invoice_url,"
    "invoice_token_hash,payment_mode"
)


def _identifier(value):
    if not isinstance(value, str) or not _ID.match(value):
        raise ValueError("Invalid subscription identifier")
    return value


def riyadh_today(now=None):
    return (now or datetime.now(timezone.utc)).astimezone(RIYADH).date()


def event(cursor, contract_id, event_type):
    cursor.execute(
        "INSERT INTO subscription_events (id,contract_id,event_type,created) VALUES (%s,%s,%s,%s)",
        (uuid4().hex, contract_id, event_type[:200],
         datetime.now(timezone.utc).isoformat()))


def lock_contract(cursor, contract_id):
    _identifier(contract_id)
    cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                   ("leafreef-subscription-contract:" + contract_id,))


def contract_row(cursor, contract_id):
    row = cursor.execute(
        "SELECT id,customer_id,terms_json,anchor_date,status FROM subscription_contracts WHERE id=%s",
        (contract_id,)).fetchone()
    if row is None:
        raise ValueError("Unknown contract")
    return row


def ensure_details(cursor, contract_id):
    cursor.execute(
        "INSERT INTO subscription_contract_details (contract_id) VALUES (%s) "
        "ON CONFLICT (contract_id) DO NOTHING", (contract_id,))
    return get_details(cursor, contract_id)


def get_details(cursor, contract_id):
    row = cursor.execute(
        f"SELECT {_DETAIL_COLUMNS} FROM subscription_contract_details WHERE contract_id=%s",
        (contract_id,)).fetchone()
    if row is None:
        return None
    return dict(zip(_DETAIL_COLUMNS.split(","), row))


def update_details(cursor, contract_id, **fields):
    allowed = set(_DETAIL_COLUMNS.split(",")) - {"contract_id"}
    if not fields or not set(fields) <= allowed:
        raise ValueError("Invalid contract detail update")
    ensure_details(cursor, contract_id)
    assignments = ",".join(f"{name}=%s" for name in fields)
    cursor.execute(
        f"UPDATE subscription_contract_details SET {assignments} WHERE contract_id=%s",
        (*fields.values(), contract_id))


def shift_days(cursor, contract_id):
    """Cumulative pause shift; zero for legacy contracts without details."""
    try:
        row = cursor.execute(
            "SELECT shift_days FROM subscription_contract_details WHERE contract_id=%s",
            (contract_id,)).fetchone()
    except Exception:
        raise
    return int(row[0]) if row else 0


# --------------------------------------------------------------------------
# Customer link token (only the hash is ever stored)

def token_hash(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def derived_customer_token(secret, contract_id):
    """Deterministic first token so an idempotent purchase replay can return
    the same link; rotation replaces it with a random token."""
    import base64
    import hmac
    digest = hmac.new(secret.encode("utf-8"),
                      ("leafreef-subscription-customer:" + contract_id).encode("utf-8"),
                      hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def issue_token(cursor, contract_id, token):
    cursor.execute(
        "INSERT INTO subscription_customer_tokens (contract_id,token_hash,created,revoked_at) "
        "VALUES (%s,%s,%s,NULL) ON CONFLICT (contract_id) DO UPDATE SET "
        "token_hash=excluded.token_hash,created=excluded.created,revoked_at=NULL",
        (contract_id, token_hash(token), datetime.now(timezone.utc).isoformat()))


def rotate_token(cursor, contract_id):
    lock_contract(cursor, contract_id)
    contract_row(cursor, contract_id)
    token = secrets.token_urlsafe(32)
    issue_token(cursor, contract_id, token)
    event(cursor, contract_id, "customer_token_rotated")
    return token


def revoke_token(cursor, contract_id):
    lock_contract(cursor, contract_id)
    contract_row(cursor, contract_id)
    cursor.execute(
        "UPDATE subscription_customer_tokens SET revoked_at=%s WHERE contract_id=%s "
        "AND revoked_at IS NULL",
        (datetime.now(timezone.utc).isoformat(), contract_id))
    event(cursor, contract_id, "customer_token_revoked")


def contract_for_token(cursor, token):
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{20,128}", token):
        return None
    row = cursor.execute(
        "SELECT contract_id FROM subscription_customer_tokens "
        "WHERE token_hash=%s AND revoked_at IS NULL", (token_hash(token),)).fetchone()
    return row[0] if row else None


def token_matches(cursor, contract_id, token):
    row = cursor.execute(
        "SELECT token_hash FROM subscription_customer_tokens "
        "WHERE contract_id=%s AND revoked_at IS NULL", (contract_id,)).fetchone()
    return bool(row) and secrets.compare_digest(row[0], token_hash(token))


# --------------------------------------------------------------------------
# Payment gates

def cycle_paid(cursor, cycle_id):
    return int(cursor.execute(
        "SELECT COALESCE(SUM(amount_halalas),0) FROM subscription_payments WHERE cycle_id=%s",
        (cycle_id,)).fetchone()[0])


def cycle_balance(cursor, cycle_id):
    row = cursor.execute("SELECT due_halalas FROM subscription_cycles WHERE id=%s",
                         (cycle_id,)).fetchone()
    if row is None:
        raise ValueError("Unknown cycle")
    paid = cycle_paid(cursor, cycle_id)
    return int(row[0]), paid, max(0, int(row[0]) - paid)


def enforce_payment_gate(cursor, contract_id, cycle_id, *, credit_limit_halalas=0,
                         override=False, scope="cycle"):
    """Full payment first, unless the owner's credit limit covers the gap or
    an explicit admin override is recorded as an event (never silently)."""
    if type(credit_limit_halalas) is not int or credit_limit_halalas < 0:
        raise ValueError("Invalid credit limit")
    due, paid, balance = cycle_balance(cursor, cycle_id)
    if balance <= credit_limit_halalas:
        return balance
    if override is True:
        event(cursor, contract_id, f"payment_override:{scope}:{balance}")
        return balance
    raise ValueError("Cycle payment required before this step")


def allocated_value(cursor, cycle_id, terms_deliveries):
    due, paid, _ = cycle_balance(cursor, cycle_id)
    planned = max(1, int(terms_deliveries))
    return min(paid, due) // planned, due // planned


# --------------------------------------------------------------------------
# Capacity and inventory binding

def city_name_for(conn, city_id):
    row = conn.execute("SELECT city FROM zones WHERE id=?", (city_id,)).fetchone()
    return delivery_schedule.normalize_city(row["city"]) if row else ""


def validate_capacity(conn, cfg, city_name, dates, window_start, window_end, *,
                      exclude_contract_id=None, now=None, check_cutoff=True):
    """Check every date against weekday/window/cutoff and the shared
    city/day/window capacity (orders + subscription deliveries) inside the
    caller's transaction."""
    if not dates:
        return
    document = delivery_schedule.parse_document(cfg.get(delivery_schedule.KEY))
    settings, _configured = delivery_schedule.settings_for(document, city_name)
    if not settings["enabled"]:
        raise ValueError("Delivery is paused for this city")
    window = next((w for w in settings["windows"]
                   if w["start"] == window_start and w["end"] == window_end), None)
    if window is None:
        raise ValueError("Delivery window unavailable")
    now = now or datetime.now(timezone.utc)
    first, last = min(dates), max(dates)
    day_booked, window_booked = delivery_schedule.booked_counts(
        conn, city_name, first, last, include_subscriptions=True,
        exclude_contract_id=exclude_contract_id)
    wanted = {}
    for day in dates:
        if day.weekday() not in settings["weekdays"]:
            raise ValueError("No delivery on this weekday for the city")
        if check_cutoff and now.astimezone(RIYADH) >= delivery_schedule.cutoff_datetime(day, settings):
            raise ValueError("Delivery cutoff has passed for this date")
        wanted[day] = wanted.get(day, 0) + 1
    for day, count in wanted.items():
        iso = day.isoformat()
        if day_booked.get(iso, 0) + count > settings["daily_capacity"]:
            raise ValueError("Daily delivery capacity is full")
        if window_booked.get((iso, window_start, window_end), 0) + count > window["capacity"]:
            raise ValueError("Delivery window capacity is full")


def _contents_demand(contents_json):
    lines = json.loads(contents_json)
    if not isinstance(lines, list) or not lines:
        raise ValueError("Delivery contents require review")
    demand = {}
    for line in lines:
        if not isinstance(line, dict):
            raise ValueError("Delivery contents require review")
        key = (line.get("product_id"), line.get("variant_id") or "default",
               line.get("modifier_id") or "")
        quantity = line.get("quantity")
        if not key[0] or type(quantity) is not int or quantity < 1:
            raise ValueError("Delivery contents require review")
        demand[key] = demand.get(key, 0) + quantity
    return demand


def check_inventory_available(conn, contents_json_list):
    """Read-only aggregate check used by quote; reservation is authoritative."""
    demand = {}
    for raw in contents_json_list:
        for key, quantity in _contents_demand(raw).items():
            demand[key] = demand.get(key, 0) + quantity
    for (product_id, variant_id, modifier_id), quantity in demand.items():
        product = conn.execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone()
        if product is None or not product["enabled"] or product["archived"]:
            raise ValueError("A subscription component is unavailable")
        try:
            _cfg, variant, _mods = product_options.resolve(
                product, variant_id, [modifier_id] if modifier_id else [])
        except HTTPException:
            raise ValueError("A subscription component is unavailable") from None
        if variant["stock"] is not None and variant["stock"] < quantity:
            raise ValueError("Subscription components are out of stock")


def reserve_delivery(conn, cursor, delivery_id):
    """Reserve one delivery's components through options.reserve, keyed by
    delivery id in subscription_stock_holds.  Idempotent while held; the
    stock decrement itself is what prevents selling reserved components."""
    held = conn.execute(
        "SELECT 1 FROM subscription_stock_holds WHERE delivery_id=? AND state='held' LIMIT 1",
        (delivery_id,)).fetchone()
    if held:
        return False
    row = cursor.execute(
        "SELECT contents_json,status FROM subscription_deliveries WHERE id=%s",
        (delivery_id,)).fetchone()
    if row is None or row[1] not in ("scheduled", "preparing"):
        raise ValueError("Delivery cannot reserve stock")
    reserved = []
    for (product_id, variant_id, modifier_id), quantity in _contents_demand(row[0]).items():
        product = conn.execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone()
        if product is None or not product["enabled"] or product["archived"]:
            raise ValueError("A subscription component is unavailable")
        line = SimpleNamespace(variant_id=variant_id,
                               modifier_ids=[modifier_id] if modifier_id else [],
                               quantity=quantity, expected_unit_halalas=None)
        try:
            reserved.append(product_options.reserve(conn, product, line))
        except HTTPException:
            raise ValueError("Subscription components are out of stock") from None
    for line in reserved:
        if line["stock_tracked"]:
            conn.execute(
                "INSERT INTO subscription_stock_holds "
                "(delivery_id,product_id,variant_id,quantity,state) VALUES (?,?,?,?, 'held') "
                "ON CONFLICT (delivery_id,product_id,variant_id) DO UPDATE SET "
                "quantity=subscription_stock_holds.quantity+excluded.quantity,state='held'",
                (delivery_id, line["id"], line["variant_id"], line["quantity"]))
    return True


def release_delivery(conn, delivery_id, *, restore=True):
    """Release (restore stock) or consume one delivery's holds."""
    holds = conn.execute(
        "SELECT * FROM subscription_stock_holds WHERE delivery_id=? AND state='held'",
        (delivery_id,)).fetchall()
    for hold in holds:
        if restore:
            product = conn.execute("SELECT * FROM products WHERE id=?",
                                   (hold["product_id"],)).fetchone()
            if product is not None:
                cfg = product_options.read_options(product)
                if hold["variant_id"] == "default":
                    cfg["stock"] = (cfg["stock"] or 0) + hold["quantity"]
                else:
                    variant = next((v for v in cfg["variants"]
                                    if v["id"] == hold["variant_id"]), None)
                    if variant is not None and variant["stock"] is not None:
                        variant["stock"] += hold["quantity"]
                product_options.write_options(conn, hold["product_id"], cfg)
        conn.execute(
            "UPDATE subscription_stock_holds SET state=? WHERE delivery_id=? "
            "AND product_id=? AND variant_id=?",
            ("released" if restore else "consumed", delivery_id,
             hold["product_id"], hold["variant_id"]))
    return len(holds)


def reserve_cycle(conn, cursor, cycle_id):
    rows = cursor.execute(
        "SELECT id FROM subscription_deliveries WHERE cycle_id=%s AND status='scheduled' "
        "ORDER BY delivery_date", (cycle_id,)).fetchall()
    for (delivery_id,) in rows:
        reserve_delivery(conn, cursor, delivery_id)


def ensure_delivery_details(cursor, cycle_id, city_name, window_start, window_end):
    rows = cursor.execute(
        "SELECT id FROM subscription_deliveries WHERE cycle_id=%s", (cycle_id,)).fetchall()
    for (delivery_id,) in rows:
        cursor.execute(
            "INSERT INTO subscription_delivery_details "
            "(delivery_id,city_name,window_start,window_end) VALUES (%s,%s,%s,%s) "
            "ON CONFLICT (delivery_id) DO NOTHING",
            (delivery_id, city_name, window_start, window_end))


def prepare_cycle_binding(conn, cursor, contract_id, cycle_id, cfg, *,
                          city_id=None, now=None):
    """Capacity-check then reserve a cycle's scheduled deliveries.

    Own deliveries are excluded from the capacity count (they already hold
    their slots since purchase/renewal), so this re-checks that other
    orders/subscriptions have not taken the capacity in the meantime.
    """
    details = ensure_details(cursor, contract_id)
    city_name = details["city_name"]
    window_start, window_end = details["window_start"], details["window_end"]
    if not city_name and city_id:
        city_name = city_name_for(conn, city_id)
    if not window_start:
        document = delivery_schedule.parse_document(cfg.get(delivery_schedule.KEY))
        settings, _ = delivery_schedule.settings_for(document, city_name)
        window_start = settings["windows"][0]["start"]
        window_end = settings["windows"][0]["end"]
        update_details(cursor, contract_id, city_name=city_name,
                       window_start=window_start, window_end=window_end)
    ensure_delivery_details(cursor, cycle_id, city_name, window_start, window_end)
    rows = cursor.execute(
        "SELECT delivery_date FROM subscription_deliveries WHERE cycle_id=%s "
        "AND status='scheduled' ORDER BY delivery_date", (cycle_id,)).fetchall()
    dates = [date.fromisoformat(row[0]) for row in rows]
    if dates and city_name:
        validate_capacity(conn, cfg, city_name, dates, window_start, window_end,
                          exclude_contract_id=contract_id, now=now, check_cutoff=False)
    reserve_cycle(conn, cursor, cycle_id)


# --------------------------------------------------------------------------
# Skip / pause / resume / cancel

def _terms(cursor, contract_id):
    row = contract_row(cursor, contract_id)
    draft = decode_agreement(row[2])
    terms = draft.terms if isinstance(draft, PlanDraft) else draft
    return row, draft, terms


def _delivery_row(cursor, contract_id, delivery_id):
    _identifier(delivery_id)
    row = cursor.execute(
        """SELECT d.id,d.cycle_id,d.delivery_date,d.contents_json,d.address_json,d.status,
                  cy.cycle_index,cy.start_date,cy.end_date,cy.due_halalas
           FROM subscription_deliveries d
           JOIN subscription_cycles cy ON cy.id=d.cycle_id
           WHERE cy.contract_id=%s AND d.id=%s""",
        (contract_id, delivery_id)).fetchone()
    if row is None:
        raise ValueError("Unknown delivery")
    return row


def _cutoff_passed(conn, cfg, cursor, contract_id, delivery_id, day, now):
    details = cursor.execute(
        "SELECT city_name FROM subscription_delivery_details WHERE delivery_id=%s",
        (delivery_id,)).fetchone()
    city_name = details[0] if details and details[0] else ensure_details(cursor, contract_id)["city_name"]
    document = delivery_schedule.parse_document(cfg.get(delivery_schedule.KEY))
    settings, _ = delivery_schedule.settings_for(document, city_name)
    return (now or datetime.now(timezone.utc)).astimezone(RIYADH) >= \
        delivery_schedule.cutoff_datetime(day, settings), city_name, settings


def skip_delivery(conn, cursor, contract_id, delivery_id, *, policy, cfg,
                  actor="customer", reason="", now=None):
    """Skip one scheduled delivery under the owner's configured policy.

    ``credit``: status skipped, holds released, allocated paid value added
    to the credit balance.  ``extend``: status skipped and a replacement
    delivery is appended on the next available delivery day (cycle end
    extended, holds transferred).  Skipping after the delivery cutoff or
    once preparation started is refused.
    """
    if policy.skip_policy not in ("credit", "extend"):
        raise ValueError("Skip policy is not configured")
    lock_contract(cursor, contract_id)
    row, _draft, terms = _terms(cursor, contract_id)
    if row[4] not in ("active", "paused"):
        raise ValueError("Only an active subscription can skip a delivery")
    delivery = _delivery_row(cursor, contract_id, delivery_id)
    if delivery[5] != "scheduled":
        raise ValueError("Only a scheduled delivery can be skipped")
    day = date.fromisoformat(delivery[2])
    passed, city_name, settings = _cutoff_passed(
        conn, cfg, cursor, contract_id, delivery_id, day, now)
    if passed:
        raise ValueError("Delivery cutoff has passed; skipping is closed")
    cycle_id = delivery[1]
    credit_value, _full = allocated_value(cursor, cycle_id, terms.deliveries)
    details = ensure_details(cursor, contract_id)
    cursor.execute(
        "UPDATE subscription_deliveries SET status='skipped' WHERE id=%s AND status='scheduled'",
        (delivery_id,))
    cursor.execute(
        "INSERT INTO subscription_delivery_details (delivery_id,city_name,window_start,window_end) "
        "VALUES (%s,%s,%s,%s) ON CONFLICT (delivery_id) DO NOTHING",
        (delivery_id, city_name, details["window_start"], details["window_end"]))
    if policy.skip_policy == "credit":
        release_delivery(conn, delivery_id, restore=True)
        cursor.execute(
            "UPDATE subscription_delivery_details SET skip_reason=%s,credit_halalas=%s "
            "WHERE delivery_id=%s", (str(reason)[:200], credit_value, delivery_id))
        update_details(cursor, contract_id,
                       credit_halalas=int(details["credit_halalas"]) + credit_value)
        event(cursor, contract_id, f"delivery_skipped:{delivery_id}:credit:{credit_value}:{actor}")
        return {"delivery_id": delivery_id, "status": "skipped",
                "policy": "credit", "credit_halalas": credit_value}
    # extend: find the next available delivery day after the cycle's last
    # scheduled/delivered date, within 31 days, with free capacity.
    existing = {r[0] for r in cursor.execute(
        "SELECT delivery_date FROM subscription_deliveries WHERE cycle_id=%s",
        (cycle_id,)).fetchall()}
    last = max(date.fromisoformat(r[0]) for r in cursor.execute(
        "SELECT delivery_date FROM subscription_deliveries WHERE cycle_id=%s "
        "AND status IN ('scheduled','preparing','delivering','delivered')",
        (cycle_id,)).fetchall() or [(delivery[2],)])
    replacement = None
    candidate = last + timedelta(days=1)
    for _ in range(31):
        if candidate.isoformat() not in existing and candidate.weekday() in settings["weekdays"]:
            try:
                validate_capacity(conn, cfg, city_name, [candidate],
                                  details["window_start"], details["window_end"],
                                  exclude_contract_id=contract_id, now=now)
                replacement = candidate
                break
            except ValueError:
                pass
        candidate += timedelta(days=1)
    if replacement is None:
        raise ValueError("No extension day is available; contact the store")
    new_id = uuid4().hex
    cursor.execute(
        "INSERT INTO subscription_deliveries "
        "(id,cycle_id,delivery_date,contents_json,address_json,status) "
        "VALUES (%s,%s,%s,%s,%s,'scheduled')",
        (new_id, cycle_id, replacement.isoformat(), delivery[3], delivery[4]))
    cursor.execute(
        "INSERT INTO subscription_delivery_details (delivery_id,city_name,window_start,window_end) "
        "VALUES (%s,%s,%s,%s)",
        (new_id, city_name, details["window_start"], details["window_end"]))
    cursor.execute(
        "UPDATE subscription_delivery_details SET skip_reason=%s WHERE delivery_id=%s",
        (str(reason)[:200], delivery_id))
    # Transfer any stock hold to the replacement; reserve fresh otherwise
    # only when the cycle is already paid (activation/renewal reserved it).
    conn.execute(
        "UPDATE subscription_stock_holds SET delivery_id=? WHERE delivery_id=? AND state='held'",
        (new_id, delivery_id))
    end = date.fromisoformat(delivery[8])
    if replacement >= end:
        cursor.execute("UPDATE subscription_cycles SET end_date=%s WHERE id=%s",
                       ((replacement + timedelta(days=1)).isoformat(), cycle_id))
    event(cursor, contract_id,
          f"delivery_skipped:{delivery_id}:extend:{replacement.isoformat()}:{actor}")
    return {"delivery_id": delivery_id, "status": "skipped", "policy": "extend",
            "replacement_delivery_id": new_id,
            "replacement_date": replacement.isoformat(), "credit_halalas": 0}


def _open_deliveries(cursor, contract_id):
    return cursor.execute(
        """SELECT d.id,d.cycle_id,d.delivery_date,d.status
           FROM subscription_deliveries d
           JOIN subscription_cycles cy ON cy.id=d.cycle_id
           WHERE cy.contract_id=%s AND d.status IN ('scheduled','preparing','delivering')
           ORDER BY d.delivery_date""", (contract_id,)).fetchall()


def pause_contract(conn, cursor, contract_id, *, mode="postpone", actor="customer", now=None):
    """Pause with open deliveries: explicitly postpone them (resume shifts
    the schedule) or cancel them with allocated credit.  A delivery already
    preparing/delivering blocks the pause."""
    if mode not in ("postpone", "cancel_open"):
        raise ValueError("Invalid pause mode")
    lock_contract(cursor, contract_id)
    row, _draft, terms = _terms(cursor, contract_id)
    if row[4] != "active":
        raise ValueError("Only an active subscription can pause")
    opened = _open_deliveries(cursor, contract_id)
    if any(d[3] in ("preparing", "delivering") for d in opened):
        raise ValueError("A delivery is already being prepared")
    details = ensure_details(cursor, contract_id)
    credit = int(details["credit_halalas"])
    if mode == "cancel_open":
        for delivery_id, cycle_id, _day, _status in opened:
            value, _full = allocated_value(cursor, cycle_id, terms.deliveries)
            release_delivery(conn, delivery_id, restore=True)
            cursor.execute(
                "UPDATE subscription_deliveries SET status='canceled' WHERE id=%s",
                (delivery_id,))
            credit += value
    update_details(cursor, contract_id, paused_from=riyadh_today(now).isoformat(),
                   credit_halalas=credit)
    change_contract_status(cursor, contract_id, "active", "paused")
    event(cursor, contract_id, f"paused:{mode}:{actor}")
    return {"status": "paused", "mode": mode, "credit_halalas": credit,
            "open_deliveries": len(opened)}


def resume_contract(conn, cursor, contract_id, *, cfg, actor="customer", now=None):
    """Resume and shift every still-scheduled delivery (and its cycle end)
    by the pause length, so nothing is lost or duplicated."""
    lock_contract(cursor, contract_id)
    row = contract_row(cursor, contract_id)
    if row[4] != "paused":
        raise ValueError("Only a paused subscription can resume")
    details = ensure_details(cursor, contract_id)
    today = riyadh_today(now)
    if details["cancel_effective_date"] and \
            date.fromisoformat(details["cancel_effective_date"]) <= today:
        raise ValueError("Cancellation is already effective")
    paused_from = date.fromisoformat(details["paused_from"]) if details["paused_from"] else today
    shift = max(0, (today - paused_from).days)
    opened = [d for d in _open_deliveries(cursor, contract_id) if d[3] == "scheduled"]
    if shift and opened and details["city_name"] and details["window_start"]:
        shifted = [date.fromisoformat(d[2]) + timedelta(days=shift) for d in opened]
        validate_capacity(conn, cfg, details["city_name"], shifted,
                          details["window_start"], details["window_end"],
                          exclude_contract_id=contract_id, now=now, check_cutoff=False)
    if shift:
        # Two-phase date move avoids UNIQUE(cycle_id, delivery_date) clashes
        # with delivered/skipped rows that stay put.
        for delivery_id, _cycle, day, _status in opened:
            temp = date.fromisoformat(day) + timedelta(days=shift + 3650)
            cursor.execute("UPDATE subscription_deliveries SET delivery_date=%s WHERE id=%s",
                           (temp.isoformat(), delivery_id))
        for delivery_id, _cycle, day, _status in opened:
            final = date.fromisoformat(day) + timedelta(days=shift)
            cursor.execute("UPDATE subscription_deliveries SET delivery_date=%s WHERE id=%s",
                           (final.isoformat(), delivery_id))
        cycle_ids = {d[1] for d in opened}
        for cycle_id in cycle_ids:
            cyc = cursor.execute(
                "SELECT start_date,end_date FROM subscription_cycles WHERE id=%s",
                (cycle_id,)).fetchone()
            start = date.fromisoformat(cyc[0])
            end = date.fromisoformat(cyc[1]) + timedelta(days=shift)
            if start >= paused_from:
                start = start + timedelta(days=shift)
            cursor.execute(
                "UPDATE subscription_cycles SET start_date=%s,end_date=%s WHERE id=%s",
                (start.isoformat(), end.isoformat(), cycle_id))
    update_details(cursor, contract_id, paused_from=None,
                   shift_days=int(details["shift_days"]) + shift)
    change_contract_status(cursor, contract_id, "paused", "active")
    event(cursor, contract_id, f"resumed:shift:{shift}:{actor}")
    return {"status": "active", "shift_days": shift}


def _unused_credit(cursor, contract_id, terms):
    details = ensure_details(cursor, contract_id)
    existing = int(details["credit_halalas"])
    skip_credit = int(cursor.execute(
        """SELECT COALESCE(SUM(x.credit_halalas),0) FROM subscription_delivery_details x
           JOIN subscription_deliveries d ON d.id=x.delivery_id
           JOIN subscription_cycles cy ON cy.id=d.cycle_id
           WHERE cy.contract_id=%s""", (contract_id,)).fetchone()[0])
    refundable = 0
    cycles = cursor.execute(
        "SELECT id,due_halalas FROM subscription_cycles WHERE contract_id=%s",
        (contract_id,)).fetchall()
    for cycle_id, due in cycles:
        paid = min(cycle_paid(cursor, cycle_id), int(due))
        consumed_count = int(cursor.execute(
            "SELECT COUNT(*) FROM subscription_deliveries WHERE cycle_id=%s "
            "AND status IN ('delivered','skipped')", (cycle_id,)).fetchone()[0])
        per = int(due) // max(1, terms.deliveries)
        refundable += max(0, paid - per * consumed_count)
    return max(0, existing + refundable - skip_credit)


def _finalize_cancel(conn, cursor, contract_id, actor):
    row, _draft, terms = _terms(cursor, contract_id)
    opened = _open_deliveries(cursor, contract_id)
    if any(d[3] in ("preparing", "delivering") for d in opened):
        raise ValueError("A delivery is already being prepared")
    for delivery_id, _cycle, _day, _status in opened:
        release_delivery(conn, delivery_id, restore=True)
        cursor.execute("UPDATE subscription_deliveries SET status='canceled' WHERE id=%s",
                       (delivery_id,))
    credit = _unused_credit(cursor, contract_id, terms)
    update_details(cursor, contract_id, credit_halalas=credit, paused_from=None)
    change_contract_status(cursor, contract_id, row[4], "canceled")
    event(cursor, contract_id, f"canceled:credit:{credit}:{actor}")
    return {"status": "canceled", "credit_halalas": credit, "effective_date": None}


def cancel_contract(conn, cursor, contract_id, *, actor="customer",
                    immediate=False, now=None):
    """Customer cancellation takes effect at the end of the latest paid
    cycle (deliveries beyond it are canceled and credited now); admin
    cancellation is immediate.  Unused paid value is documented as credit."""
    lock_contract(cursor, contract_id)
    row = contract_row(cursor, contract_id)
    if row[4] in ("canceled", "completed"):
        raise ValueError("Contract is already closed")
    today = riyadh_today(now)
    details = ensure_details(cursor, contract_id)
    if details["cancel_effective_date"] and not immediate:
        return {"status": row[4], "credit_halalas": int(details["credit_halalas"]),
                "effective_date": details["cancel_effective_date"]}
    if immediate or row[4] == "pending":
        return _finalize_cancel(conn, cursor, contract_id, actor)
    # Latest cycle paid in full determines the effective date.
    cycles = cursor.execute(
        "SELECT id,end_date,due_halalas FROM subscription_cycles WHERE contract_id=%s "
        "ORDER BY cycle_index DESC", (contract_id,)).fetchall()
    effective = None
    for cycle_id, end_date, due in cycles:
        if cycle_paid(cursor, cycle_id) >= int(due):
            effective = date.fromisoformat(end_date)
            break
    if effective is None or effective <= today:
        return _finalize_cancel(conn, cursor, contract_id, actor)
    _row, _draft, terms = _terms(cursor, contract_id)
    credit = int(details["credit_halalas"])
    for delivery_id, cycle_id, day, status in _open_deliveries(cursor, contract_id):
        if date.fromisoformat(day) >= effective:
            if status in ("preparing", "delivering"):
                raise ValueError("A delivery is already being prepared")
            value, _full = allocated_value(cursor, cycle_id, terms.deliveries)
            release_delivery(conn, delivery_id, restore=True)
            cursor.execute(
                "UPDATE subscription_deliveries SET status='canceled' WHERE id=%s",
                (delivery_id,))
            credit += value
    update_details(cursor, contract_id, cancel_effective_date=effective.isoformat(),
                   credit_halalas=credit)
    event(cursor, contract_id, f"cancel_scheduled:{effective.isoformat()}:{actor}")
    return {"status": row[4], "credit_halalas": credit,
            "effective_date": effective.isoformat()}


def finalize_due_cancellation(conn, cursor, contract_id, *, now=None):
    details = get_details(cursor, contract_id)
    if not details or not details["cancel_effective_date"]:
        return False
    if date.fromisoformat(details["cancel_effective_date"]) > riyadh_today(now):
        return False
    row = contract_row(cursor, contract_id)
    if row[4] in ("canceled", "completed"):
        return False
    lock_contract(cursor, contract_id)
    _finalize_cancel(conn, cursor, contract_id, "system")
    return True


def activate_paid_contract(conn, cursor, contract_id, *, cfg, now=None):
    """Activate a pending purchased contract once cycle 0 is fully paid:
    capacity re-check + inventory reservation + status, one transaction."""
    lock_contract(cursor, contract_id)
    row = contract_row(cursor, contract_id)
    if row[4] == "active":
        return {"status": "active", "already": True}
    if row[4] != "pending":
        raise ValueError("Contract is not pending")
    cycle = cursor.execute(
        "SELECT id FROM subscription_cycles WHERE contract_id=%s AND cycle_index=0",
        (contract_id,)).fetchone()
    if cycle is None:
        raise ValueError("No first cycle to activate")
    enforce_payment_gate(cursor, contract_id, cycle[0], scope="activation")
    details = ensure_details(cursor, contract_id)
    prepare_cycle_binding(conn, cursor, contract_id, cycle[0], cfg, now=now)
    change_contract_status(cursor, contract_id, "pending", "active")
    event(cursor, contract_id, "activated_after_payment")
    return {"status": "active", "cycle_id": cycle[0]}


# --------------------------------------------------------------------------
# Customer view (scoped to exactly one contract; no phone/address leak)

def customer_view(cursor, contract_id, *, policy=None):
    row, _draft, terms = _terms(cursor, contract_id)
    details = ensure_details(cursor, contract_id)
    cycles = []
    for cycle_id, index, start, end, due in cursor.execute(
            "SELECT id,cycle_index,start_date,end_date,due_halalas FROM subscription_cycles "
            "WHERE contract_id=%s ORDER BY cycle_index", (contract_id,)).fetchall():
        paid = cycle_paid(cursor, cycle_id)
        deliveries = []
        for d in cursor.execute(
                """SELECT d.id,d.delivery_date,d.status,d.contents_json,
                          COALESCE(x.window_start,''),COALESCE(x.window_end,'')
                   FROM subscription_deliveries d
                   LEFT JOIN subscription_delivery_details x ON x.delivery_id=d.id
                   WHERE d.cycle_id=%s ORDER BY d.delivery_date""",
                (cycle_id,)).fetchall():
            try:
                contents = [{"name": line.get("name", ""), "quantity": line.get("quantity")}
                            for line in json.loads(d[3]) if isinstance(line, dict)]
            except (ValueError, TypeError):
                contents = []
            deliveries.append({"id": d[0], "date": d[1], "status": d[2],
                               "window_start": d[4], "window_end": d[5],
                               "contents": contents})
        cycles.append({"id": cycle_id, "index": index, "start_date": start,
                       "end_date": end, "due_halalas": int(due),
                       "paid_halalas": paid,
                       "balance_halalas": max(0, int(due) - paid),
                       "deliveries": deliveries})
    return {
        "contract_id": contract_id, "status": row[4],
        "plan_name": terms.plan_name, "cadence": terms.cadence,
        "deliveries_per_cycle": terms.deliveries,
        "city_name": details["city_name"],
        "credit_halalas": int(details["credit_halalas"]),
        "cancel_effective_date": details["cancel_effective_date"],
        "payment_method": details["payment_method"],
        "terms_text": policy.terms_text if policy else "",
        "skip_policy": policy.skip_policy if policy else "",
        "cycles": cycles,
    }
