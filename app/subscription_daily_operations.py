"""Read-only owner work queue from persisted delivery snapshots.

Includes overdue open deliveries and the selected Saudi calendar date. No
customer details, catalog lookups, inventory writes or payment implications.
"""
from collections import Counter
from datetime import date, datetime
import json
from zoneinfo import ZoneInfo

from .subscription_admin_read import _identifier

_MAX_DELIVERIES = 1000
_OPEN = ("scheduled", "preparing", "delivering")


def _text(value, max_length):
    if (not isinstance(value, str) or not value.strip() or len(value) > max_length
            or any(ord(ch) < 32 or 127 <= ord(ch) <= 159 for ch in value)):
        raise ValueError("Invalid stored preparation label")
    return value


def _menu(raw):
    """Require the resolved offer shape; never infer legacy or missing values."""
    if not isinstance(raw, str) or len(raw) > 200_000:
        raise ValueError("Invalid stored menu")
    lines = json.loads(raw)
    if not isinstance(lines, list) or not 1 <= len(lines) <= 48:
        raise ValueError("Invalid stored menu")
    seen = set()
    result = []
    for line in lines:
        if not isinstance(line, dict) or set(line) != {
            "product_id", "variant_id", "modifier_id", "quantity",
            "name", "variant_name", "weight", "unit", "modifiers",
        }:
            raise ValueError("Incomplete preparation snapshot")
        product = _text(line["product_id"], 40)
        variant = _identifier(line["variant_id"])
        modifier = line["modifier_id"]
        if modifier != "":
            _identifier(modifier)
        identity = (product, variant, modifier)
        if identity in seen:
            raise ValueError("Duplicate preparation selection")
        seen.add(identity)
        quantity, weight = line["quantity"], line["weight"]
        if (type(quantity) is not int or not 1 <= quantity <= 30
                or type(weight) is not int or not 1 <= weight <= 50000):
            raise ValueError("Invalid preparation quantity")
        mods = line["modifiers"]
        if not isinstance(mods, list) or len(mods) != bool(modifier):
            raise ValueError("Invalid preparation choices")
        # Different historical labels, packages and weights remain distinct.
        key = (*identity, _text(line["name"], 200),
               _text(line["variant_name"], 200), weight,
               _text(line["unit"], 40), tuple(_text(m, 200) for m in mods))
        result.append((key, quantity))
    return result


def daily_subscription_operations(cursor, *, day=None):
    day = day if day is not None else datetime.now(ZoneInfo("Asia/Riyadh")).date()
    if type(day) is not date:
        raise ValueError("Invalid operational date")
    selected = day.isoformat()
    rows = cursor.execute(
        """SELECT d.id,cy.id,c.id,d.delivery_date,d.status,c.status,
                  CASE WHEN d.status IN ('scheduled','preparing') THEN d.contents_json ELSE NULL END
           FROM subscription_deliveries d
           JOIN subscription_cycles cy ON cy.id=d.cycle_id
           JOIN subscription_contracts c ON c.id=cy.contract_id
           WHERE d.delivery_date<=%s AND d.status IN ('scheduled','preparing','delivering')
           ORDER BY d.delivery_date,d.id LIMIT %s""",
        (selected, _MAX_DELIVERIES + 1)).fetchall()
    if len(rows) > _MAX_DELIVERIES:
        # Never silently report only a partial kitchen workload.
        raise ValueError("Daily work queue exceeds safe report size")
    deliveries, needs, counts = [], Counter(), Counter()
    unresolved = 0
    for did, cyid, cid, delivery_day, state, contract_state, raw in rows:
        for ident in (did, cyid, cid):
            _identifier(ident)
        if date.fromisoformat(delivery_day).isoformat() != delivery_day or state not in _OPEN:
            raise ValueError("Invalid stored delivery")
        review = contract_state != "active"
        if not review and state != "delivering":
            try:
                menu = _menu(raw)
            except (ValueError, TypeError):
                review = True
            else:
                for key, quantity in menu:
                    needs[key] += quantity
        unresolved += int(review)
        counts[state] += 1
        deliveries.append({"id": did, "cycle_id": cyid, "contract_id": cid,
                           "date": delivery_day, "status": state,
                           "overdue": delivery_day < selected, "requires_review": review})
    preparation = []
    if not unresolved:
        for (product, variant, modifier, name, variant_name, weight, unit, mods), quantity in sorted(needs.items()):
            preparation.append({
                "product_id": product, "variant_id": variant, "modifier_id": modifier,
                "name": name, "variant_name": variant_name, "weight": weight,
                "unit": unit, "modifiers": list(mods), "quantity": quantity,
                "total_weight": quantity * weight,
            })
    return {"date": selected, "counts": {state: counts[state] for state in _OPEN},
            "overdue": sum(item["overdue"] for item in deliveries),
            "requires_review": unresolved, "preparation_complete": unresolved == 0,
            "deliveries": deliveries, "preparation": preparation}
