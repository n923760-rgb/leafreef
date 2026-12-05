"""Explicit transactional contract creation. Caller owns authorization and transaction."""
from dataclasses import asdict
from datetime import date, datetime, timezone
import json
import re
from uuid import uuid4

from .subscription_agreements import AgreementTerms
from .subscription_snapshots import PlanDraft


def create_contract(conn, customer_id: str, request_id: str,
                    terms: AgreementTerms | PlanDraft, anchor: date,
                    *, accepted_fingerprint: str | None = None) -> str:
    """Create a pending contract from owner-approved terms, never from browser pricing.

    Requires a READ COMMITTED transaction with a trusted application search path.
    """
    for value in (customer_id, request_id):
        if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", value):
            raise ValueError("Invalid contract identifier")
    if type(anchor) is not date:
        raise ValueError("Invalid agreement")
    if isinstance(terms, PlanDraft):
        if accepted_fingerprint != terms.fingerprint(anchor):
            raise ValueError("Agreement acceptance mismatch")
        snapshot = terms.serialize()
    elif isinstance(terms, AgreementTerms) and accepted_fingerprint is None:
        snapshot = json.dumps(asdict(terms), sort_keys=True, ensure_ascii=False)
    else:
        raise ValueError("Invalid agreement")
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                 ("leafreef-subscription-contract-request:" + request_id,))
    existing = conn.execute(
        "SELECT id, customer_id, terms_json, anchor_date FROM subscription_contracts WHERE request_id=%s",
        (request_id,)).fetchone()
    if existing is not None:
        if tuple(existing[1:]) != (customer_id, snapshot, anchor.isoformat()):
            raise ValueError("Contract request conflict")
        return existing[0]
    if conn.execute("SELECT id FROM subscription_customers WHERE id=%s",
                    (customer_id,)).fetchone() is None:
        raise ValueError("Unknown subscription customer")
    contract_id = uuid4().hex
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        "INSERT INTO subscription_contracts (id,customer_id,request_id,terms_json,anchor_date,status,created) "
        "VALUES (%s,%s,%s,%s,%s,'pending',%s)",
        (contract_id, customer_id, request_id, snapshot, anchor.isoformat(), now))
    conn.execute(
        "INSERT INTO subscription_events (id,contract_id,event_type,created) VALUES (%s,%s,%s,%s)",
        (uuid4().hex, contract_id, "created", now))
    return contract_id


def change_contract_status(conn, contract_id: str, expected: str, target: str) -> None:
    """Serialize lifecycle writers; stale commands fail rather than overwrite status.

    Existing deliveries remain unchanged. Fulfilment and cancellation policy must
    be handled explicitly before exposing this helper through an endpoint.
    """
    from .subscription_lifecycle import validate_contract_transition
    if not isinstance(contract_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", contract_id):
        raise ValueError("Invalid contract identifier")
    validate_contract_transition(expected, target)
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                 ("leafreef-subscription-contract:" + contract_id,))
    changed = conn.execute(
        "UPDATE subscription_contracts SET status=%s WHERE id=%s AND status=%s RETURNING id",
        (target, contract_id, expected)).fetchone()
    if changed is None:
        raise ValueError("Contract missing or status changed")
    conn.execute(
        "INSERT INTO subscription_events (id,contract_id,event_type,created) VALUES (%s,%s,%s,%s)",
        (uuid4().hex, contract_id, expected + ":" + target,
         datetime.now(timezone.utc).isoformat()))
