"""Resolve owner-managed inquiry plans into server-priced contract drafts.

No write, checkout, reservation, or activation occurs here. Callers must read
eligible products and active city rows in the same trusted transaction, and
obtain explicit agreement to the resulting price before creating a contract.
"""
from dataclasses import dataclass
import json
from . import subscriptions
from .subscription_agreements import AgreementTerms


@dataclass(frozen=True, slots=True)
class PlanDraft:
    revision: str
    terms: AgreementTerms
    city_id: str
    # Immutable, separately resolved snapshot for each delivery.
    delivery_snapshots: tuple[str, ...]


def prepare_plan_draft(conn, plan_id: str, revision: str, city_id: str,
                       products: list[dict], cities: list[dict],
                       selected: tuple[tuple[str, str, str], ...] = ()) -> PlanDraft:
    """Use existing admin offers, not a second plan editor or client prices."""
    doc = subscriptions.read(conn)
    if doc["revision"] != revision:
        raise ValueError("Plan revision changed")
    offers = doc["offers"]
    plan = next((p for p in offers["plans"] if p["id"] == plan_id and p["enabled"]), None)
    if not offers["enabled"] or plan is None:
        raise ValueError("Plan unavailable")
    city = next((c for c in cities if c["id"] == city_id and c["enabled"] == 1
                 and c["district"] == ""), None)
    if city is None or (plan["city_ids"] and city_id not in plan["city_ids"]):
        raise ValueError("City unavailable for plan")
    terms = AgreementTerms(
        plan["id"], plan["name"], plan["cadence"], plan["deliveries"],
        plan["price_halalas"], plan["delivery_included"],
        0 if plan["delivery_included"] else city["fee_halalas"],
    )
    def line_key(line):
        return line["product_id"], line["variant_id"], line["modifier_id"]
    selection = plan["selection"]
    choices = {line_key(line): line for line in selection["choices"]} if selection else {}
    if (type(selected) is not tuple
            or any(type(k) is not tuple or len(k) != 3 or
                   any(type(part) is not str for part in k) for k in selected)
            or len(selected) != (selection["pick_count"] if selection else 0)
            or len(set(selected)) != len(selected)
            or any(key not in choices for key in selected)):
        raise ValueError("Invalid plan selections")
    eligible = {p["id"]: p for p in products}
    common = [*plan["contents"], *(choices[k] for k in sorted(selected))]
    menus = plan["delivery_menus"] or [[] for _ in range(terms.deliveries)]
    snapshots = []
    for menu in menus:
        lines = [*common, *menu]
        if not lines:
            raise ValueError("Plan has empty delivery")
        resolved = [{**line, **subscriptions.resolve_line(line, eligible)} for line in lines]
        snapshots.append(json.dumps(resolved, ensure_ascii=False, sort_keys=True, allow_nan=False))
    return PlanDraft(revision, terms, city_id, tuple(snapshots))
