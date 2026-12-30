"""Explicit renewal of an active agreement; caller owns transaction."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
import re
from .subscription_cycles import cycle_boundary
from .subscription_lifecycle import build_cycle
from .subscription_snapshots import PlanDraft, decode_agreement
from .subscription_scheduling import schedule_cycle


def renewal_terms(conn, contract_id):
    if not isinstance(contract_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", contract_id):
        raise ValueError("Invalid contract")
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                 ("leafreef-subscription-contract:" + contract_id,))
    row = conn.execute("SELECT terms_json,anchor_date,status FROM subscription_contracts WHERE id=%s",
                       (contract_id,)).fetchone()
    if row is None or row[2] != "active":
        raise ValueError("Active contract required")
    draft = decode_agreement(row[0])
    if not isinstance(draft, PlanDraft):
        raise ValueError("Agreement requires reconciliation")
    latest = conn.execute(
        "SELECT MAX(cycle_index),COUNT(*) FROM subscription_cycles WHERE contract_id=%s",
        (contract_id,)).fetchone()
    if latest[0] is None or latest[1] != latest[0] + 1:
        raise ValueError("Cycle sequence requires reconciliation")
    from .subscription_complete import get_details, shift_days
    details = get_details(conn, contract_id)
    if details and details["cancel_effective_date"]:
        raise ValueError("Cancellation is scheduled; renewal is closed")
    anchor = date.fromisoformat(row[1]) + timedelta(days=shift_days(conn, contract_id))
    return draft, anchor, latest[0]


def renewal_preview(conn, contract_id, *, today=None):
    draft, anchor, latest = renewal_terms(conn, contract_id)
    index = latest + 1
    start = cycle_boundary(anchor, draft.terms.cadence, index)
    today = today if today is not None else datetime.now(ZoneInfo("Asia/Riyadh")).date()
    if start < today:
        raise ValueError("Past cycle requires reconciliation")
    return {"contract_id": contract_id, "index": index, "city_id": draft.city_id,
            "start_date": start.isoformat(),
            "end_date": cycle_boundary(anchor, draft.terms.cadence, index + 1).isoformat(),
            "delivery_count": draft.terms.deliveries, "due_halalas": draft.terms.total_halalas}


def renew_cycle(conn, contract_id, index, dates, address, *, confirmed, today=None,
                require_payment=False, payment_override=False,
                credit_limit_halalas=0, binding=None):
    if confirmed is not True or type(index) is not int or index < 1:
        raise ValueError("Explicit renewal required")
    draft, anchor, latest = renewal_terms(conn, contract_id)
    if index not in (latest, latest + 1):
        raise ValueError("Cycle sequence conflict")
    if not isinstance(address, dict) or set(address) != {"city_id", "address"}:
        raise ValueError("Invalid destination")
    detail = address["address"]
    if (address["city_id"] != draft.city_id or not isinstance(detail, str)
            or not 5 <= len(detail.strip()) <= 500
            or any(ord(c) < 32 or 127 <= ord(c) <= 159 for c in detail)):
        raise ValueError("Invalid destination")
    cycle = build_cycle(draft.terms, anchor, index, dates, status="active")
    today = today if today is not None else datetime.now(ZoneInfo("Asia/Riyadh")).date()
    if index == latest + 1 and cycle.start < today:
        raise ValueError("Past cycle requires reconciliation")
    if require_payment and index == latest + 1:
        # Renewal only after the previous cycle is paid (or within the
        # owner's credit limit, or an explicit recorded admin override).
        previous = conn.execute(
            "SELECT id FROM subscription_cycles WHERE contract_id=%s AND cycle_index=%s",
            (contract_id, latest)).fetchone()
        from .subscription_complete import enforce_payment_gate
        enforce_payment_gate(conn, contract_id, previous[0],
                             credit_limit_halalas=credit_limit_halalas,
                             override=payment_override, scope="renewal")
    cycle_id = schedule_cycle(conn, contract_id, index, dates, None,
                              {"city_id": draft.city_id, "address": detail.strip()})
    if binding is not None:
        binding(conn, cycle_id)
    return cycle_id
