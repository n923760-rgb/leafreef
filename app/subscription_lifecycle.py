"""Fail-closed lifecycle rules. No persistence, network, or payment side effects."""
from dataclasses import dataclass
from datetime import date
from .subscription_agreements import AgreementTerms
from .subscription_cycles import cycle_boundary, validate_deliveries

_TRANSITIONS = {
    "pending": frozenset(("active", "canceled")),
    "active": frozenset(("paused", "canceled", "completed")),
    "paused": frozenset(("active", "canceled")),
    "canceled": frozenset(),
    "completed": frozenset(),
}


def validate_contract_transition(current: str, target: str) -> None:
    """Cancellation and completion are terminal; repeated commands need persisted idempotency."""
    if current not in _TRANSITIONS or target not in _TRANSITIONS[current]:
        raise ValueError("Invalid contract transition")


@dataclass(frozen=True, slots=True)
class CycleSchedule:
    index: int
    start: date
    end: date
    due_halalas: int
    deliveries: tuple[date, ...]


def build_cycle(terms: AgreementTerms, anchor: date, index: int,
                dates: list[date], *, status: str) -> CycleSchedule:
    if status != "active":
        raise ValueError("Only active contracts can schedule cycles")
    return CycleSchedule(
        index, cycle_boundary(anchor, terms.cadence, index),
        cycle_boundary(anchor, terms.cadence, index + 1),
        terms.total_halalas,
        validate_deliveries(anchor, terms.cadence, index, terms.deliveries, dates),
    )


def remaining_balance(due_halalas: int, collected_halalas: int) -> int:
    if (type(due_halalas) is not int or type(collected_halalas) is not int
            or due_halalas <= 0 or not 0 <= collected_halalas <= due_halalas):
        raise ValueError("Invalid cycle balance")
    return due_halalas - collected_halalas


def validate_collection(due_halalas: int, collected_halalas: int,
                        confirmed_amount_halalas: int) -> int:
    """Amount must come from verified collection; caller owns locking and deduplication."""
    remaining = remaining_balance(due_halalas, collected_halalas)
    if type(confirmed_amount_halalas) is not int or not 0 < confirmed_amount_halalas <= remaining:
        raise ValueError("Collection exceeds balance or is invalid")
    return remaining - confirmed_amount_halalas
