"""Public purchase + customer-link routes and admin completion routes.

All routes fail closed: purchase needs its own environment gate (wired in
main), PostgreSQL with migration 006, an owner-configured policy, an active
shop and an enabled payment method.  Customer-link responses carry
no-store/no-referrer and are rate limited; an unknown or revoked token is
indistinguishable from a missing contract.
"""
import hashlib
import json
import secrets
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from . import database
from .admin_security import CheckoutLimiter
from .subscription_admin_api import subscription_read_cursor, subscription_schema_ready
from .subscription_collection import record_collection
from .subscription_complete import (
    activate_paid_contract, cancel_contract, contract_for_token, customer_view,
    ensure_details, event, finalize_due_cancellation, get_details,
    pause_contract, resume_contract, revoke_token, rotate_token, skip_delivery,
    token_hash, update_details,
)
from .subscription_policy import Policy, read as read_policy, update as update_policy
from .subscription_purchase import (
    PurchaseAcceptance, PurchaseRequest, accept_purchase, purchase_quote,
)

ContractId = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,100}$")]
_INSERT_TABLES = (
    "subscription_customers", "subscription_contracts", "subscription_cycles",
    "subscription_deliveries", "subscription_payments", "subscription_events",
    "subscription_contract_details", "subscription_delivery_details",
    "subscription_customer_tokens", "subscription_stock_holds",
)
_UPDATE_TABLES = (
    "subscription_contracts", "subscription_cycles", "subscription_deliveries",
    "subscription_contract_details", "subscription_delivery_details",
    "subscription_customer_tokens", "subscription_stock_holds",
)


def complete_ready(cursor):
    if not subscription_schema_ready(cursor):
        return False
    rows = cursor.execute(
        """SELECT c.relname FROM pg_catalog.pg_class c
           JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
           WHERE n.nspname=current_schema() AND c.relkind IN ('r','p')
             AND ((c.relname::text=ANY(%s)
                   AND pg_catalog.has_table_privilege(c.oid,'INSERT'))
                  OR (c.relname::text=ANY(%s)
                      AND pg_catalog.has_table_privilege(c.oid,'UPDATE')))""",
        (list(_INSERT_TABLES), list(_UPDATE_TABLES))).fetchall()
    return {row[0] for row in rows} == set(_INSERT_TABLES)


class Confirmed(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmed: Literal[True]

    @field_validator("confirmed", mode="before")
    @classmethod
    def explicit(cls, value):
        if value is not True:
            raise ValueError("Explicit confirmation required")
        return value


class SkipRequest(Confirmed):
    delivery_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,100}$")
    reason: str = Field(default="", max_length=200)


class PauseRequest(Confirmed):
    mode: Literal["postpone", "cancel_open"] = "postpone"


class PolicyUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")
    policy: Policy


