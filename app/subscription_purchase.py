"""In-store weekly/monthly subscription purchase.

Public quote is server-priced from the current offers document and signed;
acceptance re-verifies the signature, the offer revision, the owner policy
revision and the quote expiry, so a price/policy change is refused rather
than silently charged.  Acceptance creates a pending contract plus its
first cycle and deliveries (holding delivery capacity), a hashed customer
link token, and a first-cycle payment instruction for the existing manual
methods (bank transfer / WhatsApp confirmation) or Moyasar when its own
gates allow it.  Activation happens only after the first cycle is paid
(see subscription_complete.activate_paid_contract).  No recurring charge.
"""
import hashlib
import hmac
import json
import time
from datetime import date, datetime, timezone
from typing import Annotated, Literal
from uuid import uuid4
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, field_validator

from . import delivery as delivery_schedule
from .subscription_complete import (
    check_inventory_available, derived_customer_token, ensure_delivery_details,
    ensure_details, event, issue_token, token_matches, update_details,
    validate_capacity,
)
from .subscription_contracts import create_contract
from .subscription_cycles import cycle_boundary, validate_deliveries
from .subscription_enrollment import (
    EnrollmentRequest, current_enrollment_draft, normalize_subscription_mobile,
)
from .subscription_policy import read as read_policy
from .subscription_snapshots import canonical_json

QUOTE_TTL_SECONDS = 15 * 60
RIYADH = ZoneInfo("Asia/Riyadh")


class PurchaseRequest(EnrollmentRequest):
    address: str = Field(min_length=5, max_length=500)
    window_start: str = Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
    window_end: str = Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
    delivery_dates: list[date] = Field(min_length=1, max_length=28)
    method: Literal["bank", "whatsapp", "moyasar"]
    transfer_account_id: str | None = Field(default=None, max_length=40)

    @field_validator("address")
    @classmethod
    def safe_address(cls, value):
        value = value.strip()
        if len(value) < 5 or any(ord(c) < 32 or 127 <= ord(c) <= 159 for c in value):
            raise ValueError("Invalid delivery address")
        return value


class PurchaseAcceptance(PurchaseRequest):
    accepted: Literal[True]
    quote_token: str = Field(pattern=r"^[a-f0-9]{64}$")
    quote_expires: int = Field(strict=True, gt=0)

    @field_validator("accepted", mode="before")
    @classmethod
    def explicitly_confirmed(cls, value):
        if value is not True:
            raise ValueError("Explicit acceptance required")
        return value


def _signature(secret, request, draft, policy_revision, expires):
    payload = request.model_dump(mode="json",
                                 exclude={"accepted", "quote_token", "quote_expires"})
    payload["selected"] = sorted(payload["selected"])
    payload["delivery_dates"] = sorted(payload["delivery_dates"])
    message = canonical_json({
        "request": payload,
        "draft": draft.fingerprint(request.anchor),
        "policy_revision": policy_revision,
        "expires": expires,
    })
    return hmac.new(secret.encode("utf-8"),
                    ("leafreef-subscription-purchase-v1:" + message).encode("utf-8"),
                    hashlib.sha256).hexdigest()


def _validated_draft(conn, request, products, cities, cfg, *, today=None, now=None):
    """Current server-priced draft plus schedule/capacity/inventory checks."""
    policy_doc = read_policy(conn)
    policy = policy_doc["policy"]
    if not policy.purchase_ready:
        raise ValueError("Subscription terms are not configured")
    draft = current_enrollment_draft(conn, request, products, cities, today=today)
    if draft.terms.cadence not in ("weekly", "monthly"):
        raise ValueError("Only weekly or monthly plans can be purchased")
    dates = validate_deliveries(request.anchor, draft.terms.cadence, 0,
                                draft.terms.deliveries, list(request.delivery_dates))
    city = next((c for c in cities if c["id"] == request.city_id), None)
    city_name = delivery_schedule.normalize_city(city.get("city", "")) if city else ""
    if not city_name:
        raise ValueError("City unavailable for plan")
    validate_capacity(conn, cfg, city_name, list(dates),
                      request.window_start, request.window_end, now=now)
    check_inventory_available(conn, list(draft.delivery_snapshots))
    return draft, policy_doc, city_name, dates


def purchase_quote(conn, request, products, cities, cfg, secret, *,
                   today=None, now=None, epoch=None):
    draft, policy_doc, city_name, dates = _validated_draft(
        conn, request, products, cities, cfg, today=today, now=now)
    expires = int(epoch if epoch is not None else time.time()) + QUOTE_TTL_SECONDS
    policy = policy_doc["policy"]
    return {
        "plan_id": draft.terms.plan_id, "plan_name": draft.terms.plan_name,
        "cadence": draft.terms.cadence, "deliveries": draft.terms.deliveries,
        "price_halalas": draft.terms.price_halalas,
        "delivery_fee_halalas": draft.terms.delivery_fee_halalas,
        "total_halalas": draft.terms.total_halalas,
        "anchor": request.anchor.isoformat(),
        "cycle_end": cycle_boundary(request.anchor, draft.terms.cadence, 1).isoformat(),
        "delivery_dates": [d.isoformat() for d in dates],
        "city_id": draft.city_id, "city_name": city_name,
        "window_start": request.window_start, "window_end": request.window_end,
        "method": request.method,
        "terms_text": policy.terms_text, "skip_policy": policy.skip_policy,
        "no_recurring_charge": True,
        "quote_expires": expires,
        "quote_token": _signature(secret, request, draft, policy_doc["revision"], expires),
    }


