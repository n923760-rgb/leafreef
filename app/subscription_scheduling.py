"""Explicit cycle scheduling; caller supplies approved fulfilment snapshots.

Caller owns a READ COMMITTED transaction, authorization and trusted search path.
No automatic renewal, payment or inventory mutation.
"""
from datetime import date, timedelta
import json
import re
from uuid import uuid4
from .subscription_snapshots import PlanDraft, decode_agreement
from .subscription_lifecycle import build_cycle


def schedule_cycle(conn, contract_id: str, index: int, dates: list[date],
                   contents: list | None, address: dict) -> str:
    if not isinstance(contract_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", contract_id):
        raise ValueError("Invalid contract identifier")
    if type(index) is not int or index < 0:
        raise ValueError("Invalid cycle index")
    if not isinstance(address, dict) or not address:
        raise ValueError("Approved fulfilment snapshots required")
    destination = json.dumps(address, sort_keys=True, ensure_ascii=False, allow_nan=False)
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                 ("leafreef-subscription-contract:" + contract_id,))
    row = conn.execute(
        "SELECT terms_json,anchor_date,status FROM subscription_contracts WHERE id=%s",
        (contract_id,)).fetchone()
    if row is None:
        raise ValueError("Unknown contract")
    agreement = decode_agreement(row[0])
    if isinstance(agreement, PlanDraft):
        if contents is not None or address.get("city_id") != agreement.city_id:
            raise ValueError("Use agreed delivery snapshots and city")
        terms = agreement.terms
        menus = agreement.delivery_snapshots
    else:
        if not isinstance(contents, list) or not contents:
            raise ValueError("Approved fulfilment snapshots required")
        terms = agreement
        menus = (json.dumps(contents, sort_keys=True, ensure_ascii=False, allow_nan=False),) * terms.deliveries
    # Validate shape/status before the shift lookup so invalid commands
    # fail without extra reads; pause/resume shifts the whole future
    # schedule and new cycle boundaries follow the shifted anchor.
    if row[2] != "active" or len(dates) != terms.deliveries or \
            len(set(dates)) != len(dates) or any(type(d) is not date for d in dates):
        build_cycle(terms, date.fromisoformat(row[1]), index, dates, status=row[2])
        raise ValueError("Invalid cycle schedule")
    from .subscription_complete import shift_days
    anchor = date.fromisoformat(row[1]) + timedelta(days=shift_days(conn, contract_id))
    cycle = build_cycle(terms, anchor, index, dates, status=row[2])
    existing = conn.execute(
        "SELECT id,start_date,end_date,due_halalas FROM subscription_cycles WHERE contract_id=%s AND cycle_index=%s",
        (contract_id, index)).fetchone()
    if existing:
        saved = conn.execute(
            "SELECT delivery_date,contents_json,address_json FROM subscription_deliveries WHERE cycle_id=%s AND status NOT IN ('skipped','canceled') ORDER BY delivery_date",
            (existing[0],)).fetchall()
        desired = [(day.isoformat(), items, destination) for day, items in zip(cycle.deliveries, menus)]
        if list(map(tuple, saved)) != desired or tuple(existing[1:]) != (
                cycle.start.isoformat(), cycle.end.isoformat(), cycle.due_halalas):
            raise ValueError("Cycle schedule conflict")
        return existing[0]
    cycle_id = uuid4().hex
    conn.execute(
        "INSERT INTO subscription_cycles (id,contract_id,cycle_index,start_date,end_date,due_halalas) VALUES (%s,%s,%s,%s,%s,%s)",
        (cycle_id, contract_id, index, cycle.start.isoformat(), cycle.end.isoformat(), cycle.due_halalas))
    for day, items in zip(cycle.deliveries, menus):
        conn.execute(
            "INSERT INTO subscription_deliveries (id,cycle_id,delivery_date,contents_json,address_json,status) VALUES (%s,%s,%s,%s,%s,'scheduled')",
            (uuid4().hex, cycle_id, day.isoformat(), items, destination))
    return cycle_id
