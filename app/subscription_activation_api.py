"""Explicit owner activation; no automatic scheduling or payment."""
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


def make_subscription_activation_router(db, auth, enabled):
    router = APIRouter(prefix="/api/admin/subscription-activation", dependencies=[Depends(auth)])

    def operate(action):
        if not enabled():
            raise HTTPException(503, "تفعيل الاشتراكات غير متاح")
        try:
            with db() as conn, subscription_read_cursor(conn) as cursor:
                if not activation_ready(cursor):
                    raise HTTPException(503, "تفعيل الاشتراكات غير متاح")
                return action(cursor)
        except (ValueError, TypeError, KeyError):
            raise HTTPException(409, "راجع العقد ومواعيد التوصيل") from None
        except RuntimeError:
            raise HTTPException(503, "تعذر التحقق من نتيجة التفعيل") from None

    @router.get("/availability")
    def activation_availability():
        try:
            return operate(lambda cursor: {"ready": True})
        except HTTPException:
            return {"ready": False}

    @router.get("/{contract_id}/preview")
    def activation_preview(contract_id: Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,100}$")]):
        def preview(cursor):
            row = cursor.execute(
                "SELECT terms_json,anchor_date,status FROM subscription_contracts WHERE id=%s",
                (contract_id,)).fetchone()
            if row is None or row[2] != "pending":
                raise ValueError("Contract not pending")
            draft = decode_agreement(row[0])
            anchor = date.fromisoformat(row[1])
            if not isinstance(draft, PlanDraft) or anchor < datetime.now(ZoneInfo("Asia/Riyadh")).date():
                raise ValueError("Agreement requires reconciliation")
            if cursor.execute("SELECT id FROM subscription_cycles WHERE contract_id=%s AND cycle_index=0",
                              (contract_id,)).fetchone() is not None:
                raise ValueError("Existing cycle requires reconciliation")
            return {"contract_id": contract_id, "city_id": draft.city_id,
                    "start_date": anchor.isoformat(),
                    "end_date": cycle_boundary(anchor, draft.terms.cadence, 1).isoformat(),
                    "delivery_count": draft.terms.deliveries,
                    "due_halalas": draft.terms.total_halalas}
        return operate(preview)

    @router.post("/{contract_id}")
    def activate(request: ActivationRequest,
                 contract_id: Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,100}$")]):
        return operate(lambda cursor: {"cycle_id": activate_first_cycle(
            cursor, contract_id, request.dates,
            {"city_id": request.city_id, "address": request.address},
            confirmed=request.confirmed)})

    return router