def _fingerprint(request, draft):
    payload = request.model_dump(mode="json",
                                 exclude={"accepted", "quote_token", "quote_expires"})
    payload["selected"] = sorted(payload["selected"])
    payload["delivery_dates"] = sorted(payload["delivery_dates"])
    return hashlib.sha256(canonical_json(
        {"request": payload, "draft": draft.fingerprint(request.anchor)}
    ).encode("utf-8")).hexdigest()


def accept_purchase(conn, cursor, request, products, cities, cfg, secret, *,
                    transfer_account=None, today=None, now=None, epoch=None):
    """Create (or idempotently replay) a pending purchased contract.

    Caller owns the transaction and the feature/method gates.  The first
    cycle and its deliveries are created unpaid; they hold delivery
    capacity but no stock until activation after payment.
    """
    if not isinstance(request, PurchaseAcceptance) or request.accepted is not True:
        raise ValueError("Explicit acceptance required")
    cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                   ("leafreef-subscription-contract-request:" + request.request_id,))
    saved = cursor.execute(
        "SELECT id,status FROM subscription_contracts WHERE request_id=%s",
        (request.request_id,)).fetchone()
    if saved:
        contract_id, status = saved
        details = ensure_details(cursor, contract_id)
        # Replay must carry the same signed quote for the same purchase;
        # verify against the stored fingerprint without re-pricing, so a
        # genuine retry still recovers after offer edits.
        draft_row = cursor.execute(
            "SELECT terms_json FROM subscription_contracts WHERE id=%s",
            (contract_id,)).fetchone()
        from .subscription_snapshots import decode_agreement
        draft = decode_agreement(draft_row[0])
        # The stored fingerprint binds the exact signed quote token, so a
        # replay must present the original quote -- knowing the request id
        # and purchase details alone never recovers the customer link.
        expected = hashlib.sha256(
            (_fingerprint(request, draft) + ":" + request.quote_token).encode()
        ).hexdigest()
        if not hmac.compare_digest(details["purchase_fingerprint"], expected):
            raise ValueError("Purchase request conflict")
        cycle = cursor.execute(
            "SELECT id,due_halalas FROM subscription_cycles WHERE contract_id=%s "
            "AND cycle_index=0", (contract_id,)).fetchone()
        token = derived_customer_token(secret, contract_id)
        return {
            "contract_id": contract_id, "status": status,
            "cycle_id": cycle[0] if cycle else None,
            "total_halalas": int(cycle[1]) if cycle else None,
            "method": details["payment_method"],
            "customer_token": token if token_matches(cursor, contract_id, token) else None,
            "invoice_url": details["invoice_url"],
            "replayed": True,
        }
    if int(epoch if epoch is not None else time.time()) > request.quote_expires:
        raise ValueError("Quote expired; request a new quote")
    draft, policy_doc, city_name, dates = _validated_draft(
        conn, request, products, cities, cfg, today=today, now=now)
    if not hmac.compare_digest(
            request.quote_token,
            _signature(secret, request, draft, policy_doc["revision"],
                       request.quote_expires)):
        raise ValueError("Quote changed; review the new price and terms")
    phone = request.customer_phone
    cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                   ("leafreef-subscription-customer-phone:" + phone,))
    customers = cursor.execute(
        "SELECT id,name FROM subscription_customers WHERE phone IN (%s,%s,%s) LIMIT 2",
        (phone, "+" + phone, "0" + phone[3:])).fetchall()
    if len(customers) > 1 or (customers and customers[0][1] != request.customer_name):
        raise ValueError("Customer requires manual review")
    now_iso = datetime.now(timezone.utc).isoformat()
    if customers:
        customer_id = customers[0][0]
    else:
        customer_id = uuid4().hex
        cursor.execute(
            "INSERT INTO subscription_customers (id,name,phone,created) VALUES (%s,%s,%s,%s)",
            (customer_id, request.customer_name, phone, now_iso))
    contract_id = create_contract(
        cursor, customer_id, request.request_id, draft, request.anchor,
        accepted_fingerprint=draft.fingerprint(request.anchor))
    cycle_id = uuid4().hex
    cursor.execute(
        "INSERT INTO subscription_cycles (id,contract_id,cycle_index,start_date,end_date,due_halalas) "
        "VALUES (%s,%s,0,%s,%s,%s)",
        (cycle_id, contract_id, request.anchor.isoformat(),
         cycle_boundary(request.anchor, draft.terms.cadence, 1).isoformat(),
         draft.terms.total_halalas))
    destination = json.dumps({"city_id": draft.city_id, "address": request.address},
                             sort_keys=True, ensure_ascii=False)
    for day, menu in zip(dates, draft.delivery_snapshots):
        cursor.execute(
            "INSERT INTO subscription_deliveries "
            "(id,cycle_id,delivery_date,contents_json,address_json,status) "
            "VALUES (%s,%s,%s,%s,%s,'scheduled')",
            (uuid4().hex, cycle_id, day.isoformat(), menu, destination))
    ensure_details(cursor, contract_id)
    update_details(
        cursor, contract_id, address_json=destination, city_name=city_name,
        window_start=request.window_start, window_end=request.window_end,
        payment_method=request.method,
        transfer_account_json=json.dumps(transfer_account or {}, ensure_ascii=False),
        purchase_fingerprint=hashlib.sha256(
            (_fingerprint(request, draft) + ":" + request.quote_token).encode()
        ).hexdigest())
    ensure_delivery_details(cursor, cycle_id, city_name,
                            request.window_start, request.window_end)
    token = derived_customer_token(secret, contract_id)
    issue_token(cursor, contract_id, token)
    event(cursor, contract_id, f"purchase_accepted:{request.method}")
    return {
        "contract_id": contract_id, "status": "pending", "cycle_id": cycle_id,
        "total_halalas": draft.terms.total_halalas, "method": request.method,
        "customer_token": token, "invoice_url": None, "replayed": False,
    }
