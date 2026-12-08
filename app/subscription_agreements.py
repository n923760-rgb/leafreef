"""Immutable commercial terms for a subscription agreement, without persistence."""
from dataclasses import dataclass
from typing import Literal
import re


def recurring_delivery_limit(cadence: Literal["weekly", "monthly"]) -> int:
    """Maximum daily deliveries that fit every cycle, including February."""
    if cadence == "weekly":
        return 7
    if cadence == "monthly":
        return 28
    raise ValueError("Invalid cadence")


@dataclass(frozen=True, slots=True)
class AgreementTerms:
    plan_id: str
    plan_name: str
    cadence: Literal["weekly", "monthly"]
    deliveries: int
    price_halalas: int
    delivery_included: bool
    delivery_fee_halalas: int

    def __post_init__(self):
        if not isinstance(self.plan_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", self.plan_id):
            raise ValueError("Invalid plan ID")
        if not isinstance(self.plan_name, str) or not 2 <= len(self.plan_name.strip()) <= 80:
            raise ValueError("Invalid plan name")
        if self.cadence not in ("weekly", "monthly"):
            raise ValueError("Invalid cadence")
        # Every monthly cycle must be schedulable, including February.
        limit = recurring_delivery_limit(self.cadence)
        if type(self.deliveries) is not int or not 1 <= self.deliveries <= limit:
            raise ValueError("Invalid recurring delivery count")
        if type(self.price_halalas) is not int or not 1 <= self.price_halalas <= 1000000:
            raise ValueError("Invalid plan price")
        if type(self.delivery_included) is not bool:
            raise ValueError("Invalid delivery inclusion")
        if type(self.delivery_fee_halalas) is not int or not 0 <= self.delivery_fee_halalas <= 1000000:
            raise ValueError("Invalid delivery fee")
        if self.delivery_included and self.delivery_fee_halalas:
            raise ValueError("Included delivery cannot carry an extra fee")

    @property
    def total_halalas(self):
        return self.price_halalas + self.deliveries * self.delivery_fee_halalas

