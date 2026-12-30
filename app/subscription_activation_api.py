"""Explicit owner activation behind the first-cycle payment gate."""
from datetime import date, datetime
from zoneinfo import ZoneInfo
from .subscription_snapshots import PlanDraft, decode_agreement
from .subscription_cycles import cycle_boundary
from typing import Annotated, Literal
from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .subscription_admin_api import subscription_read_cursor, subscription_schema_ready
from .subscription_activation import activate_first_cycle


class ActivationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dates: list[date] = Field(min_length=1, max_length=28)
    city_id: str = Field(min_length=1, max_length=80)
    address: str = Field(min_length=5, max_length=500)
    confirmed: Literal[True]
    # Explicit admin override of the payment gate; recorded as an event.
    payment_override: bool = False

    @field_validator("confirmed", mode="before")
    @classmethod
    def explicit_confirmation(cls, value):
        if value is not True:
            raise ValueError("Explicit confirmation required")
        return value


def activation_ready(cursor):
    if not subscription_schema_ready(cursor):
        return False
    rows = cursor.execute(
        """SELECT c.relname FROM pg_catalog.pg_class c
           JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
           WHERE n.nspname=current_schema() AND c.relkind IN ('r','p')
             AND c.relname::text=ANY(%s) AND pg_catalog.has_table_privilege(c.oid,'INSERT')""",
        (["subscription_cycles", "subscription_deliveries", "subscription_events"],)).fetchall()
    if {row[0] for row in rows} != {"subscription_cycles", "subscription_deliveries", "subscription_events"}:
        return False
    return cursor.execute(
        """SELECT pg_catalog.has_column_privilege(c.oid,'status','UPDATE')
           FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
           WHERE n.nspname=current_schema() AND c.relname='subscription_contracts'""").fetchone() == (True,)


def make_subscription_activation_router(db, auth, enabled, hooks=None):
    router = APIRouter(prefix="/api/admin/subscription-activation", dependencies=[Depends(auth)])

    def operate(action):
        if not enabled():
            raise HTTPException(503, "تفعيل الاشتراكات غير متاح")
        try:
            with db() as conn, subscription_read_cursor(conn) as cursor:
                if not activation_ready(cursor):
                    raise HTTPException(503, "تفعيل الاشتراكات غير متاح")
                return action(conn, cursor)
        except (ValueError, TypeError, KeyError):
            raise HTTPException(409, "راجع العقد ومواعيد التوصيل") from None
        except RuntimeError:
            raise HTTPException(503, "تعذر التحقق من نتيجة التفعيل") from None

    @router.get("/availability")
    def activation_availability():
        try:
            return operate(lambda conn, cursor: {"ready": True})
        except HTTPException:
            return {"ready": False}

    @router.get("/{contract_id}/preview")
    def activation_preview(contract_id: Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,100}$")]):
        def preview(conn, cursor):
            row = cursor.execute(
                "SELECT terms_json,anchor_date,status FROM subscription_contracts WHERE id=%s",
                (contract_id,)).fetchone()
            if row is None or row[2] != "pending":
                raise ValueError("Contract not pending")
            draft = decode_agreement(row[0])
            anchor = date.fromisoformat(row[1])
            if not isinstance(draft, PlanDraft) or anchor < datetime.now(ZoneInfo("Asia/Riyadh")).date():
                raise ValueError("Agreement requires reconciliation")
            existing = cursor.execute(
                "SELECT id,due_halalas FROM subscription_cycles WHERE contract_id=%s AND cycle_index=0",
                (contract_id,)).fetchone()
            paid = 0
            dates = []
            if existing is not None:
                paid = int(cursor.execute(
                    "SELECT COALESCE(SUM(amount_halalas),0) FROM subscription_payments WHERE cycle_id=%s",
                    (existing[0],)).fetchone()[0])
                dates = [r[0] for r in cursor.execute(
                    "SELECT delivery_date FROM subscription_deliveries WHERE cycle_id=%s ORDER BY delivery_date",
                    (existing[0],)).fetchall()]
            return {"contract_id": contract_id, "city_id": draft.city_id,
                    "start_date": anchor.isoformat(),
                    "end_date": cycle_boundary(anchor, draft.terms.cadence, 1).isoformat(),
                    "delivery_count": draft.terms.deliveries,
                    "due_halalas": draft.terms.total_halalas,
                    "cycle_id": existing[0] if existing else None,
                    "paid_halalas": paid,
                    "balance_halalas": max(0, draft.terms.total_halalas - paid),
                    "delivery_dates": dates}
        return operate(preview)

    @router.post("/{contract_id}")
    def activate(request: ActivationRequest,
                 contract_id: Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,100}$")]):
        def action(conn, cursor):
            credit = hooks.credit_limit(conn) if hooks else 0
            binding = (lambda cur, cycle_id: hooks.binding(
                conn, cur, contract_id, cycle_id, request.city_id)) if hooks else None
            return {"cycle_id": activate_first_cycle(
                cursor, contract_id, request.dates,
                {"city_id": request.city_id, "address": request.address},
                confirmed=request.confirmed, require_payment=True,
                payment_override=request.payment_override,
                credit_limit_halalas=credit, binding=binding)}
        return operate(action)

    return router
