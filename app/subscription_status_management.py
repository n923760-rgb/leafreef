"""Explicit lifecycle management; caller owns authorization and transaction."""
import re
from .subscription_contracts import change_contract_status
from .subscription_lifecycle import validate_contract_transition


def manage_contract_status(conn, contract_id, expected, target, *, confirmed):
    if confirmed is not True or not isinstance(contract_id, str) or not re.fullmatch(
            r"[A-Za-z0-9_-]{1,100}", contract_id):
        raise ValueError("Explicit confirmation required")
    if (expected, target) not in {
        ("pending", "canceled"), ("active", "paused"), ("active", "canceled"),
        ("paused", "active"), ("paused", "canceled"), ("active", "completed"),
    }:
        raise ValueError("Unsupported management transition")
    validate_contract_transition(expected, target)
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                 ("leafreef-subscription-contract:" + contract_id,))
    row = conn.execute("SELECT status FROM subscription_contracts WHERE id=%s",
                       (contract_id,)).fetchone()
    if row is None or row[0] != expected:
        raise ValueError("Contract state changed; refresh before retry")
    if target in ("paused", "canceled", "completed"):
        opened = conn.execute(
            """SELECT 1 FROM subscription_deliveries d
               JOIN subscription_cycles c ON c.id=d.cycle_id
               WHERE c.contract_id=%s AND d.status NOT IN ('delivered','canceled') LIMIT 1""",
            (contract_id,)).fetchone()
        if opened is not None:
            raise ValueError("Resolve open deliveries before changing status")
    change_contract_status(conn, contract_id, expected, target)
    return target
