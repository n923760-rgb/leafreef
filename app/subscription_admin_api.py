"""Owner-only read routes for the optional, explicitly installed subscription schema."""
from contextlib import contextmanager
import json
from datetime import date
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Path, Request

from .subscription_schema import SUBSCRIPTION_TABLES
from .subscription_dashboard import subscription_summary
from .subscription_daily_operations import daily_subscription_operations
from .subscription_admin_read import list_contracts, list_contract_cycles, list_cycle_deliveries, normalize_search, list_contract_payments
from .admin_inventory_api import make_inventory_router


@contextmanager
def subscription_read_cursor(connection):
    # The normal app adapter uses qmark SQL and dict rows. Subscription helpers
    # deliberately use native PostgreSQL bound parameters and tuple rows.
    from psycopg.rows import tuple_row
    with connection.connection.cursor(row_factory=tuple_row) as cursor:
        yield cursor


def subscription_schema_ready(cursor):
    rows = cursor.execute(
        """SELECT c.relname FROM pg_catalog.pg_class c
           JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
           WHERE n.nspname=current_schema() AND c.relkind IN ('r','p')
             AND c.relname::text=ANY(%s) AND pg_catalog.has_table_privilege(c.oid,'SELECT')""",
        (list(SUBSCRIPTION_TABLES),)).fetchall()
    return {row[0] for row in rows} == set(SUBSCRIPTION_TABLES)


def make_subscription_admin_router(db, auth, enabled):
    subscription_router = APIRouter(prefix="/api/admin/subscription-contracts", dependencies=[Depends(auth)])

    def unavailable():
        return HTTPException(503, "إدارة الاشتراكات غير جاهزة حاليًا")

    def read(operation):
        if not enabled():
            raise unavailable()
        try:
            with db() as connection, subscription_read_cursor(connection) as cursor:
                if not subscription_schema_ready(cursor):
                    raise unavailable()
                return operation(cursor)
        except (RuntimeError, ValueError, TypeError):
            # Never return driver details, financial document blobs or stored PII.
            raise unavailable() from None

    @subscription_router.get("/availability")
    def availability():
        try:
            return read(lambda cursor: {"ready": True})
        except HTTPException as error:
            if error.status_code != 503:
                raise
            return {"ready": False}

    @subscription_router.get("")
    def contracts(status: Literal["pending", "active", "paused", "canceled", "completed"] | None = None,
                  after: str | None = Query(None, pattern=r"^[A-Za-z0-9_-]{1,100}$"),
                  limit: int = Query(25, ge=1, le=100),
                  attention: Literal["balance", "renewal_due", "renewal_overdue", "deliveries_today"] | None = None):
        return read(lambda cursor: list_contracts(cursor, status=status, after=after, limit=limit,
                                                  attention=attention))

    async def search_term(request: Request):
        # Search names are sent in a bounded body, not access-log URLs.
        # Do not echo malformed bodies or names in validation errors.
        try:
            body = bytearray()
            async for chunk in request.stream():
                if len(body) + len(chunk) > 4096:
                    raise ValueError()
                body.extend(chunk)
            payload = json.loads(body)
            if not isinstance(payload, dict) or set(payload) != {"search"}:
                raise ValueError()
            return normalize_search(payload["search"])
        except (ValueError, TypeError, RecursionError):
            raise HTTPException(422, "عبارة البحث غير صالحة") from None

    @subscription_router.post("/search")
    def search_contracts(search: str = Depends(search_term),
                         status: Literal["pending", "active", "paused", "canceled", "completed"] | None = None,
                         after: str | None = Query(None, pattern=r"^[A-Za-z0-9_-]{1,100}$"),
                         limit: int = Query(25, ge=1, le=100),
                         attention: Literal["balance", "renewal_due", "renewal_overdue", "deliveries_today"] | None = None):
        # Read-only operation; inherits owner authentication and admin CSRF.
        return read(lambda cursor: list_contracts(cursor, status=status, after=after, limit=limit,
                                                  attention=attention, search=search))

    @subscription_router.get("/summary")
    def summary():
        return read(subscription_summary)

    @subscription_router.get("/daily-operations")
    def daily_operations(day: date | None = None):
        return read(lambda cursor: daily_subscription_operations(cursor, day=day))

    @subscription_router.get("/{contract_id}/cycles")
    def cycles(contract_id: str = Path(pattern=r"^[A-Za-z0-9_-]{1,100}$"),
               after: int | None = Query(None, ge=0, le=2147483647),
               limit: int = Query(25, ge=1, le=100),
               payment_state: Literal["outstanding", "unpaid", "partial", "paid"] | None = None):
        return read(lambda cursor: list_contract_cycles(cursor, contract_id, after_index=after, limit=limit,
                                                        payment_state=payment_state))

    @subscription_router.get("/{contract_id}/payments")
    def payments(contract_id: str = Path(pattern=r"^[A-Za-z0-9_-]{1,100}$"),
                 cycle_id: str | None = Query(None, pattern=r"^[A-Za-z0-9_-]{1,100}$"),
                 after: str | None = Query(None, pattern=r"^[A-Za-z0-9_-]{1,100}$"),
                 limit: int = Query(25, ge=1, le=100)):
        return read(lambda cursor: list_contract_payments(cursor, contract_id, cycle_id=cycle_id,
                                                          after=after, limit=limit))

    @subscription_router.get("/{contract_id}/cycles/{cycle_id}/deliveries")
    def deliveries(contract_id: str = Path(pattern=r"^[A-Za-z0-9_-]{1,100}$"),
                   cycle_id: str = Path(pattern=r"^[A-Za-z0-9_-]{1,100}$")):
        return read(lambda cursor: list_cycle_deliveries(cursor, contract_id, cycle_id))

    router = APIRouter()
    router.include_router(subscription_router)
    router.include_router(make_inventory_router(db, auth))
    return router