def _private(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Robots-Tag"] = "noindex"


def make_subscription_purchase_router(db, auth, *, purchase_enabled, admin_enabled,
                                      secret, context, moyasar=None):
    """``context(conn)`` returns cfg/products/cities/methods from main.

    ``moyasar`` (optional) provides async create_invoice/verify_invoice
    callables that keep provider credentials and gates in main.
    """
    router = APIRouter()
    purchase_limiter = CheckoutLimiter(limit=60, window=60)
    customer_limiter = CheckoutLimiter(limit=120, window=60)

    def throttle(request, limiter):
        source = request.client.host if request.client else "unknown"
        retry = limiter.check(source)
        if retry:
            raise HTTPException(429, "عدد محاولات كبير؛ حاول لاحقًا",
                                headers={"Retry-After": str(retry)})

    def operate(action, *, write=False):
        try:
            with db() as conn:
                if write:
                    database.begin_write(conn)
                with subscription_read_cursor(conn) as cursor:
                    if not complete_ready(cursor):
                        raise HTTPException(503, "الاشتراكات غير جاهزة حاليًا")
                    return action(conn, cursor)
        except HTTPException:
            raise
        except (ValueError, TypeError, KeyError):
            raise HTTPException(409, "راجع بيانات الاشتراك وحالته ثم أعد المحاولة") from None
        except RuntimeError:
            raise HTTPException(503, "تعذر إتمام العملية حاليًا") from None

    def method_context(conn, method, transfer_account_id=None):
        ctx = context(conn)
        methods = ctx["methods"]
        account = None
        if method == "bank":
            accounts = methods.get("bank_accounts") or []
            account = next((a for a in accounts
                            if a.get("id") == transfer_account_id), None) \
                if transfer_account_id else (accounts[0] if accounts else None)
            if account is None:
                raise ValueError("Bank transfer is not available")
        elif method == "whatsapp" and not methods.get("whatsapp"):
            raise ValueError("WhatsApp confirmation is not available")
        elif method == "moyasar" and not (methods.get("moyasar") and moyasar):
            raise ValueError("Electronic payment is not available")
        return ctx, account

    # -- public purchase ---------------------------------------------------
    @router.get("/api/subscription/purchase/availability")
    def availability(response: Response):
        _private(response)
        if not purchase_enabled():
            return {"ready": False, "methods": []}
        try:
            def action(conn, cursor):
                ctx = context(conn)
                policy = read_policy(conn)["policy"]
                methods = [name for name in ("bank", "whatsapp", "moyasar")
                           if ctx["methods"].get(name) and (name != "moyasar" or moyasar)]
                ready = bool(policy.purchase_ready and ctx["shop_active"] and methods)
                return {"ready": ready, "methods": methods if ready else [],
                        "terms_text": policy.terms_text if ready else "",
                        "skip_policy": policy.skip_policy if ready else ""}
            return operate(action)
        except HTTPException:
            return {"ready": False, "methods": []}

    @router.post("/api/subscription/purchase/quote")
    def quote_purchase(request: PurchaseRequest, http: Request, response: Response):
        _private(response)
        throttle(http, purchase_limiter)
        if not purchase_enabled():
            raise HTTPException(503, "شراء الاشتراكات غير متاح حاليًا")

        def action(conn, cursor):
            ctx, _account = method_context(conn, request.method,
                                           request.transfer_account_id)
            if not ctx["shop_active"]:
                raise ValueError("Shop is not active")
            return purchase_quote(conn, request, ctx["products"], ctx["cities"],
                                  ctx["cfg"], secret())
        return operate(action)

    @router.post("/api/subscription/purchase/accept")
    async def accept(request: PurchaseAcceptance, http: Request, response: Response):
        _private(response)
        throttle(http, purchase_limiter)
        if not purchase_enabled():
            raise HTTPException(503, "شراء الاشتراكات غير متاح حاليًا")

        def action(conn, cursor):
            ctx, account = method_context(conn, request.method,
                                          request.transfer_account_id)
            if not ctx["shop_active"]:
                raise ValueError("Shop is not active")
            result = accept_purchase(conn, cursor, request, ctx["products"],
                                     ctx["cities"], ctx["cfg"], secret(),
                                     transfer_account=account)
            result["_ctx"] = ctx
            result["_account"] = account
            return result

        result = operate(action, write=True)
        ctx = result.pop("_ctx")
        account = result.pop("_account")
        if result["method"] == "bank":
            result["transfer_account"] = account
            result["payment_instructions"] = "حوّل مبلغ الدورة الأولى ثم أكّد التحويل مع المتجر؛ يُفعّل الاشتراك بعد تأكيد الاستلام."
        elif result["method"] == "whatsapp":
            phone = ctx["methods"]["whatsapp"]
            message = (f"مرحبًا، اشتركت في باقة ليف ريف ورقم عقدي {result['contract_id']} "
                       f"والمبلغ المستحق للدورة الأولى {result['total_halalas'] / 100:.2f} ر.س، "
                       "أرغب بتأكيد الدفع.")
            result["whatsapp_url"] = f"https://wa.me/{phone}?text={quote(message)}"
            result["payment_instructions"] = "أكّد الدفع عبر واتساب؛ يُفعّل الاشتراك بعد تأكيد الاستلام."
        elif result["method"] == "moyasar" and not result.get("invoice_url"):
            callback_token = secrets.token_urlsafe(26)

            def store_pending(conn, cursor):
                update_details(cursor, result["contract_id"],
                               invoice_token_hash=token_hash(callback_token))
            operate(store_pending, write=True)
            try:
                invoice = await moyasar.create_invoice(
                    contract_id=result["contract_id"], cycle_id=result["cycle_id"],
                    total_halalas=result["total_halalas"],
                    customer_token=result["customer_token"],
                    callback_token=callback_token)
            except Exception:
                def mark_failed(conn, cursor):
                    event(cursor, result["contract_id"], "moyasar_invoice_setup_failed")
                operate(mark_failed, write=True)
                raise HTTPException(
                    502, "سُجّل الاشتراك وتعذّر تجهيز فاتورة الدفع؛ تواصل مع المتجر ولا تنشئ اشتراكًا جديدًا") from None

            def store_invoice(conn, cursor):
                update_details(cursor, result["contract_id"],
                               invoice_id=invoice["id"], invoice_url=invoice["url"],
                               payment_mode=invoice.get("mode"))
            operate(store_invoice, write=True)
            result["invoice_url"] = invoice["url"]
        if result.get("customer_token"):
            result["customer_url"] = f"/subscription?token={result['customer_token']}"
        return result

    @router.post("/api/subscription/moyasar/callback/{callback_token}")
    async def moyasar_callback(callback_token: str, response: Response):
        _private(response)
        if not moyasar:
            raise HTTPException(404)

        def find(conn, cursor):
            row = cursor.execute(
                "SELECT contract_id,invoice_id FROM subscription_contract_details "
                "WHERE invoice_token_hash=%s", (token_hash(callback_token),)).fetchone()
            if row is None or not row[1]:
                raise HTTPException(404)
            cycle = cursor.execute(
                "SELECT id,due_halalas FROM subscription_cycles WHERE contract_id=%s "
                "AND cycle_index=0", (row[0],)).fetchone()
            return row[0], row[1], cycle
        contract_id, invoice_id, cycle = operate(find)
        # Never trust the callback body: pull the invoice from the provider.
        paid = await moyasar.verify_invoice(invoice_id, cycle[1])
        if not paid:
            return {"received": True, "paid": False}

        def settle(conn, cursor):
            ctx = context(conn)
            record_collection(cursor, cycle[0], f"moyasar-{invoice_id}"[:100],
                              int(cycle[1]), receipt_verified=True)
            try:
                activate_paid_contract(conn, cursor, contract_id, cfg=ctx["cfg"])
            except ValueError:
                event(cursor, contract_id, "activation_pending_after_payment")
            return {"received": True, "paid": True}
        return operate(settle, write=True)

    # -- customer link -----------------------------------------------------
    def customer_contract(cursor, token):
        contract_id = contract_for_token(cursor, token)
        if contract_id is None:
            raise HTTPException(404, "رابط الاشتراك غير صالح")
        return contract_id

    @router.get("/api/subscription/customer/{token}")
    async def customer(token: str, http: Request, response: Response):
        _private(response)
        throttle(http, customer_limiter)
        if not purchase_enabled() and not admin_enabled():
            raise HTTPException(503, "رابط الاشتراك غير متاح حاليًا")

        def action(conn, cursor):
            contract_id = customer_contract(cursor, token)
            ctx = context(conn)
            finalize_due_cancellation(conn, cursor, contract_id)
            view = customer_view(cursor, contract_id, policy=read_policy(conn)["policy"])
            details = get_details(cursor, contract_id) or {}
            view["_invoice"] = (details.get("invoice_id"), details.get("invoice_url"))
            view["_contract_id"] = contract_id
            return view
        view = operate(action, write=True)
        invoice_id, invoice_url = view.pop("_invoice")
        contract_id = view.pop("_contract_id")
        if (view["status"] == "pending" and view["payment_method"] == "moyasar"
                and invoice_id and moyasar):
            cycle = view["cycles"][0] if view["cycles"] else None
            if cycle and await moyasar.verify_invoice(invoice_id, cycle["due_halalas"]):
                def settle(conn, cursor):
                    ctx = context(conn)
                    record_collection(cursor, cycle["id"],
                                      f"moyasar-{invoice_id}"[:100],
                                      int(cycle["due_halalas"]), receipt_verified=True)
                    try:
                        activate_paid_contract(conn, cursor, contract_id, cfg=ctx["cfg"])
                    except ValueError:
                        event(cursor, contract_id, "activation_pending_after_payment")
                    return customer_view(cursor, contract_id,
                                         policy=read_policy(conn)["policy"])
                view = operate(settle, write=True)
            elif invoice_url:
                view["invoice_url"] = invoice_url
        return view

    def customer_action(token, http, response, action):
        _private(response)
        throttle(http, customer_limiter)
        if not purchase_enabled() and not admin_enabled():
            raise HTTPException(503, "رابط الاشتراك غير متاح حاليًا")

        def run(conn, cursor):
            contract_id = customer_contract(cursor, token)
            ctx = context(conn)
            finalize_due_cancellation(conn, cursor, contract_id)
            result = action(conn, cursor, contract_id, ctx)
            result["view"] = customer_view(
                cursor, contract_id, policy=read_policy(conn)["policy"])
            return result
        return operate(run, write=True)

    @router.post("/api/subscription/customer/{token}/skip")
    def customer_skip(token: str, request: SkipRequest, http: Request, response: Response):
        return customer_action(token, http, response, lambda conn, cursor, cid, ctx:
            skip_delivery(conn, cursor, cid, request.delivery_id,
                          policy=read_policy(conn)["policy"], cfg=ctx["cfg"],
                          actor="customer", reason=request.reason))

    @router.post("/api/subscription/customer/{token}/pause")
    def customer_pause(token: str, request: PauseRequest, http: Request, response: Response):
        return customer_action(token, http, response, lambda conn, cursor, cid, ctx:
            pause_contract(conn, cursor, cid, mode=request.mode, actor="customer"))

    @router.post("/api/subscription/customer/{token}/resume")
    def customer_resume(token: str, request: Confirmed, http: Request, response: Response):
        return customer_action(token, http, response, lambda conn, cursor, cid, ctx:
            resume_contract(conn, cursor, cid, cfg=ctx["cfg"], actor="customer"))

    @router.post("/api/subscription/customer/{token}/cancel")
    def customer_cancel(token: str, request: Confirmed, http: Request, response: Response):
        return customer_action(token, http, response, lambda conn, cursor, cid, ctx:
            cancel_contract(conn, cursor, cid, actor="customer"))

    # -- admin completion --------------------------------------------------
    admin = APIRouter(prefix="/api/admin/subscription-complete",
                      dependencies=[Depends(auth)])

    def admin_operate(action, *, write=True):
        if not admin_enabled():
            raise HTTPException(503, "إدارة اكتمال الاشتراكات غير متاحة")
        return operate(action, write=write)

    @admin.get("/policy")
    def policy_read():
        if not admin_enabled():
            raise HTTPException(503, "إدارة اكتمال الاشتراكات غير متاحة")
        with db() as conn:
            doc = read_policy(conn)
            return {"revision": doc["revision"],
                    "policy": doc["policy"].model_dump(),
                    "purchase_ready": doc["policy"].purchase_ready}

    @admin.put("/policy")
    def policy_write(request: PolicyUpdate):
        if not admin_enabled():
            raise HTTPException(503, "إدارة اكتمال الاشتراكات غير متاحة")
        try:
            with db() as conn:
                database.begin_write(conn)
                _before, after = update_policy(conn, request.revision, request.policy)
                return {"revision": after["revision"],
                        "policy": after["policy"].model_dump(),
                        "purchase_ready": after["policy"].purchase_ready}
        except ValueError:
            raise HTTPException(409, "تغيّرت سياسة الاشتراكات؛ حدّثها قبل الحفظ") from None

    @admin.post("/{contract_id}/token/rotate")
    def token_rotate(contract_id: ContractId, request: Confirmed):
        def action(conn, cursor):
            token = rotate_token(cursor, contract_id)
            return {"customer_token": token,
                    "customer_url": f"/subscription?token={token}"}
        return admin_operate(action)

    @admin.post("/{contract_id}/token/revoke")
    def token_revoke(contract_id: ContractId, request: Confirmed):
        def action(conn, cursor):
            revoke_token(cursor, contract_id)
            return {"revoked": True}
        return admin_operate(action)

    @admin.post("/{contract_id}/skip")
    def admin_skip(contract_id: ContractId, request: SkipRequest):
        return admin_operate(lambda conn, cursor: skip_delivery(
            conn, cursor, contract_id, request.delivery_id,
            policy=read_policy(conn)["policy"], cfg=context(conn)["cfg"],
            actor="admin", reason=request.reason))

    @admin.post("/{contract_id}/pause")
    def admin_pause(contract_id: ContractId, request: PauseRequest):
        return admin_operate(lambda conn, cursor: pause_contract(
            conn, cursor, contract_id, mode=request.mode, actor="admin"))

    @admin.post("/{contract_id}/resume")
    def admin_resume(contract_id: ContractId, request: Confirmed):
        return admin_operate(lambda conn, cursor: resume_contract(
            conn, cursor, contract_id, cfg=context(conn)["cfg"], actor="admin"))

    @admin.post("/{contract_id}/cancel")
    def admin_cancel(contract_id: ContractId, request: Confirmed):
        return admin_operate(lambda conn, cursor: cancel_contract(
            conn, cursor, contract_id, actor="admin", immediate=True))

    router.include_router(admin)
    return router
