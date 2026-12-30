"""Owner-only, explicitly enabled delivery detail and state transitions."""
from datetime import date
import json
import re
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Response
from pydantic import BaseModel, ConfigDict, field_validator

from .subscription_admin_api import subscription_read_cursor, subscription_schema_ready
from .subscription_daily_operations import _menu
from .subscription_delivery_operations import _NEXT, advance_delivery

DeliveryIdentifier = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,100}$")]


class DeliveryStatusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected: Literal["scheduled", "preparing", "delivering"]
    target: Literal["preparing", "delivering", "delivered"]
    confirmed: Literal[True]
    payment_override: bool = False

    @field_validator("confirmed", mode="before")
    @classmethod
    def explicit_confirmation(cls, value):
        if value is not True:
            raise ValueError("Explicit confirmation required")
        return value


def delivery_operations_ready(cursor):
    return subscription_schema_ready(cursor) and cursor.execute(
        """SELECT pg_catalog.has_column_privilege(d.oid,'status','UPDATE')
                  AND pg_catalog.has_table_privilege(e.oid,'INSERT')
           FROM pg_catalog.pg_class d
           JOIN pg_catalog.pg_namespace n ON n.oid=d.relnamespace
           JOIN pg_catalog.pg_class e ON e.relnamespace=n.oid
           WHERE n.nspname=current_schema() AND d.relname='subscription_deliveries'
             AND e.relname='subscription_events'"""
    ).fetchone() == (True,)


def _delivery_text(value, low, high):
    if (not isinstance(value, str) or not low <= len(value.strip()) <= high
            or any(ord(ch) < 32 or 127 <= ord(ch) <= 159 for ch in value)):
        raise ValueError("Stored delivery requires review")
    return value.strip()


def delivery_operation_detail(cursor, contract_id, cycle_id, delivery_id):
    """Return private details for one exact shipment, never a bulk contact list."""
    row = cursor.execute(
        """SELECT d.delivery_date,d.status,c.status,u.name,u.phone,d.address_json,d.contents_json
           FROM subscription_deliveries d
           JOIN subscription_cycles cy ON cy.id=d.cycle_id
           JOIN subscription_contracts c ON c.id=cy.contract_id
           JOIN subscription_customers u ON u.id=c.customer_id
           WHERE c.id=%s AND cy.id=%s AND d.id=%s""",
        (contract_id, cycle_id, delivery_id)).fetchone()
    if row is None:
        raise ValueError("Unknown delivery")
    day, state, contract_state, name, phone, raw_address, raw_menu = row
    if date.fromisoformat(day).isoformat() != day or state not in (*_NEXT, "delivered", "canceled", "skipped"):
        raise ValueError("Stored delivery requires review")
    destination = json.loads(raw_address)
    if not isinstance(destination, dict) or set(destination) != {"city_id", "address"}:
        raise ValueError("Stored destination requires review")
    phone = _delivery_text(phone, 10, 13)
    if not re.fullmatch(r"(?:05[0-9]{8}|\+?9665[0-9]{8})", phone):
        raise ValueError("Stored contact requires review")
    # Never progress a malformed legacy menu out of the kitchen.
    if state in ("scheduled", "preparing"):
        _menu(raw_menu)
    return {"id": delivery_id, "contract_id": contract_id, "cycle_id": cycle_id,
            "date": day, "status": state, "customer_name": _delivery_text(name, 2, 100),
            "customer_phone": phone, "city_id": _delivery_text(destination["city_id"], 1, 80),
            "address": _delivery_text(destination["address"], 5, 500),
            "next_status": _NEXT.get(state) if contract_state == "active" else None}


def make_subscription_delivery_router(db, auth, enabled, hooks=None):
    router = APIRouter(prefix="/api/admin/subscription-deliveries", dependencies=[Depends(auth)])

    def operate(action):
        if not enabled():
            raise HTTPException(503, "إدارة التوصيل غير متاحة")
        try:
            with db() as conn, subscription_read_cursor(conn) as cursor:
                if not delivery_operations_ready(cursor):
                    raise HTTPException(503, "إدارة التوصيل غير متاحة")
                return action(conn, cursor)
        except (ValueError, TypeError, KeyError):
            raise HTTPException(409, "راجع بيانات الشحنة وحالتها قبل المتابعة") from None
        except RuntimeError:
            raise HTTPException(503, "تعذّر التحقق من الشحنة") from None

    @router.get("/availability")
    def availability():
        try:
            return operate(lambda conn, cursor: {"ready": True})
        except HTTPException:
            return {"ready": False}

    @router.get("/{contract_id}/{cycle_id}/{delivery_id}")
    def detail(contract_id: DeliveryIdentifier, cycle_id: DeliveryIdentifier,
               delivery_id: DeliveryIdentifier, response: Response):
        response.headers["Cache-Control"] = "no-store"
        return operate(lambda conn, cursor: delivery_operation_detail(cursor, contract_id, cycle_id, delivery_id))

    @router.post("/{contract_id}/{cycle_id}/{delivery_id}")
    def change(request: DeliveryStatusRequest, contract_id: DeliveryIdentifier,
               cycle_id: DeliveryIdentifier, delivery_id: DeliveryIdentifier):
        def transition(conn, cursor):
            # Validate the exact saved shipment under the same lock used by
            # activation, renewal, contract management and advance_delivery.
            cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                           ("leafreef-subscription-contract:" + contract_id,))
            delivery_operation_detail(cursor, contract_id, cycle_id, delivery_id)
            credit = hooks.credit_limit(conn) if hooks else 0
            on_transition = (lambda cur, did, target: hooks.on_delivery(
                conn, cur, contract_id, did, target)) if hooks else None
            state = advance_delivery(cursor, contract_id, cycle_id, delivery_id,
                                     request.expected, request.target, confirmed=request.confirmed,
                                     require_payment=True,
                                     payment_override=request.payment_override,
                                     credit_limit_halalas=credit,
                                     on_transition=on_transition)
            return {"id": delivery_id, "status": state}
        return operate(transition)

    return router
