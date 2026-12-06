"""Owner-assisted pending enrollment, no payment, activation or fulfilment."""
from dataclasses import asdict
from datetime import date, datetime, timezone
import hashlib
import hmac
import json
import re
from typing import Annotated, Literal
from uuid import uuid4
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .subscription_contracts import create_contract
from .subscription_plan_drafts import prepare_plan_draft
from .subscription_snapshots import PlanDraft, canonical_json, decode_agreement

Identifier = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,100}$")]
SelectionKey = tuple[Annotated[str, Field(min_length=3, max_length=40)],
                     Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,40}$")],
                     Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{0,40}$")]]


def normalize_subscription_mobile(value):
    if not isinstance(value, str):
        raise ValueError("Invalid customer mobile")
    value = value.strip()
    if re.fullmatch(r"05[0-9]{8}", value):
        return "966" + value[1:]
    if re.fullmatch(r"\+?9665[0-9]{8}", value):
        return value.lstrip("+")
    raise ValueError("Invalid customer mobile")


class EnrollmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    request_id: Identifier
    customer_name: str = Field(min_length=2, max_length=100)
    customer_phone: str = Field(min_length=10, max_length=13)
    plan_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,40}$")
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")
    city_id: str = Field(min_length=1, max_length=80)
    anchor: date
    selected: list[SelectionKey] = Field(default_factory=list, max_length=6)

    @field_validator("customer_phone")
    @classmethod
    def canonical_phone(cls, value):
        return normalize_subscription_mobile(value)

    @field_validator("customer_name")
    @classmethod
    def safe_name(cls, value):
        if any(ord(c) < 32 or 127 <= ord(c) <= 159 for c in value):
            raise ValueError("Invalid customer name")
        return value


class EnrollmentAcceptance(EnrollmentRequest):
    accepted: Literal[True]
    quote_token: str = Field(pattern=r"^[a-f0-9]{64}$")

    @field_validator("accepted", mode="before")
    @classmethod
    def explicitly_confirmed(cls, value):
        if value is not True:
            raise ValueError("Explicit owner confirmation required")
        return value


def enrollment_signature(secret, request, draft):
    # Bind the exact server quote, request key and normalized customer fields.
    # Never persist or log the token or the signed PII document.
    payload = request.model_dump(mode="json", exclude={"accepted", "quote_token"})
    payload["selected"] = sorted(payload["selected"])
    message = canonical_json({"request": payload, "draft": draft.fingerprint(request.anchor)})
    return hmac.new(secret.encode("utf-8"), ("leafreef-enrollment-v1:" + message).encode("utf-8"),
                    hashlib.sha256).hexdigest()


def current_enrollment_draft(conn, request, products, cities, *, today=None):
    today = today if today is not None else datetime.now(ZoneInfo("Asia/Riyadh")).date()
    if request.anchor < today:
        raise ValueError("Start date is in the past")
    return prepare_plan_draft(conn, request.plan_id, request.revision, request.city_id,
                              products, cities, tuple(request.selected))


def enrollment_quote(conn, request, products, cities, secret, *, today=None):
    draft = current_enrollment_draft(conn, request, products, cities, today=today)
    return {"terms": asdict(draft.terms), "total_halalas": draft.terms.total_halalas,
            "anchor": request.anchor.isoformat(), "city_id": draft.city_id,
            "delivery_menus": [json.loads(menu) for menu in draft.delivery_snapshots],
            "quote_token": enrollment_signature(secret, request, draft)}


def enroll_pending_contract(conn, cursor, request, products, cities, secret, *, today=None):
    """Caller owns one trusted READ COMMITTED transaction and authorization.

    Requests serialize first by request key and then by normalized phone.
    Owner attestation is not automated proof of customer identity or payment.
    """
    if not isinstance(request, EnrollmentAcceptance) or request.accepted is not True:
        raise ValueError("Explicit owner confirmation required")
    cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                   ("leafreef-subscription-contract-request:" + request.request_id,))
    saved = cursor.execute(
        """SELECT c.id,c.terms_json,c.anchor_date,u.name,u.phone
           FROM subscription_contracts c JOIN subscription_customers u ON u.id=c.customer_id
           WHERE c.request_id=%s""", (request.request_id,)).fetchone()
    if saved:
        draft = decode_agreement(saved[1])
        if (not isinstance(draft, PlanDraft) or draft.revision != request.revision
                or draft.terms.plan_id != request.plan_id or draft.city_id != request.city_id
                or saved[2] != request.anchor.isoformat() or saved[3] != request.customer_name
                or normalize_subscription_mobile(saved[4]) != request.customer_phone
                or not hmac.compare_digest(request.quote_token, enrollment_signature(secret, request, draft))):
            raise ValueError("Enrollment request conflict")
        # A genuine retry returns the original contract even after offer edits.
        return saved[0]

    draft = current_enrollment_draft(conn, request, products, cities, today=today)
    if not hmac.compare_digest(request.quote_token, enrollment_signature(secret, request, draft)):
        raise ValueError("Quote changed; obtain renewed acceptance")
    phone = request.customer_phone
    cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                   ("leafreef-subscription-customer-phone:" + phone,))
    customers = cursor.execute(
        "SELECT id,name FROM subscription_customers WHERE phone IN (%s,%s,%s) LIMIT 2",
        (phone, "+" + phone, "0" + phone[3:])).fetchall()
    if len(customers) > 1 or (customers and customers[0][1] != request.customer_name):
        raise ValueError("Customer requires manual review")
    now = datetime.now(timezone.utc).isoformat()
    if customers:
        customer_id = customers[0][0]
    else:
        customer_id = uuid4().hex
        cursor.execute("INSERT INTO subscription_customers (id,name,phone,created) VALUES (%s,%s,%s,%s)",
                       (customer_id, request.customer_name, phone, now))
    contract_id = create_contract(cursor, customer_id, request.request_id, draft, request.anchor,
                                  accepted_fingerprint=draft.fingerprint(request.anchor))
    cursor.execute(
        "INSERT INTO subscription_events (id,contract_id,event_type,created) VALUES (%s,%s,%s,%s)",
        (uuid4().hex, contract_id, "owner_acceptance_confirmed", now))
    return contract_id
