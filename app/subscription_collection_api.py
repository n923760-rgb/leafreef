"""Owner-attested receipt recording; no payment gateway or automatic charge."""
from typing import Annotated, Literal
from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel, ConfigDict, Field, field_validator
from .subscription_admin_api import subscription_read_cursor, subscription_schema_ready
from .subscription_collection import record_collection


class CollectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,100}$")
    amount_halalas: int = Field(strict=True, gt=0, le=29000000)
    receipt_verified: Literal[True]

    @field_validator("receipt_verified", mode="before")
    @classmethod
    def explicit_receipt(cls, value):
        if value is not True:
            raise ValueError("Explicit receipt confirmation required")
        return value


def collection_ready(cursor):
    return subscription_schema_ready(cursor) and cursor.execute(
        """SELECT pg_catalog.has_table_privilege(c.oid,'INSERT')
           FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
           WHERE n.nspname=current_schema() AND c.relname='subscription_payments'"""
    ).fetchone() == (True,)


def make_subscription_collection_router(db, auth, enabled, hooks=None):
    router = APIRouter(prefix="/api/admin/subscription-collection", dependencies=[Depends(auth)])

    def operate(action):
        if not enabled():
            raise HTTPException(503, "تحصيل الاشتراكات غير متاح")
        try:
            with db() as conn, subscription_read_cursor(conn) as cursor:
                if not collection_ready(cursor):
                    raise HTTPException(503, "تحصيل الاشتراكات غير متاح")
                return action(conn, cursor)
        except (ValueError, TypeError, KeyError):
            raise HTTPException(409, "راجع الفترة والمبلغ المستحق ومرجع التحصيل") from None
        except RuntimeError:
            raise HTTPException(503, "تعذر التحقق من نتيجة التحصيل") from None

    @router.get("/availability")
    def availability():
        try:
            return operate(lambda conn, cursor: {"ready": True})
        except HTTPException:
            return {"ready": False}

    @router.get("/{contract_id}/{cycle_id}/payments")
    def payments(contract_id: Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,100}$")],
                 cycle_id: Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,100}$")]):
        def action(conn, cursor):
            if cursor.execute("SELECT id FROM subscription_cycles WHERE id=%s AND contract_id=%s",
                              (cycle_id, contract_id)).fetchone() is None:
                raise ValueError("Unknown cycle")
            rows = cursor.execute(
                "SELECT id,amount_halalas,created FROM subscription_payments WHERE cycle_id=%s "
                "ORDER BY created DESC,id DESC LIMIT 101", (cycle_id,)).fetchall()
            return {"items": [{"id": row[0], "amount_halalas": row[1], "created": row[2]}
                              for row in rows[:100]], "truncated": len(rows) > 100}
        return operate(action)

    @router.post("/{contract_id}/{cycle_id}")
    def collect(request: CollectionRequest,
                contract_id: Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,100}$")],
                cycle_id: Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,100}$")]):
        def action(conn, cursor):
            if cursor.execute("SELECT id FROM subscription_cycles WHERE id=%s AND contract_id=%s",
                              (cycle_id, contract_id)).fetchone() is None:
                raise ValueError("Unknown cycle")
            return {"payment_id": record_collection(
                cursor, cycle_id, request.request_id, request.amount_halalas,
                receipt_verified=request.receipt_verified)}
        result = operate(action)
        if hooks is not None:
            # Second transaction: a failed activation (stock/capacity) must
            # never roll back a verified receipt.
            try:
                result.update(operate(lambda conn, cursor: hooks.after_collection(
                    conn, cursor, contract_id, cycle_id)))
            except HTTPException:
                result["activation"] = "pending_review"
        return result

    return router
