"""Explicit renewal API; no automatic payment or stock mutation."""
from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import Field
from .subscription_activation_api import ActivationRequest, activation_ready
from .subscription_admin_api import subscription_read_cursor
from .subscription_renewal import renewal_preview, renew_cycle


class RenewalRequest(ActivationRequest):
    index: int = Field(strict=True, ge=1, le=1200)


def make_subscription_renewal_router(db, auth, enabled):
    router = APIRouter(prefix="/api/admin/subscription-renewal", dependencies=[Depends(auth)])

    def operate(action):
        if not enabled():
            raise HTTPException(503, "تجديد الاشتراكات غير متاح")
        try:
            with db() as conn, subscription_read_cursor(conn) as cursor:
                if not activation_ready(cursor):
                    raise HTTPException(503, "تجديد الاشتراكات غير متاح")
                return action(cursor)
        except (ValueError, TypeError, KeyError, OverflowError):
            raise HTTPException(409, "راجع العقد وتسلسل الدورات ومواعيد التوصيل") from None
        except RuntimeError:
            raise HTTPException(503, "تعذر التحقق من نتيجة التجديد") from None

    @router.get("/availability")
    def availability():
        try:
            return operate(lambda cursor: {"ready": True})
        except HTTPException:
            return {"ready": False}

    @router.get("/{contract_id}/preview")
    def preview(contract_id: Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,100}$")]):
        return operate(lambda cursor: renewal_preview(cursor, contract_id))

    @router.post("/{contract_id}")
    def renew(request: RenewalRequest,
              contract_id: Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,100}$")]):
        return operate(lambda cursor: {"cycle_id": renew_cycle(
            cursor, contract_id, request.index, request.dates,
            {"city_id": request.city_id, "address": request.address},
            confirmed=request.confirmed)})

    return router
