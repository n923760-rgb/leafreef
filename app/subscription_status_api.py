"""Owner-only status transitions; never implicitly cancel deliveries or refund."""
from typing import Annotated, Literal
from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel, ConfigDict, field_validator
from .subscription_admin_api import subscription_read_cursor, subscription_schema_ready
from .subscription_status_management import manage_contract_status


class StatusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected: Literal["pending", "active", "paused"]
    target: Literal["active", "paused", "canceled", "completed"]
    confirmed: Literal[True]
    mode: Literal["postpone", "cancel_open"] = "postpone"

    @field_validator("confirmed", mode="before")
    @classmethod
    def explicit_confirmation(cls, value):
        if value is not True:
            raise ValueError("Explicit confirmation required")
        return value


def status_ready(cursor):
    return subscription_schema_ready(cursor) and cursor.execute(
        """SELECT pg_catalog.has_column_privilege(c.oid,'status','UPDATE')
                  AND pg_catalog.has_table_privilege(e.oid,'INSERT')
           FROM pg_catalog.pg_class c
           JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
           JOIN pg_catalog.pg_class e ON e.relnamespace=n.oid
           WHERE n.nspname=current_schema() AND c.relname='subscription_contracts'
             AND e.relname='subscription_events'"""
    ).fetchone() == (True,)


def make_subscription_status_router(db, auth, enabled, hooks=None):
    router = APIRouter(prefix="/api/admin/subscription-status", dependencies=[Depends(auth)])

    def operate(action):
        if not enabled():
            raise HTTPException(503, "إدارة حالة الاشتراك غير متاحة")
        try:
            with db() as conn, subscription_read_cursor(conn) as cursor:
                if not status_ready(cursor):
                    raise HTTPException(503, "إدارة حالة الاشتراك غير متاحة")
                return action(conn, cursor)
        except (ValueError, TypeError, KeyError):
            raise HTTPException(409, "حدّث العقد وعالج الشحنات المفتوحة قبل تغيير الحالة") from None
        except RuntimeError:
            raise HTTPException(503, "تعذر التحقق من حالة الاشتراك") from None

    @router.get("/availability")
    def availability():
        try:
            return operate(lambda conn, cursor: {"ready": True})
        except HTTPException:
            return {"ready": False}

    @router.post("/{contract_id}")
    def change(request: StatusRequest,
               contract_id: Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,100}$")]):
        def action(conn, cursor):
            if hooks is not None:
                result = hooks.status_action(conn, cursor, contract_id,
                                             request.expected, request.target,
                                             request.mode)
                if result is not None:
                    return result
            return {"status": manage_contract_status(
                cursor, contract_id, request.expected, request.target,
                confirmed=request.confirmed)}
        return operate(action)

    return router
