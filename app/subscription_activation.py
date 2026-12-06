"""Owner-approved activation and first-cycle scheduling in one transaction."""
from datetime import date, datetime
from zoneinfo import ZoneInfo
import re

from .subscription_contracts import change_contract_status
from .subscription_scheduling import schedule_cycle
from .subscription_snapshots import PlanDraft, decode_agreement
from .subscription_lifecycle import build_cycle


def activate_first_cycle(conn, contract_id: str, dates: list[date],
                         address: dict, *, confirmed: bool, today=None) -> str:
    """Caller owns authorization and transaction; exceptions must roll back.
    
    Exact retries are safe while active. No collection or inventory mutation.
    """
    if confirmed is not True or not isinstance(contract_id, str) or not re.fullmatch(
            r"[A-Za-z0-9_-]{1,100}", contract_id):
        raise ValueError("Invalid activation")
    if not isinstance(address, dict) or set(address) != {"city_id", "address"}:
        raise ValueError("Invalid destination")
    detail = address["address"]
    if not isinstance(detail, str) or not 5 <= len(detail.strip()) <= 500 or any(
            ord(c) < 32 or 127 <= ord(c) <= 159 for c in detail):
        raise ValueError("Invalid destination")
    address = {"city_id": address["city_id"], "address": detail.strip()}
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                 ("leafreef-subscription-contract:" + contract_id,))
    row = conn.execute(
        "SELECT terms_json,anchor_date,status FROM subscription_contracts WHERE id=%s",
        (contract_id,)).fetchone()
    if row is None or row[2] not in ("pending", "active"):
        raise ValueError("Contract unavailable")
    draft = decode_agreement(row[0])
    if not isinstance(draft, PlanDraft) or address["city_id"] != draft.city_id:
        raise ValueError("Agreement destination mismatch")
    anchor = date.fromisoformat(row[1])
    cycle = build_cycle(draft.terms, anchor, 0, dates, status="active")
    existing = conn.execute(
        "SELECT id FROM subscription_cycles WHERE contract_id=%s AND cycle_index=0",
        (contract_id,)).fetchone()
    if row[2] == "active":
        if existing is None:
            raise ValueError("Active contract requires reconciliation")
    else:
        today = today if today is not None else datetime.now(ZoneInfo("Asia/Riyadh")).date()
        if existing is not None or anchor < today or cycle.deliveries[0] < today:
            raise ValueError("Pending agreement requires reconciliation")
        change_contract_status(conn, contract_id, "pending", "active")
    return schedule_cycle(conn, contract_id, 0, dates, None, address)
