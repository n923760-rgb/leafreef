"""Owner-assisted enrollment routes, gated independently of subscription reads."""
from fastapi import APIRouter, Depends, HTTPException

from .subscription_admin_api import subscription_read_cursor, subscription_schema_ready
from .subscription_enrollment import EnrollmentRequest, EnrollmentAcceptance, enrollment_quote, enroll_pending_contract

_WRITE_TABLES = ("subscription_customers", "subscription_contracts", "subscription_events")


def subscription_enrollment_ready(cursor):
    if not subscription_schema_ready(cursor):
        return False
    rows = cursor.execute(
        """SELECT c.relname FROM pg_catalog.pg_class c
           JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
           WHERE n.nspname=current_schema() AND c.relkind IN ('r','p')
             AND c.relname::text=ANY(%s) AND pg_catalog.has_table_privilege(c.oid,'INSERT')""",
        (list(_WRITE_TABLES),)).fetchall()
    return {row[0] for row in rows} == set(_WRITE_TABLES)


def make_subscription_enrollment_router(db, auth, enabled, secret, products, cities):
    router = APIRouter(prefix="/api/admin/subscription-enrollment", dependencies=[Depends(auth)])

    def unavailable():
        return HTTPException(503, "إنشاء الاشتراكات غير جاهز حاليًا")

    def operate(action):
        if not enabled():
            raise unavailable()
        try:
            with db() as conn, subscription_read_cursor(conn) as cursor:
                if not subscription_enrollment_ready(cursor):
                    raise unavailable()
                return action(conn, cursor)
        except (ValueError, TypeError, KeyError):
            raise HTTPException(409, "راجع بيانات العميل وأعد احتساب الباقة وتأكيدها") from None
        except RuntimeError:
            raise unavailable() from None

    @router.get("/availability")
    def enrollment_availability():
        try:
            return operate(lambda conn, cursor: {"ready": True})
        except HTTPException:
            return {"ready": False}

    @router.post("/quote")
    def quote_enrollment(request: EnrollmentRequest):
        return operate(lambda conn, cursor:
                       enrollment_quote(conn, request, products(conn), cities(conn), secret()))

    @router.post("/accept")
    def accept_enrollment(request: EnrollmentAcceptance):
        return operate(lambda conn, cursor: {"contract_id": enroll_pending_contract(
            conn, cursor, request, products(conn), cities(conn), secret())})

    return router
