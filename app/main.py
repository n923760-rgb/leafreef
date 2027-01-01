"""Leaf reef store MVP. Server decides every price, total and payment state."""
import asyncio
import hmac
import hashlib
from html import escape
import json
import os
import re
import secrets
import sqlite3
import time
import uuid
from PIL import Image
from contextlib import contextmanager, asynccontextmanager
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
from typing import Literal
from urllib.parse import quote, urlsplit

import httpx
from . import options as product_options
from . import checkout_rules
from . import transfer_accounts
from .iban import mask_reference, validate_saudi_iban
from . import notifications
from . import coupons
from . import delivery
from . import banners
from . import storefront_appearance, storefront_share, storefront_search, storefront_pages
from . import subscriptions
from .subscription_admin_api import make_subscription_admin_router
from .subscription_enrollment_api import make_subscription_enrollment_router
from .subscription_activation_api import make_subscription_activation_router
from .subscription_collection_api import make_subscription_collection_router
from .subscription_renewal_api import make_subscription_renewal_router
from .subscription_status_api import make_subscription_status_router
from .subscription_delivery_api import make_subscription_delivery_router
from .subscription_purchase_api import make_subscription_purchase_router
from . import subscription_complete, subscription_policy
from . import media_upload
from . import media_paths
from . import csrf
from . import admin_auth
from . import operations
from . import reports
from . import database
from .admin_security import AdminLoginLimiter, CheckoutLimiter, validate_forwarded_allow_ips
from fastapi import Depends, FastAPI, HTTPException, Request, UploadFile, File
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.security import HTTPBasic
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.gzip import GZipMiddleware
from pydantic import BaseModel, Field, field_validator, model_validator
import mimetypes

mimetypes.add_type('font/woff2', '.woff2')
mimetypes.add_type('image/webp', '.webp')

ROOT = Path(__file__).resolve().parent
DB_PATH = Path(os.getenv('LEAFREEF_DB', str(ROOT.parent / 'data' / 'leafreef.db')))
DB_BACKEND = os.getenv('LEAFREEF_DB_BACKEND', 'sqlite')
DATABASE_URL = os.getenv('LEAFREEF_DATABASE_URL', '')
PG_SCHEMA = os.getenv('LEAFREEF_PG_SCHEMA', 'leafreef_import')
MEDIA_PATH = Path(os.getenv('LEAFREEF_MEDIA', str(DB_PATH.parent / 'media')))
MAX_UPLOAD_BYTES = 3 * 1024 * 1024
# A saved WebP is re-encoded from a <=3 MiB source; keep a bounded read.
MAX_MEDIA_BYTES = MAX_UPLOAD_BYTES * 2
# JSON payloads are small form/config documents; uploads use multipart with
# their own 3 MiB cap. 256 KiB is far above any legitimate JSON body.
MAX_JSON_BODY_BYTES = 256 * 1024
Image.MAX_IMAGE_PIXELS = 8_000_000
PUBLIC_URL = os.getenv('PUBLIC_URL', '').rstrip('/')
PAYMENT_KEY = os.getenv('MOYASAR_SECRET_KEY', '')
ALLOW_LIVE_PAYMENTS = os.getenv('LEAFREEF_ALLOW_LIVE_PAYMENTS', '0') == '1'
# Second release gate: even an admin cannot open checkout in a staging deployment.
ALLOW_CHECKOUT = os.getenv('LEAFREEF_ALLOW_CHECKOUT', '0') == '1'
ADMIN_USER = os.getenv('ADMIN_USER', 'leafreef-admin')
ADMIN_PASS = os.getenv('ADMIN_PASSWORD', '')
PAYMENTS_API = 'https://api.moyasar.com/v1'

@asynccontextmanager
async def lifespan(application):
    if len(ADMIN_PASS) < 16 or ADMIN_PASS == 'CHANGE_THIS_TO_A_RANDOM_32_CHAR_STRING':
        raise RuntimeError('Set a unique strong ADMIN_PASSWORD (at least 16 characters) in .env')
    if PAYMENT_KEY.startswith('sk_live_') and not ALLOW_LIVE_PAYMENTS:
        raise RuntimeError('Live payments are disabled: explicit LEAFREEF_ALLOW_LIVE_PAYMENTS=1 required')
    if PUBLIC_URL and not PUBLIC_URL.startswith('https://') and not PUBLIC_URL.startswith('http://localhost'):
        raise RuntimeError('PUBLIC_URL must be HTTPS outside localhost')
    validate_forwarded_allow_ips(os.getenv('FORWARDED_ALLOW_IPS','127.0.0.1'))
    start_db()
    # Reservation expiry runs inside the app (no external cron assumed);
    # safe entry points also sweep opportunistically. See
    # RESERVATION_LIMITS_AR.md for the mechanism and its limits.
    expiry_task = asyncio.create_task(_reservation_expiry_loop())
    try:
        yield
    finally:
        expiry_task.cancel()


app = FastAPI(title='Leaf reef Shop', docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
# Compress text responses (CSS/JS/HTML) when the client supports it; already
# compressed media and WebP are excluded by the middleware defaults.
app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=6)
basic = HTTPBasic(auto_error=False)
admin_login_limiter = AdminLoginLimiter()

# Stateless, short-lived CSRF token for authenticated admin mutations. Browser
# requests carry an Origin (checked in the middleware); requests without an
# Origin header (non-browser API clients) must present this token. The policy
# itself lives in app/csrf.py so its lifecycle is testable without FastAPI.
CSRF_WINDOW_SECONDS = csrf.WINDOW_SECONDS


def admin_secret() -> str:
    """Server-side secret for sessions/TOTP encryption (never stored)."""
    return os.getenv('LEAFREEF_ADMIN_SECRET') or ADMIN_PASS


def _session_payload(request: Request):
    return admin_auth.verify_session(
        admin_secret(), request.cookies.get(admin_auth.SESSION_COOKIE, ''))


def csrf_token(subject: str = '') -> str:
    return csrf.issue(ADMIN_PASS, subject=subject)[0]


def csrf_token_expiry(subject: str = '') -> tuple[str, int]:
    """Return the current token and the seconds until it stops validating."""
    return csrf.issue(ADMIN_PASS, subject=subject)


def _csrf_token_valid(token: str, subject: str = '') -> bool:
    return csrf.validate(ADMIN_PASS, token, subject=subject)


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def delivery_now():
    """Clock seam for delivery cutoff/horizon decisions (Riyadh rules)."""
    return datetime.now(timezone.utc)


@contextmanager
def db(*, read_only=False):
    # read_only is a PostgreSQL rollback-instead-of-commit hint for pure
    # read sweeps; SQLite simply commits the (write-free) transaction.
    database.validate_preview(DB_BACKEND,DATABASE_URL,PG_SCHEMA,ALLOW_CHECKOUT,ALLOW_LIVE_PAYMENTS,PAYMENT_KEY)
    connection = database.postgres_database(DATABASE_URL,PG_SCHEMA,read_only=read_only) if DB_BACKEND in database.POSTGRES_BACKENDS else database.sqlite_database(DB_PATH)
    with connection as conn:
        yield conn


def start_db():
    if DB_BACKEND in database.POSTGRES_BACKENDS:
        with db() as conn:database.verify_preview_schema(conn,backend=DB_BACKEND)
        return
    with db() as conn:
        conn.execute('PRAGMA journal_mode=WAL')
        conn.executescript('''
        CREATE TABLE IF NOT EXISTS categories (id TEXT PRIMARY KEY, name TEXT NOT NULL, emoji TEXT NOT NULL, description TEXT NOT NULL, sort INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS products (id TEXT PRIMARY KEY, cat TEXT NOT NULL REFERENCES categories(id), name TEXT NOT NULL, weight INTEGER NOT NULL CHECK(weight>0), unit TEXT NOT NULL, price_halalas INTEGER CHECK(price_halalas IS NULL OR price_halalas>=0), image TEXT, emoji TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 0 CHECK(enabled IN (0,1)), sort INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS zones (id TEXT PRIMARY KEY, city TEXT NOT NULL, district TEXT NOT NULL, fee_halalas INTEGER NOT NULL CHECK(fee_halalas>=0), enabled INTEGER NOT NULL DEFAULT 0 CHECK(enabled IN (0,1)), UNIQUE(city,district));
        CREATE TABLE IF NOT EXISTS config (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS orders (id TEXT PRIMARY KEY, token TEXT UNIQUE NOT NULL, created TEXT NOT NULL, customer TEXT NOT NULL, phone TEXT NOT NULL, zone_id TEXT NOT NULL REFERENCES zones(id), district TEXT NOT NULL, address TEXT NOT NULL, notes TEXT NOT NULL, items_json TEXT NOT NULL, subtotal INTEGER NOT NULL CHECK(subtotal>=0), shipping INTEGER NOT NULL CHECK(shipping>=0), total INTEGER NOT NULL CHECK(total>=0), method TEXT NOT NULL CHECK(method IN ('whatsapp','bank','moyasar')), payment_status TEXT NOT NULL CHECK(payment_status IN ('awaiting_payment','payment_setup_failed','awaiting_transfer','awaiting_confirmation','paid','test_paid','refunded','expired','canceled')), fulfilment_status TEXT NOT NULL DEFAULT 'new' CHECK(fulfilment_status IN ('new','accepted','preparing','delivering','delivered','canceled')), invoice_id TEXT, invoice_url TEXT, invoice_token TEXT UNIQUE);
        CREATE INDEX IF NOT EXISTS idx_orders_created ON orders(created DESC);
        CREATE TABLE IF NOT EXISTS order_events (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          order_id TEXT NOT NULL REFERENCES orders(id),
          created TEXT NOT NULL,
          event_type TEXT NOT NULL,
          previous TEXT NOT NULL,
          current TEXT NOT NULL,
          note TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_order_events_order ON order_events(order_id,id);
        CREATE INDEX IF NOT EXISTS idx_order_events_event_current ON order_events(event_type,current);
        CREATE TABLE IF NOT EXISTS audit_log (id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT NOT NULL, action TEXT NOT NULL, target TEXT NOT NULL, before_json TEXT, after_json TEXT);
        ''')
        category_cols = {row['name'] for row in conn.execute('PRAGMA table_info(categories)')}
        if 'enabled' not in category_cols:
            conn.execute('ALTER TABLE categories ADD COLUMN enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1))')
        # Non-destructive additive migration for databases created by V3.
        existing_cols = {row['name'] for row in conn.execute('PRAGMA table_info(products)')}
        for col, decl in (('description', "TEXT NOT NULL DEFAULT ''"), ('archived', 'INTEGER NOT NULL DEFAULT 0 CHECK(archived IN (0,1))'), ('price_approved', 'INTEGER NOT NULL DEFAULT 0 CHECK(price_approved IN (0,1))'), ('updated_at', "TEXT NOT NULL DEFAULT ''")):
            if col not in existing_cols:
                conn.execute(f'ALTER TABLE products ADD COLUMN {col} {decl}')
        order_cols = {row['name'] for row in conn.execute('PRAGMA table_info(orders)')}
        for col, decl in (('review_due_at', 'TEXT'), ('admin_note', "TEXT NOT NULL DEFAULT ''"), ('delivered_at', 'TEXT'), ('payment_mode', 'TEXT'), ('reservation_expires_at', 'TEXT'), ('reservation_expiry_retry_at', 'TEXT'), ('phone_normalized', 'TEXT'), ('delivery_date', 'TEXT'), ('delivery_window_start', 'TEXT'), ('delivery_window_end', 'TEXT'), ('delivery_city', 'TEXT'), ('payment_id', 'TEXT'), ('refund_status', "TEXT CHECK(refund_status IS NULL OR refund_status IN ('partial','processing','refunded'))"), ('refunded_halalas', 'INTEGER NOT NULL DEFAULT 0 CHECK(refunded_halalas>=0 AND refunded_halalas<=total)'), ('refund_pending_halalas', 'INTEGER NOT NULL DEFAULT 0 CHECK(refund_pending_halalas>=0 AND refund_pending_halalas<=total)'), ('refund_claimed_at', 'TEXT'), ('created_epoch_us', 'INTEGER'), ('delivered_epoch_us', 'INTEGER')):
            if col not in order_cols:
                conn.execute(f'ALTER TABLE orders ADD COLUMN {col} {decl}')
        conn.execute('CREATE INDEX IF NOT EXISTS idx_orders_phone_created ON orders(phone_normalized, created DESC)')
        conn.execute('CREATE INDEX IF NOT EXISTS idx_orders_reservation_expiry ON orders(reservation_expires_at)')
        conn.execute('CREATE INDEX IF NOT EXISTS idx_orders_delivery_slot ON orders(delivery_city, delivery_date)')
        # Migration-008 indexes (query-confirmed): operations summary by
        # epoch/status, catalog by category, reports by action/event time.
        conn.execute('CREATE INDEX IF NOT EXISTS idx_orders_created_epoch ON orders(created_epoch_us)')
        conn.execute('CREATE INDEX IF NOT EXISTS idx_orders_status_created ON orders(fulfilment_status, payment_status, created DESC)')
        conn.execute('CREATE INDEX IF NOT EXISTS idx_products_cat_enabled ON products(cat, enabled, archived, sort)')
        conn.execute('CREATE INDEX IF NOT EXISTS idx_audit_log_action_created ON audit_log(action, created)')
        conn.execute('CREATE INDEX IF NOT EXISTS idx_order_events_type_created ON order_events(event_type, created)')
        # UNIQUE(city,district) for existing databases, without breaking
        # boot on legacy duplicates: fall back to a plain index and let
        # the app-level duplicate guard keep rejecting new duplicates
        # until an operator dedupes (PostgreSQL 008 fails safe instead).
        try:
            conn.execute('CREATE UNIQUE INDEX IF NOT EXISTS idx_zones_city_district_unique ON zones(city, district)')
        except sqlite3.IntegrityError:
            conn.execute('CREATE INDEX IF NOT EXISTS idx_zones_city_district ON zones(city, district)')
        # Backfill the canonical phone for orders saved before it existed;
        # unparseable legacy values stay NULL and simply miss phone limits.
        for row in conn.execute("SELECT id, phone FROM orders WHERE phone_normalized IS NULL OR phone_normalized=''").fetchall():
            normalized = normalize_phone(row['phone'])
            if normalized:
                conn.execute('UPDATE orders SET phone_normalized=? WHERE id=?', (normalized, row['id']))
        operations.backfill_order_epochs(conn)
        product_options.init_schema(conn)
        conn.execute('CREATE INDEX IF NOT EXISTS idx_stock_reservations_product ON stock_reservations(product_id, variant_id, state)')
        admin_auth.init_schema(conn)
        transfer_accounts.init_schema(conn)
        conn.execute('CREATE TABLE IF NOT EXISTS product_create_requests (request_key TEXT PRIMARY KEY, product_id TEXT NOT NULL REFERENCES products(id))')
        conn.execute('CREATE TABLE IF NOT EXISTS checkout_requests (request_key TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, order_id TEXT NOT NULL REFERENCES orders(id))')
        # Legacy V3 sample prices must be approved again before products can be sold.
        # Explicit products sell configured packages, so an unapproved base price must
        # not disable them: legacy compatibility is limited to package_mode
        # legacy/absent. Explicit rows stay enabled even when not purchasable.
        for row in conn.execute("SELECT id, options_json FROM products WHERE enabled!=0 AND price_approved=0").fetchall():
            mode = product_options.read_options({'options_json': row['options_json']}).get('package_mode')
            if mode != 'explicit':
                conn.execute('UPDATE products SET enabled=0 WHERE id=?', (row['id'],))
        count = conn.execute('SELECT COUNT(*) FROM products').fetchone()[0]
        if not count:
            seed = json.loads((ROOT / 'seed.json').read_text())
            for ix, c in enumerate(seed['categories']):
                conn.execute('INSERT INTO categories (id,name,emoji,description,sort) VALUES (?,?,?,?,?)', (c['id'], c['name'], c['emoji'], c['description'], ix))
            for ix, p in enumerate(seed['products']):
                # Prices are samples from V2, but NO product and NO shop is enabled at first boot.
                conn.execute('''INSERT INTO products (id,cat,name,weight,unit,price_halalas,image,emoji,enabled,sort,description,archived,updated_at,price_approved)
                              VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                             (p['id'], p['cat'], p['name'], p['weight'], p['unit'], None, p['image'], p['emoji'], 0, ix, '', 0, utc_now(), 0))
        defaults = {'announcement_text':'', 'announcement_enabled':'0', 'shop_active':'0', 'whatsapp':'', 'bank_name':'', 'bank_iban':'', 'bank_owner':'', 'bank_active':'0', 'whatsapp_active':'1', 'moyasar_active':'0', 'shipping_note':'رسوم التوصيل حسب الحي', 'minimum_halalas':'0','pending_review_minutes':'0', **{key: str(value) for key, value in RESERVATION_SETTING_DEFAULTS.items()}}
        for key, val in defaults.items():
            conn.execute('INSERT INTO config (key,value) VALUES (?,?) ON CONFLICT(key) DO NOTHING', (key, val))
        transfer_accounts.migrate_legacy(conn)



def config(conn):
    return {r['key']:r['value'] for r in conn.execute('SELECT key,value FROM config')}


# Owner-approved reservation/limit numbers (2026-12-28). Every value is
# adjustable from admin settings; these are only the defaults, also used
# when an existing PostgreSQL config has no rows for them yet.
RESERVATION_SETTING_DEFAULTS = {
    'reservation_expiry_moyasar_minutes': 30,
    'reservation_expiry_bank_minutes': 180,
    'reservation_expiry_whatsapp_minutes': 120,
    'max_active_unpaid_orders_per_phone': 2,
    'max_orders_per_phone_per_day': 5,
}
# Payment states that still hold a stock/coupon reservation without a
# confirmed payment. Paid/test-paid/refunded never expire automatically.
UNPAID_PAYMENT_STATUSES = ('awaiting_payment', 'payment_setup_failed',
                           'awaiting_transfer', 'awaiting_confirmation',
                           'expired', 'canceled')
# A Moyasar order whose provider state cannot be proven is retried after
# this backoff instead of being guessed at on every sweep.
RESERVATION_EXPIRY_RETRY_MINUTES = 15
RESERVATION_SWEEP_INTERVAL_SECONDS = 60
RIYADH = ZoneInfo('Asia/Riyadh')


def reservation_settings(cfg):
    settings = {}
    for key, default in RESERVATION_SETTING_DEFAULTS.items():
        try:
            value = int(cfg.get(key, default))
        except (TypeError, ValueError):
            value = default
        settings[key] = value if 1 <= value <= 10080 else default
    return settings


def normalize_phone(value):
    """Canonical Saudi mobile (9665xxxxxxxx) or None.

    Accepts every format checkout historically accepted (05..., 9665...,
    with spaces, '+' or '-') plus 00966 and Arabic-Indic digits, so the
    per-phone limits cannot be dodged by reformatting the same number.
    """
    text = str(value or '').translate(str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹',
                                                     '01234567890123456789'))
    digits = re.sub(r'[\s\-()]', '', text)
    if digits.startswith('+'):
        digits = digits[1:]
    if digits.startswith('00966'):
        digits = digits[2:]
    if re.fullmatch(r'05\d{8}', digits):
        digits = '966' + digits[1:]
    return digits if re.fullmatch(r'9665\d{8}', digits) else None


def reservation_deadline(method, cfg, now=None):
    minutes = reservation_settings(cfg)[f'reservation_expiry_{method}_minutes']
    return ((now or datetime.now(timezone.utc)) + timedelta(minutes=minutes)).isoformat()


def _row_value(row, key):
    try:
        return row[key]
    except (KeyError, IndexError, TypeError):
        return None


def public_reservation_expires_at(row):
    """Deadline shown to the customer, only while expiry can still apply.

    Paid orders and orders the owner has accepted (fulfilment beyond
    'new') are confirmed and never expire, so they show no deadline.
    """
    if _row_value(row, 'fulfilment_status') != 'new':
        return None
    if _row_value(row, 'payment_status') not in UNPAID_PAYMENT_STATUSES:
        return None
    return _row_value(row, 'reservation_expires_at')


def riyadh_day_bounds_utc(now=None):
    """[start, end) of the current Asia/Riyadh calendar day, in UTC."""
    local = (now or datetime.now(timezone.utc)).astimezone(RIYADH)
    start = local.replace(hour=0, minute=0, second=0, microsecond=0)
    return (start.astimezone(timezone.utc).isoformat(),
            (start + timedelta(days=1)).astimezone(timezone.utc).isoformat())


def enforce_phone_limits(conn, phone_normalized, cfg, now=None):
    """Per-phone caps, checked inside the order-creation transaction.

    SQLite BEGIN IMMEDIATE and the PostgreSQL advisory lock serialize
    checkout, so concurrent submits cannot both pass these counts.
    'Today' is the Asia/Riyadh calendar day; cancelled/expired orders
    still count toward the daily total, but not toward active unpaid.
    """
    settings = reservation_settings(cfg)
    placeholders = ','.join('?' for _ in UNPAID_PAYMENT_STATUSES)
    active = conn.execute(
        'SELECT COUNT(*) FROM orders WHERE phone_normalized=? '
        "AND fulfilment_status IN ('new','accepted','preparing','delivering') "
        f'AND payment_status IN ({placeholders})',
        (phone_normalized, *UNPAID_PAYMENT_STATUSES)).fetchone()[0]
    if active >= settings['max_active_unpaid_orders_per_phone']:
        raise HTTPException(409, 'لديك طلبات غير مدفوعة نشطة بالحد المسموح لهذا الرقم؛ '
                                 'أكمل دفعها أو تواصل مع المتجر قبل إنشاء طلب جديد')
    start, end = riyadh_day_bounds_utc(now)
    today = conn.execute(
        'SELECT COUNT(*) FROM orders WHERE phone_normalized=? AND created>=? AND created<?',
        (phone_normalized, start, end)).fetchone()[0]
    if today >= settings['max_orders_per_phone_per_day']:
        raise HTTPException(409, 'وصلت إلى الحد الأقصى لطلبات هذا الرقم اليوم؛ '
                                 'تواصل مع المتجر إن احتجت طلبًا إضافيًا')


def _request_ip(request: Request) -> str:
    # Uvicorn alone may interpret forwarding headers from configured trusted
    # IPs. Never read X-Forwarded-For/X-Real-IP directly in the application.
    return request.client.host if request.client else 'unknown'


def _identity_from_session(request: Request):
    """Resolve a signed session cookie to a live identity, or None.

    Individual accounts are re-read from the database on every request so
    disabling a user or changing their role takes effect immediately,
    not at session expiry. The environment bootstrap account (uid 'env')
    has no row; it is the documented break-glass owner.
    """
    payload = _session_payload(request)
    if not payload:
        return None
    if payload.get('uid') == 'env':
        if payload.get('u') != ADMIN_USER:
            return None
        return {'user_id': 'env', 'username': ADMIN_USER, 'role': 'owner',
                'bootstrap': True, 'sid': payload['sid']}
    with db() as conn:
        row = conn.execute(
            'SELECT id,username,role,enabled,totp_enabled,session_version FROM admin_users WHERE id=?',
            (payload.get('uid'),)).fetchone()
    if (not row or not row['enabled'] or row['username'] != payload.get('u')
            or int(row['session_version'] or 0) != int(payload.get('sv') or 0)):
        return None
    return {'user_id': row['id'], 'username': row['username'],
            'role': row['role'], 'bootstrap': False, 'sid': payload['sid'],
            'totp_enabled': bool(row['totp_enabled'])}


async def auth(request: Request):
    """Authenticate an admin request: signed session, else Basic bootstrap.

    Basic is kept only for the environment account (bootstrap/break-glass
    owner) and can be switched off with LEAFREEF_DISABLE_BASIC_AUTH=1 once
    individual owner accounts exist. Role policy is enforced here for
    every admin route, including the subscription routers that share
    this dependency.
    """
    source = _request_ip(request)
    identity = _identity_from_session(request)
    if identity is None:
        try:
            credentials = await basic(request)
        except HTTPException as error:
            if error.status_code != 401:
                raise
            credentials = None
        username = credentials.username if credentials else ''
        password = credentials.password if credentials else ''
        # Evaluate both comparisons, including for missing/malformed credentials.
        user_ok = hmac.compare_digest(username.encode(), ADMIN_USER.encode())
        password_ok = hmac.compare_digest(password.encode(), ADMIN_PASS.encode())
        valid = (credentials is not None and user_ok and password_ok
                 and os.getenv('LEAFREEF_DISABLE_BASIC_AUTH', '0') != '1')
        retry = admin_login_limiter.attempt(source, valid)
        if retry:
            raise HTTPException(429, 'محاولات دخول متكررة؛ انتظر ثم أعد المحاولة',
                                headers={'Retry-After': str(retry)})
        if not valid:
            raise HTTPException(401, 'غير مصرح',
                                headers={'WWW-Authenticate': 'Basic realm="Leafreef Administration"'})
        identity = {'user_id': 'env', 'username': ADMIN_USER, 'role': 'owner',
                    'bootstrap': True, 'sid': ''}
    admin_auth.set_actor(identity['username'], source)
    request.state.identity = identity
    if not admin_auth.role_allows(identity['role'], request.method,
                                  request.url.path):
        raise HTTPException(403, 'صلاحيات حسابك لا تسمح بهذا الإجراء')
    return identity


# Explicit opt-in, independent of storefront offers, checkout and payment gates.
app.include_router(make_subscription_admin_router(db, auth, lambda: (
    DB_BACKEND in database.POSTGRES_BACKENDS
    and os.getenv('LEAFREEF_ALLOW_SUBSCRIPTION_ADMIN_READ', '0') == '1'
)))


def apply_security_headers(req: Request, resp):
    path = req.url.path
    private = (path.startswith(('/admin', '/api/'))
               or (path.startswith('/static/') and path.endswith('.html'))
               or path in {'/status', '/subscription', '/my-orders'})
    resp.headers['X-Content-Type-Options'] = 'nosniff'
    resp.headers['Referrer-Policy'] = 'no-referrer' if path in {'/status', '/subscription', '/my-orders', '/static/status.html', '/static/subscription.html', '/static/my-orders.html'} else 'strict-origin-when-cross-origin'
    resp.headers['X-Frame-Options'] = 'DENY'
    resp.headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'
    # Enforcing CSP: no inline script/style anywhere (JSON-LD data blocks
    # are not executable and are not blocked by script-src). blob: covers
    # admin image-upload previews (URL.createObjectURL); data: covers
    # CSS mask/background SVGs in admin.css and storefront assets.
    resp.headers['Content-Security-Policy'] = "default-src 'self'; img-src 'self' data: blob:; style-src 'self'; script-src 'self'; font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'"
    if private or path == '/static/index.html':
        resp.headers['X-Robots-Tag'] = 'noindex'
    if private:
        cache_control = 'no-store'
    elif path.startswith('/static/') and not path.endswith('.html'):
        if re.search(r'(?:^|&)v=[A-Za-z0-9_.-]+(?:&|$)', req.url.query):
            cache_control = 'public, max-age=31536000, immutable'
        elif path.startswith('/static/fonts/'):
            cache_control = 'public, max-age=2592000'
        else:
            cache_control = 'public, max-age=604800'
    else:
        cache_control = 'public, max-age=300'
    resp.headers['Cache-Control'] = cache_control
    return resp


@app.exception_handler(StarletteHTTPException)
async def storefront_http_error(request: Request, exc: StarletteHTTPException):
    path = request.url.path
    if (exc.status_code == 404 and request.method in {'GET', 'HEAD'}
            and not path.startswith(('/api/', '/static/', '/media/'))
            and not path.endswith(('.xml', '.txt', '.json'))):
        html = (ROOT / 'static/not-found.html').read_text(encoding='utf-8')
        return HTMLResponse(html, status_code=404)
    return JSONResponse({'detail': exc.detail}, status_code=exc.status_code, headers=exc.headers)


class JsonBodyLimitMiddleware:
    """Streaming 256 KiB cap on JSON request bodies (pure ASGI).

    Counts bytes as they arrive, so a chunked body without Content-Length
    cannot bypass the cap the way a header-only check allowed. Reading
    stops as soon as the cap is exceeded and the client gets 413 before
    routing/parsing; bodies within the cap are replayed downstream
    unchanged. Multipart uploads are not JSON and keep their own 3 MiB
    cap in the upload handler. Added after the http middleware below, so
    it wraps it (last added = outermost).
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get('type') != 'http' or scope.get('method') not in {'POST', 'PUT', 'PATCH'}:
            await self.app(scope, receive, send)
            return
        headers = {k.decode('latin-1').lower(): v.decode('latin-1')
                   for k, v in scope.get('headers', [])}
        if 'application/json' not in headers.get('content-type', '').lower():
            await self.app(scope, receive, send)
            return
        buffered = []
        total = 0
        while True:
            message = await receive()
            if message['type'] == 'http.disconnect':
                return
            if message['type'] != 'http.request':
                buffered.append(message)
                continue
            total += len(message.get('body', b''))
            if total > MAX_JSON_BODY_BYTES:
                response = apply_security_headers(
                    Request(scope),
                    JSONResponse({'detail': 'حجم الطلب أكبر من الحد المسموح'},
                                 status_code=413))
                await response(scope, receive, send)
                return
            buffered.append(message)
            if not message.get('more_body'):
                break
        replay = iter(buffered)

        async def replay_receive():
            try:
                return next(replay)
            except StopIteration:
                return await receive()

        await self.app(scope, replay_receive, send)


@app.middleware('http')
async def security_headers(req: Request, call_next):
    # Oversized JSON is rejected by JsonBodyLimitMiddleware (streaming).
    if req.url.path.startswith('/api/admin/') and req.method in {'POST', 'PUT', 'PATCH', 'DELETE'}:
        # Browser fetch metadata is unambiguous: an admin mutation is never
        # legitimate from a cross-site or same-site (subdomain) context.
        if not csrf.site_allowed(req.headers.get('sec-fetch-site')):
            return apply_security_headers(req, JSONResponse({'detail': 'مصدر الطلب غير مسموح'}, status_code=403))
        origin = req.headers.get('origin')
        if origin is not None and not csrf.same_origin(
            origin,
            request_scheme=req.url.scheme,
            request_host=req.headers.get('host', ''),
            public_url=PUBLIC_URL,
        ):
            return apply_security_headers(req, JSONResponse({'detail': 'مصدر الطلب غير مسموح'}, status_code=403))
        # Session-cookie mutations always need a token bound to that
        # session (the cookie is ambient authority, unlike Basic). The
        # login endpoint itself has no session yet and relies on the
        # Origin/fetch-metadata checks above. Basic/non-browser clients
        # without an Origin keep the legacy unbound token requirement.
        session = _session_payload(req)
        if req.url.path == '/api/admin/login':
            pass
        elif session is not None:
            if not _csrf_token_valid(req.headers.get('x-csrf-token', ''),
                                     subject=session['sid']):
                return apply_security_headers(req, JSONResponse(
                    {'detail': 'مطلوب رمز CSRF'}, status_code=403,
                    headers={'X-Leafreef-CSRF-Error': 'token-required'},
                ))
        elif origin is None:
            if not _csrf_token_valid(req.headers.get('x-csrf-token', '')):
                return apply_security_headers(req, JSONResponse(
                    {'detail': 'مطلوب رمز CSRF'}, status_code=403,
                    headers={'X-Leafreef-CSRF-Error': 'token-required'},
                ))
    if req.method == 'HEAD':
        req.scope['method'] = 'GET'
        resp = await call_next(req)
        headers = {k: v for k, v in resp.headers.items() if k.lower() not in {'content-length', 'content-encoding'}}
        return apply_security_headers(req, Response(status_code=resp.status_code, headers=headers))
    return apply_security_headers(req, await call_next(req))


app.add_middleware(JsonBodyLimitMiddleware)


ANNOUNCEMENT_CODE = re.compile(
    r'(?:^|\s)(?:كود(?:\s+(?:الخصم|خصم))?|رمز(?:\s+الخصم)?)(?:\s*[:：]\s*|\s+)([A-Z0-9_-]{3,32})(?![A-Z0-9_-])', re.I)


def storefront_url():
    """Use the configured storefront origin rather than a request header."""
    try:
        public = urlsplit(PUBLIC_URL)
        if (public.scheme == 'https' and public.hostname and not public.username
                and not public.password and not public.path and not public.query and not public.fragment):
            return public.geturl() + '/'
    except ValueError:
        pass
    return ''


@app.get('/')
def home(product: str | None = None):
    url = storefront_url()
    share_product = None
    announcement = ''
    try:
        with db() as conn:
            if url and ALLOW_CHECKOUT and product and len(product) <= 40:
                try:
                    share_product = storefront_share.published_product(conn, product, archived_category_ids(conn))
                except (sqlite3.Error, RuntimeError):
                    share_product = None
            # One config read renders the announcement bar server-side so it
            # reserves its space before the catalog fetch finishes (CLS).
            try:
                cfg = config(conn)
                announcement = cfg.get('announcement_text', '').strip() if cfg.get('announcement_enabled') == '1' else ''
            except (sqlite3.Error, RuntimeError):
                announcement = ''
    except (sqlite3.Error, RuntimeError):
        # Keep the storefront and its catalog retry available during data outages.
        share_product = None
        announcement = ''
    metadata = storefront_share.metadata(url, indexable=ALLOW_CHECKOUT, product=share_product)
    if url and ALLOW_CHECKOUT:
        metadata += '\n' + storefront_share.site_jsonld(url)
    html = (ROOT/'static/index.html').read_text(encoding='utf-8')
    if announcement:
        markup = escape(announcement)
        match = ANNOUNCEMENT_CODE.search(announcement)
        if match:
            code = match.group(1)
            start = match.start(1)
            markup = (escape(announcement[:start]) + f'<bdi class="announcementCode" dir="ltr">{escape(code)}</bdi>'
                      + escape(announcement[start + len(code):]))
        html = html.replace('<aside id="storeAnnouncement" class="storeAnnouncement" hidden aria-label="إعلان">',
                            '<aside id="storeAnnouncement" class="storeAnnouncement" aria-label="إعلان">', 1)
        # No inline style for the ticker duration (enforcing CSP): the CSS
        # default applies until shop.js sets --announcement-duration via
        # CSSOM once the catalog loads.
        html = html.replace('<span id="announcementText" class="announcementMessage" dir="rtl"></span>',
                            f'<span id="announcementText" class="announcementMessage" dir="rtl">{markup}</span>', 1)
        html = html.replace('<span id="announcementCopy" class="announcementMessage" dir="rtl" aria-hidden="true"></span>',
                            f'<span id="announcementCopy" class="announcementMessage" dir="rtl" aria-hidden="true">{markup}</span>', 1)
    return HTMLResponse(html.replace('<!-- storefront-public-metadata -->', metadata, 1))


def _storefront_catalog_page(title: str, description: str, canonical_path: str, metadata: str):
    html = (ROOT/'static/index.html').read_text(encoding='utf-8')
    html = re.sub(r'<title>.*?</title>', lambda _: f'<title>{escape(title)}</title>', html, count=1, flags=re.S)
    html = html.replace('<!-- storefront-public-metadata -->', metadata, 1)
    return HTMLResponse(html)


@app.get('/product/{product_id}')
def product_detail_page(product_id: str):
    if not re.fullmatch(r'[A-Za-z0-9_-]{3,40}', product_id):
        raise HTTPException(404, 'المنتج غير متاح')
    url = storefront_url()
    product = None
    contact_url = None
    try:
        with db() as conn:
            product = storefront_share.published_product(conn, product_id, archived_category_ids(conn))
            if product is not None:
                try:
                    wa = conn.execute("SELECT value FROM config WHERE key='whatsapp'").fetchone()
                    active = conn.execute("SELECT value FROM config WHERE key='whatsapp_active'").fetchone()
                    if wa and active and str(active[0]) == '1' and re.fullmatch(r'9665[0-9]{8}', str(wa[0])):
                        contact_url = 'https://wa.me/' + str(wa[0])
                except (sqlite3.Error, RuntimeError):
                    contact_url = None
    except (sqlite3.Error, RuntimeError):
        product = None
    if product is None:
        raise HTTPException(404, 'المنتج غير متاح')
    canonical = f'{url}product/{product_id}' if url else None
    metadata = storefront_share.metadata(url, indexable=ALLOW_CHECKOUT, product=product, canonical_url=canonical)
    if url and ALLOW_CHECKOUT:
        product_schema = storefront_share.product_jsonld(url, product)
        if product_schema:
            metadata += '\n' + product_schema
    name = ' '.join(product['name'].split())
    title = f'{name} | ليف ريف'
    description = ' '.join((product['description'] or '').split()) or storefront_share.DEFAULT_DESCRIPTION
    html = (ROOT/'static/product.html').read_text(encoding='utf-8')
    html = re.sub(r'<title>.*?</title>', lambda _: f'<title>{escape(title)}</title>', html, count=1, flags=re.S)
    html = re.sub(r'<meta name="description" content="[^"]*">',
                  lambda _: f'<meta name="description" content="{escape(description, quote=True)}">', html, count=1)
    fallback = storefront_share.product_noscript(product, contact_url=contact_url)
    html = html.replace('<!-- product-ssr -->', f'<noscript>{fallback}</noscript>' if fallback else '', 1)
    return HTMLResponse(html.replace('<!-- storefront-public-metadata -->', metadata, 1))


@app.get('/category/{category_id}')
def category_page(category_id: str):
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,40}', category_id):
        raise HTTPException(404, 'القسم غير متاح')
    url = storefront_url()
    category = None
    has_products = False
    try:
        with db() as conn:
            row = conn.execute('SELECT id,name,description FROM categories WHERE id=? AND enabled=1', (category_id,)).fetchone()
            if row and category_id not in archived_category_ids(conn):
                category = dict(row)
                has_products = any(
                    product_options.package_options(product)
                    for product in conn.execute(
                        'SELECT * FROM products WHERE cat=? AND enabled=1 AND archived=0', (category_id,)
                    ).fetchall()
                )
    except (sqlite3.Error, RuntimeError):
        category = None
    if category is None:
        raise HTTPException(404, 'القسم غير متاح')
    canonical = f'{url}category/{category_id}' if url else None
    title = f"{category['name']} | ليف ريف"
    description = ' '.join((category['description'] or '').split()) or f"تسوّق {category['name']} من ليف ريف."
    tags = []
    if canonical:
        image = f'{url}static/assets/storefront-share.jpg'
        tags = [f'<link rel="canonical" href="{escape(canonical, quote=True)}">',
                '<meta property="og:type" content="website">',
                f'<meta property="og:title" content="{escape(title, quote=True)}">',
                f'<meta property="og:description" content="{escape(description, quote=True)}">',
                f'<meta property="og:url" content="{escape(canonical, quote=True)}">',
                f'<meta property="og:image" content="{escape(image, quote=True)}">',
                '<meta name="twitter:card" content="summary_large_image">']
    if not canonical or not ALLOW_CHECKOUT or not has_products:
        tags.append('<meta name="robots" content="noindex">')
    elif url:
        tags.append(storefront_share.breadcrumbs_jsonld(url, [
            ('الرئيسية', ''), ('المنتجات', ''), (category['name'], f'category/{category_id}')]))
    html = (ROOT/'static/category.html').read_text(encoding='utf-8')
    html = re.sub(r'<title>.*?</title>', lambda _: f'<title>{escape(title)}</title>', html, count=1, flags=re.S)
    html = re.sub(r'<meta name="description" content="[^"]*">',
                  lambda _: f'<meta name="description" content="{escape(description, quote=True)}">', html, count=1)
    return HTMLResponse(html.replace('<!-- storefront-public-metadata -->', '\n'.join(tags), 1))


@app.get('/boxes')
def boxes_page():
    url = storefront_url()
    tags = []
    if url:
        canonical = f'{url}boxes'
        image = f'{url}static/assets/storefront-share.jpg'
        tags = [
            f'<link rel="canonical" href="{escape(canonical, quote=True)}">',
            '<meta property="og:type" content="website">',
            '<meta property="og:title" content="بوكسات ليف ريف | خضار مقطّعة وجاهزة للطبخ">',
            '<meta property="og:description" content="اكتشف بوكسات ليف ريف: اختر بوكسك ومكوناتك، واحسب التوصيل حسب مدينتك.">',
            f'<meta property="og:url" content="{escape(canonical, quote=True)}">',
            f'<meta property="og:image" content="{escape(image, quote=True)}">',
            '<meta name="twitter:card" content="summary_large_image">',
        ]
    if not url or not ALLOW_CHECKOUT:
        tags.append('<meta name="robots" content="noindex">')
    html = (ROOT/'static/boxes.html').read_text(encoding='utf-8')
    return HTMLResponse(html.replace('<!-- storefront-public-metadata -->', '\n'.join(tags), 1))


@app.get('/boxes/{plan_id}')
def box_detail_page(plan_id: str):
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,40}', plan_id):
        return RedirectResponse('/boxes', status_code=302)
    plan = None
    try:
        with db() as conn:
            doc = subscriptions.read(conn)
            plan = next((item for item in doc['offers'].get('plans', [])
                         if item.get('id') == plan_id and item.get('enabled')), None)
    except Exception:
        plan = None
    if not plan:
        return RedirectResponse('/boxes', status_code=302)
    url = storefront_url()
    title = f"{plan['name']} | بوكسات ليف ريف"
    description = plan.get('description') or 'اكتشف بوكسات ليف ريف: اختر بوكسك ومكوناتك، واحسب التوصيل حسب مدينتك.'
    tags = []
    if url:
        canonical = f'{url}boxes/{plan_id}'
        image = f'{url}static/assets/storefront-share.jpg'
        tags = [
            f'<link rel="canonical" href="{escape(canonical, quote=True)}">',
            '<meta property="og:type" content="website">',
            f'<meta property="og:title" content="{escape(title, quote=True)}">',
            f'<meta property="og:description" content="{escape(description, quote=True)}">',
            f'<meta property="og:url" content="{escape(canonical, quote=True)}">',
            f'<meta property="og:image" content="{escape(image, quote=True)}">',
            '<meta name="twitter:card" content="summary_large_image">',
        ]
    if not url or not ALLOW_CHECKOUT:
        tags.append('<meta name="robots" content="noindex">')
    html = (ROOT/'static/boxes.html').read_text(encoding='utf-8')
    html = re.sub(r'<title>.*?</title>', lambda _: f'<title>{escape(title)}</title>', html, count=1, flags=re.S)
    html = html.replace('<!-- storefront-public-metadata -->', '\n'.join(tags), 1)
    return HTMLResponse(html)


@app.get('/subscriptions')
def subscriptions_redirect():
    # Preserve old links; the official section name is «بوكسات ليف ريف».
    return RedirectResponse('/boxes', status_code=308)


@app.get('/robots.txt')
def robots():
    url = storefront_url()
    text = 'User-agent: *\nAllow: /\n'
    if url and ALLOW_CHECKOUT:
        text += f'Sitemap: {url}sitemap.xml\n'
    return PlainTextResponse(text)


@app.get('/sitemap.xml')
def sitemap():
    url = storefront_url()
    if not url or not ALLOW_CHECKOUT:
        raise HTTPException(404)
    base_paths = ['', 'about', 'how-we-prepare', 'delivery', 'contact', 'policies', 'privacy', 'terms']
    paths = list(base_paths)
    try:
        with db() as conn:
            archived = archived_category_ids(conn)
            rows = conn.execute(
                "SELECT p.* FROM products p JOIN categories c ON c.id=p.cat "
                "WHERE p.enabled=1 AND p.archived=0 AND c.enabled=1 ORDER BY p.sort").fetchall()
            product_paths = []
            visible_products = set()
            visible_categories = []
            for row in rows:
                # Match /product/<id>: archived categories and products without
                # a saleable package are not published pages and must stay out
                # of the sitemap.
                if row['cat'] in archived or not product_options.package_options(row):
                    continue
                product_paths.append(f"product/{row['id']}")
                visible_products.add(row['id'])
                if row['cat'] not in visible_categories:
                    visible_categories.append(row['cat'])
            if visible_categories:
                places = ','.join('?' for _ in visible_categories)
                rows = conn.execute(
                    f"SELECT id FROM categories WHERE enabled=1 AND id IN ({places}) "
                    "ORDER BY sort, id", visible_categories).fetchall()
                for row in rows:
                    if row['id'] not in archived:
                        paths.append(f"category/{row['id']}")
            paths.extend(product_paths)
            cfg = config(conn)
            plans = []
            try:
                offers_doc = subscriptions.read(conn)
                doc_offers = offers_doc.get('offers') or {}
                if doc_offers.get('enabled'):
                    plans = [plan for plan in doc_offers.get('plans', []) if plan.get('enabled')]
            except (ValueError, ValidationError, TypeError):
                plans = []
            try:
                featured = json.loads(cfg.get('storefront_featured_ids', '[]') or '[]')
            except (TypeError, ValueError):
                featured = []
            has_banners = bool(banners.public(conn))
            has_promo = cfg.get('storefront_promo_enabled') == '1' and bool(cfg.get('storefront_promo_title', '').strip())
            has_featured = any(pid in visible_products for pid in featured if isinstance(pid, str))
            if plans:
                paths.append('boxes')
                for plan in plans:
                    paths.append(f"boxes/{plan['id']}")
            if plans or has_banners or has_promo or has_featured:
                paths.append('offers')
    except (sqlite3.Error, RuntimeError):
        paths = list(base_paths)
    seen = list(dict.fromkeys(paths))
    entries = ''.join(f'<url><loc>{escape(url + path, quote=True)}</loc></url>' for path in seen)
    return Response(
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        f'{entries}</urlset>',
        media_type='application/xml',
    )


@app.get('/admin')
def admin_page(_=Depends(auth)):
    return FileResponse(ROOT/'static/admin.html')


@app.get('/admin/login')
def admin_login_page():
    return FileResponse(ROOT/'static/admin-login.html')


@app.get('/api/admin/csrf')
def admin_csrf(request: Request, identity=Depends(auth)):
    """Issue a short-lived CSRF token, bound to the caller's session.

    ``expires_in`` lets an authenticated client refresh before the token lapses.
    """
    token, expires_in = csrf_token_expiry(subject=identity.get('sid', ''))
    return {'token': token, 'expires_in': expires_in}


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=60)
    password: str = Field(min_length=1, max_length=200)
    code: str = Field(default='', max_length=40)  # TOTP or recovery code


def _set_session_cookie(response, request, *, user_id, username, role,
                        session_version=0):
    token = admin_auth.issue_session(admin_secret(), user_id=user_id,
                                     username=username, role=role,
                                     session_version=session_version)
    response.set_cookie(
        admin_auth.SESSION_COOKIE, token,
        max_age=admin_auth.SESSION_TTL_SECONDS, path='/', httponly=True,
        samesite='lax',
        # Secure only on an actual HTTPS request (TLS proxy sets the
        # scheme via trusted forwarded headers); a Secure cookie on a
        # plain-HTTP localhost login would silently never come back.
        secure=request.url.scheme == 'https')
    return response


@app.post('/api/admin/login')
def admin_login(payload: LoginRequest, request: Request):
    """Session login for individual accounts (and the bootstrap owner).

    Failures share the Basic login budget. An owner with TOTP enabled
    must present a fresh TOTP code or a one-time recovery code; replays
    of an already-used TOTP counter are refused.
    """
    source = _request_ip(request)
    username = payload.username.strip().lower()
    identity = None
    totp_required = False
    if (username == ADMIN_USER.lower()
            and hmac.compare_digest(payload.password.encode(), ADMIN_PASS.encode())):
        identity = ('env', ADMIN_USER, 'owner', 0)
    else:
        with db() as conn:
            database.begin_write(conn)
            row = conn.execute(
                'SELECT * FROM admin_users WHERE username=?', (username,)).fetchone()
            stored = row['password_hash'] if row else admin_auth.DUMMY_HASH
            password_ok = admin_auth.verify_password(payload.password, stored)
            if row and row['enabled'] and password_ok:
                if row['totp_enabled']:
                    totp_required = True
                    secret = admin_auth.decrypt_secret(
                        admin_secret(), row['totp_secret_enc'] or '')
                    counter = (admin_auth.verify_totp(
                        secret, payload.code,
                        last_counter=row['totp_last_counter'])
                        if secret else None)
                    if counter is not None:
                        conn.execute(
                            'UPDATE admin_users SET totp_last_counter=? WHERE id=?',
                            (counter, row['id']))
                        identity = (row['id'], row['username'], row['role'],
                                            int(row['session_version'] or 0))
                    else:
                        remaining = admin_auth.consume_recovery_code(
                            json.loads(row['recovery_codes_json'] or '[]'),
                            payload.code)
                        if remaining is not None:
                            conn.execute(
                                'UPDATE admin_users SET recovery_codes_json=? WHERE id=?',
                                (json.dumps(remaining), row['id']))
                            identity = (row['id'], row['username'], row['role'],
                                        int(row['session_version'] or 0))
                else:
                    identity = (row['id'], row['username'], row['role'],
                                            int(row['session_version'] or 0))
            if identity and identity[0] != 'env':
                conn.execute(
                    'UPDATE admin_users SET last_login_at=? WHERE id=?',
                    (utc_now(), identity[0]))
    retry = admin_login_limiter.attempt(source, identity is not None)
    if retry:
        raise HTTPException(429, 'محاولات دخول متكررة؛ انتظر ثم أعد المحاولة',
                            headers={'Retry-After': str(retry)})
    if identity is None:
        return JSONResponse(
            {'detail': 'بيانات الدخول غير صحيحة', 'totp_required': totp_required},
            status_code=401)
    admin_auth.set_actor(identity[1], source)
    with db() as conn:
        database.begin_write(conn)
        audit(conn, 'admin_login', identity[1], None,
              {'role': identity[2], 'bootstrap': identity[0] == 'env'})
    response = JSONResponse({'ok': True, 'username': identity[1],
                             'role': identity[2],
                             'bootstrap': identity[0] == 'env'})
    return _set_session_cookie(response, request, user_id=identity[0],
                               username=identity[1], role=identity[2],
                               session_version=identity[3])


@app.post('/api/admin/logout')
def admin_logout(request: Request, identity=Depends(auth)):
    with db() as conn:
        database.begin_write(conn)
        audit(conn, 'admin_logout', identity['username'], None,
              {'role': identity['role']})
    response = JSONResponse({'ok': True})
    response.delete_cookie(admin_auth.SESSION_COOKIE, path='/', httponly=True,
                           samesite='lax')
    return response


@app.get('/api/admin/me')
def admin_me(identity=Depends(auth)):
    return {'username': identity['username'], 'role': identity['role'],
            'bootstrap': identity['bootstrap'],
            'totp_enabled': bool(identity.get('totp_enabled'))}


class AdminUserCreate(BaseModel):
    username: str = Field(pattern=admin_auth.USERNAME_RE)
    password: str = Field(min_length=12, max_length=200)
    role: Literal['owner', 'operator', 'viewer']


class AdminUserUpdate(BaseModel):
    role: Literal['owner', 'operator', 'viewer'] | None = None
    enabled: bool | None = None
    password: str | None = Field(default=None, min_length=12, max_length=200)


def _public_admin_user(row):
    return {'id': row['id'], 'username': row['username'], 'role': row['role'],
            'enabled': bool(row['enabled']),
            'totp_enabled': bool(row['totp_enabled']),
            'created_at': row['created_at'],
            'last_login_at': row['last_login_at']}


@app.get('/api/admin/users')
def admin_users_list(_=Depends(auth)):
    with db() as conn:
        rows = conn.execute(
            'SELECT * FROM admin_users ORDER BY created_at,username').fetchall()
    return {'users': [_public_admin_user(r) for r in rows],
            'bootstrap_username': ADMIN_USER}


@app.post('/api/admin/users')
def admin_user_create(payload: AdminUserCreate, _=Depends(auth)):
    if payload.username == ADMIN_USER.lower():
        raise HTTPException(409, 'اسم المستخدم محجوز لحساب الإقلاع')
    uid = uuid.uuid4().hex
    with db() as conn:
        database.begin_write(conn)
        if conn.execute('SELECT 1 FROM admin_users WHERE username=?',
                        (payload.username,)).fetchone():
            raise HTTPException(409, 'اسم المستخدم مستخدم بالفعل')
        conn.execute(
            'INSERT INTO admin_users (id,username,password_hash,role,created_at,updated_at) '
            'VALUES (?,?,?,?,?,?)',
            (uid, payload.username, admin_auth.hash_password(payload.password),
             payload.role, utc_now(), utc_now()))
        audit(conn, 'admin_user_created', payload.username, None,
              {'role': payload.role})
    return {'id': uid, 'username': payload.username, 'role': payload.role}


@app.put('/api/admin/users/{uid}')
def admin_user_update(uid: str, payload: AdminUserUpdate, identity=Depends(auth)):
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(400, 'لم تُرسل أي تغييرات')
    with db() as conn:
        database.begin_write(conn)
        row = conn.execute('SELECT * FROM admin_users WHERE id=?', (uid,)).fetchone()
        if not row:
            raise HTTPException(404, 'المستخدم غير موجود')
        new_role = changes.get('role', row['role'])
        new_enabled = changes.get('enabled', bool(row['enabled']))
        # Never leave the store without an enabled individual owner once
        # one exists (the bootstrap account is break-glass, not a plan).
        if row['role'] == 'owner' and row['enabled'] and (
                new_role != 'owner' or not new_enabled):
            others = conn.execute(
                "SELECT COUNT(*) FROM admin_users WHERE role='owner' "
                'AND enabled=1 AND id!=?', (uid,)).fetchone()[0]
            if not others:
                raise HTTPException(
                    409, 'لا يمكن تعطيل أو تخفيض دور آخر مالك مفعّل')
        if 'role' in changes:
            conn.execute('UPDATE admin_users SET role=? WHERE id=?',
                         (new_role, uid))
        if 'enabled' in changes:
            conn.execute('UPDATE admin_users SET enabled=? WHERE id=?',
                         (int(new_enabled), uid))
        if changes.get('password'):
            conn.execute(
                'UPDATE admin_users SET password_hash=?,'
                'session_version=session_version+1 WHERE id=?',
                (admin_auth.hash_password(changes['password']), uid))
        conn.execute('UPDATE admin_users SET updated_at=? WHERE id=?',
                     (utc_now(), uid))
        audit(conn, 'admin_user_updated', row['username'],
              {'role': row['role'], 'enabled': bool(row['enabled'])},
              {'role': new_role, 'enabled': bool(new_enabled),
               'password_reset': bool(changes.get('password'))})
    return {'ok': True}


class TotpRequest(BaseModel):
    action: Literal['start', 'confirm', 'disable']
    password: str = Field(default='', max_length=200)
    code: str = Field(default='', max_length=20)


@app.post('/api/admin/me/totp')
def admin_totp(payload: TotpRequest, identity=Depends(auth)):
    """Owner TOTP enrollment: start returns the secret once (otpauth URL
    for QR/manual entry); confirm with a fresh code enables it and
    returns one-time recovery codes (stored only as hashes)."""
    if identity['bootstrap'] or identity['role'] != 'owner':
        raise HTTPException(403, 'التحقق بخطوتين لحسابات المالك الفردية')
    with db() as conn:
        database.begin_write(conn)
        row = conn.execute('SELECT * FROM admin_users WHERE id=?',
                           (identity['user_id'],)).fetchone()
        if not row:
            raise HTTPException(404)
        if payload.action == 'start':
            if not admin_auth.verify_password(payload.password,
                                              row['password_hash']):
                raise HTTPException(401, 'كلمة المرور غير صحيحة')
            if row['totp_enabled']:
                # Re-enrollment replaces the secret; require a fresh code
                # from the current one so a hijacked session cannot
                # silently swap the owner's second factor.
                current_secret = admin_auth.decrypt_secret(
                    admin_secret(), row['totp_secret_enc'] or '')
                if not current_secret or admin_auth.verify_totp(
                        current_secret, payload.code,
                        last_counter=row['totp_last_counter']) is None:
                    raise HTTPException(
                        401, 'أدخل رمز التحقق الحالي لإعادة التسجيل')
            secret = admin_auth.new_totp_secret()
            conn.execute(
                'UPDATE admin_users SET totp_secret_enc=?,totp_enabled=0,'
                'totp_last_counter=-1,updated_at=? WHERE id=?',
                (admin_auth.encrypt_secret(admin_secret(), secret),
                 utc_now(), row['id']))
            audit(conn, 'admin_totp_enrollment_started', row['username'],
                  None, {'totp_enabled': False})
            return {'secret': secret,
                    'otpauth_url': admin_auth.otpauth_url(row['username'], secret)}
        secret = admin_auth.decrypt_secret(admin_secret(),
                                           row['totp_secret_enc'] or '')
        if not secret:
            raise HTTPException(409, 'ابدأ تسجيل التحقق بخطوتين أولًا')
        counter = admin_auth.verify_totp(
            secret, payload.code, last_counter=row['totp_last_counter'])
        if counter is None:
            raise HTTPException(401, 'رمز التحقق غير صحيح أو مستخدم من قبل')
        if payload.action == 'confirm':
            codes, hashes = admin_auth.new_recovery_codes()
            conn.execute(
                'UPDATE admin_users SET totp_enabled=1,totp_last_counter=?,'
                'recovery_codes_json=?,updated_at=? WHERE id=?',
                (counter, json.dumps(hashes), utc_now(), row['id']))
            audit(conn, 'admin_totp_enabled', row['username'], None,
                  {'totp_enabled': True})
            return {'ok': True, 'recovery_codes': codes}
        # disable: password + fresh code
        if not admin_auth.verify_password(payload.password, row['password_hash']):
            raise HTTPException(401, 'كلمة المرور غير صحيحة')
        conn.execute(
            'UPDATE admin_users SET totp_enabled=0,totp_secret_enc=NULL,'
            "recovery_codes_json='[]',updated_at=? WHERE id=?",
            (utc_now(), row['id']))
        audit(conn, 'admin_totp_disabled', row['username'], None,
              {'totp_enabled': False})
        return {'ok': True}


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=12, max_length=200)


@app.post('/api/admin/me/password')
def admin_password_change(payload: PasswordChange, identity=Depends(auth)):
    if identity['bootstrap']:
        raise HTTPException(409, 'حساب الإقلاع يُدار من إعدادات الخادم')
    with db() as conn:
        database.begin_write(conn)
        row = conn.execute('SELECT * FROM admin_users WHERE id=?',
                           (identity['user_id'],)).fetchone()
        if not row or not admin_auth.verify_password(
                payload.current_password, row['password_hash']):
            raise HTTPException(401, 'كلمة المرور الحالية غير صحيحة')
        conn.execute(
            'UPDATE admin_users SET password_hash=?,'
            'session_version=session_version+1,updated_at=? WHERE id=?',
            (admin_auth.hash_password(payload.new_password), utc_now(), row['id']))
        audit(conn, 'admin_password_changed', row['username'], None,
              {'password_reset': True})
    return {'ok': True}


@app.get('/status')
def status_page():
    return FileResponse(ROOT/'static/status.html')


@app.get('/subscription')
def subscription_customer_page():
    return FileResponse(ROOT/'static/subscription.html')


@app.get('/static/{file_path:path}')
def static(file_path: str):
    # Design prototypes are engineering references, never public storefront files.
    if file_path == 'prototypes' or file_path.startswith('prototypes/'):
        raise HTTPException(404)
    # Admin HTML shells are served only through /admin (authenticated) and
    # /admin/login; the static handler must not bypass that gate. Admin JS/CSS
    # stay public (no secrets in them, and /admin/login needs its script).
    name = file_path.rsplit('/', 1)[-1].lower()
    if name.startswith('admin') and name.endswith('.html'):
        raise HTTPException(404)
    # Explicitly confine public files to static directory (path traversal protection).
    resolved = (ROOT/'static'/file_path).resolve()
    if not resolved.is_relative_to((ROOT/'static').resolve()) or not resolved.is_file():
        raise HTTPException(404)
    return FileResponse(resolved)


@app.get('/media/{filename}')
def media(filename: str):
    # Descriptor-relative read with O_NOFOLLOW: a symlink swapped in after any
    # earlier check is refused by the open itself.
    try:
        payload = media_paths.read_media_bytes(MEDIA_PATH, filename, max_bytes=MAX_MEDIA_BYTES)
    except media_paths.MediaPathError:
        raise HTTPException(404)
    return Response(payload, media_type='image/webp')


@app.get('/api/catalog')
def catalog():
    with db() as conn:
        cfg = config(conn)
        archived=archived_category_ids(conn)
        categories = [dict(r) for r in conn.execute('SELECT * FROM categories WHERE enabled=1 ORDER BY sort,id') if r['id'] not in archived]
        products = [dict(r) for r in conn.execute('SELECT * FROM products WHERE archived=0 AND enabled=1 ORDER BY sort')]
        zones = [dict(r) for r in conn.execute('SELECT * FROM zones WHERE enabled=1 ORDER BY city,district')]
        accounts=transfer_accounts.available(conn,cfg)
        banner_items=banners.public(conn)
        appearance=storefront_appearance.public_snapshot(conn)
        visible_ids = {c['id'] for c in categories}
        products = [p for p in products if p['cat'] in visible_ids]
        cities = [z for z in zones if not z['district']]
        offers=subscriptions.public(conn, products, cities)
        purchase_info=subscription_purchase_catalog(conn, cfg, accounts)
    for p in products:
        cfg_options = product_options.read_options(p)
        packages = product_options.package_options(p, cfg=cfg_options)
        # Tell the storefront whether the synthetic legacy default is valid, so
        # an unapproved/zero base price is never rendered as a selectable package.
        p['legacy_default'] = product_options.legacy_default_available(p, cfg_options)
        if not packages:
            p['_not_saleable'] = True
            continue
        # Unit cost is owner-only profitability data, never storefront data.
        cfg_options.pop('cost_halalas', None)
        cfg_options['variants'] = [{k: v for k, v in variant.items()
                                    if k != 'cost_halalas'}
                                   for variant in cfg_options['variants']
                                   if variant['enabled']]
        cfg_options['modifiers'] = [m for m in cfg_options['modifiers'] if m['enabled']]
        p['options'] = cfg_options
        if cfg_options.get('package_mode') == 'explicit':
            p['weight'] = packages[0]['weight']
            p['price_halalas'] = min(v['price_halalas'] for v in packages)
            p['price_approved'] = 1
        p.pop('options_json', None)
    products = [p for p in products if not p.pop('_not_saleable', False)]
    visible_product_ids = {p['id'] for p in products}
    active = cfg['shop_active']=='1' and ALLOW_CHECKOUT
    # Public storefront copy is owner-editable; defaults retain the prior display.
    storefront = {
        'headline':cfg.get('storefront_headline', '').strip() or 'خضار مقطّعة، جاهزة للطبخ.',
        'subtitle':cfg.get('storefront_subtitle', '').strip() or 'نجهّز خضارك حسب اختيارك لتكون جاهزة لمطبخك.',
        'footnote':cfg.get('storefront_footnote', '').strip() or 'الصور توضيحية · تعليمات الحفظ على العبوة',
        'promo_title':cfg.get('storefront_promo_title', '').strip(),
        'promo_text':cfg.get('storefront_promo_text', '').strip(),
        'promo_enabled':cfg.get('storefront_promo_enabled')=='1' and bool(cfg.get('storefront_promo_title', '').strip()),
        'about':cfg.get('storefront_about','').strip(),
        'about_title':cfg.get('storefront_about_title','').strip(),
        'order_title':cfg.get('storefront_order_title','').strip(),
        'order_steps':cfg.get('storefront_order_steps','').splitlines(),
        'hero_photo_mode': 'none' if cfg.get('storefront_hero_photo_mode') == 'none' else 'legacy',
        'journey_title':cfg.get('storefront_journey_title','').strip(),
        'journey_steps':cfg.get('storefront_journey_steps','').splitlines(),
        'journey_enabled':cfg.get('storefront_journey_enabled')=='1',
        'social':{
            platform: url for platform in SOCIAL_PLATFORMS
            if (url := cfg.get(f'storefront_{platform}_url','')) and valid_social_url(platform, url)
        },
        'delivery_policy':cfg.get('storefront_delivery_policy','').strip(),
        'returns_policy':cfg.get('storefront_returns_policy','').strip(),
        'privacy_policy':cfg.get('storefront_privacy_policy','').strip(),
        'terms':cfg.get('storefront_terms','').strip(),
        'featured_ids':[pid for pid in json.loads(cfg.get('storefront_featured_ids','[]')) if pid in visible_product_ids],
    }
    storefront.update(appearance)
    # Visibility is independent of the shop checkout gate; drafts are admin-only.
    return {**({'subscription_offers':offers} if offers and active and ((cfg['whatsapp_active']=='1' and re.fullmatch(r'9665[0-9]{8}',cfg['whatsapp'])) or purchase_info['enabled']) else {}),
            **({'subscription_purchase':purchase_info} if offers and active else {}), 'banners':banner_items, 'storefront':storefront, 'announcement':cfg.get('announcement_text','').strip() if cfg.get('announcement_enabled')=='1' else '', 'shop_active':active, 'categories':categories, 'products':products,
            'zones':zones, 'cities':cities, 'minimum_halalas':int(cfg['minimum_halalas']),
            'whatsapp_active':cfg['whatsapp_active']=='1' and bool(cfg['whatsapp']),
            'bank_active':cfg['bank_active']=='1' and bool(accounts),
            'transfer_accounts':accounts if active and cfg['bank_active']=='1' else [],
            'moyasar_active':DB_BACKEND not in database.NO_ELECTRONIC_PAYMENT_BACKENDS and cfg['moyasar_active']=='1' and bool(PAYMENT_KEY) and bool(PUBLIC_URL) and (not PAYMENT_KEY.startswith('sk_live_') or ALLOW_LIVE_PAYMENTS),
            'moyasar_test_mode':PAYMENT_KEY.startswith('sk_test_'),
            'bank_details':{'name':accounts[0]['name'],'iban':accounts[0]['reference'],'owner':accounts[0]['owner']} if active and cfg['bank_active']=='1' and accounts and accounts[0]['kind']=='bank' else None,
            'shipping_note':'رسوم التوصيل حسب المدينة' if cfg['shipping_note']=='رسوم التوصيل حسب الحي' else cfg['shipping_note'],
            'contact_url':'https://wa.me/'+cfg['whatsapp'] if cfg['whatsapp_active']=='1' and re.fullmatch(r'9665[0-9]{8}',cfg['whatsapp']) else None}


class BoxChoice(BaseModel):
    product_id: str = Field(min_length=3, max_length=40)
    variant_id: str = Field(default='default', pattern=r'^[A-Za-z0-9_-]{1,40}$')
    modifier_id: str = Field(default='', pattern=r'^[A-Za-z0-9_-]{0,40}$')


class Line(BaseModel):
    id: str = Field(min_length=3, max_length=40)
    box_choices: list[BoxChoice] = Field(default_factory=list, max_length=6)
    quantity: int = Field(ge=1, le=30)
    variant_id: str = Field(default='default', pattern=r'^[A-Za-z0-9_-]{1,40}$')
    modifier_ids: list[str] = Field(default_factory=list, max_length=1)
    expected_unit_halalas: int | None = Field(default=None, ge=0, le=11000000)


class DeliverySlotFields(BaseModel):
    # All three or none: a partial slot is never guessed at. Checkout
    # requires a slot (enforced after idempotent replay so pre-schedule
    # retries still recover their order); quote validates a supplied slot
    # and otherwise reports that one is still required.
    delivery_date: str | None = Field(default=None, pattern=r'^[0-9]{4}-[0-9]{2}-[0-9]{2}$')
    delivery_window_start: str | None = Field(default=None, pattern=r'^([01][0-9]|2[0-3]):[0-5][0-9]$')
    delivery_window_end: str | None = Field(default=None, pattern=r'^([01][0-9]|2[0-3]):[0-5][0-9]$')

    @model_validator(mode='after')
    def complete_slot(self):
        supplied = [self.delivery_date, self.delivery_window_start,
                    self.delivery_window_end]
        if any(supplied) and not all(supplied):
            raise ValueError('اختر تاريخ ونافذة التوصيل معًا')
        return self


class Checkout(DeliverySlotFields):
    customer: str = Field(min_length=2, max_length=80)
    phone: str = Field(min_length=10, max_length=24)
    zone_id: str = Field(max_length=80)
    address: str = Field(default='', max_length=240)
    notes: str = Field(default='', max_length=400)
    location_url: str = Field(default='', max_length=500)
    method: Literal['whatsapp','bank','moyasar']
    transfer_account_id: str | None = Field(default=None,max_length=40)
    # Required: the storefront always sends an attempt key; without one a
    # retried submit would create a second order, reservation and coupon use.
    request_key: str = Field(pattern=r'^[a-f0-9]{32}$')
    coupon_code: str = Field(default='', max_length=32)
    expected_total_halalas: int | None = Field(default=None, ge=0, strict=True)
    items: list[Line] = Field(min_length=1, max_length=35)

    @field_validator('coupon_code')
    @classmethod
    def coupon_value(cls, value):
        return coupons.normalize(value)

    @field_validator('customer', 'address')
    @classmethod
    def meaningful_text(cls, value, info):
        clean = value.strip()
        if info.field_name == 'customer' and len(clean) < 2:
            raise ValueError('أكمل اسم المستلم بصورة صحيحة')
        return clean

    @model_validator(mode='after')
    def electronic_delivery_address(self):
        if self.method == 'moyasar' and len(self.address) < 5:
            raise ValueError('أكمل عنوان التوصيل للدفع الإلكتروني')
        return self

    @field_validator('location_url')
    @classmethod
    def map_link(cls, value):
        value=value.strip()
        if not value:return ''
        if any(ord(c)<32 for c in value):raise ValueError('رابط الموقع غير صالح')
        parsed=urlsplit(value)
        hosts={'maps.app.goo.gl','maps.google.com','www.google.com','google.com','goo.gl','maps.apple.com'}
        if parsed.scheme!='https' or parsed.hostname not in hosts or parsed.username or parsed.password or parsed.port not in (None,443):
            raise ValueError('أضف رابط خرائط Google أو Apple صحيحًا')
        if parsed.hostname in {'www.google.com','google.com','goo.gl'} and not (parsed.path=='/maps' or parsed.path.startswith('/maps/')):
            raise ValueError('أضف رابط الموقع من تطبيق الخرائط')
        return value

    @field_validator('phone')
    @classmethod
    def phone_format(cls, v):
        # Stored canonically (9665...) so limits and coupon rules see one
        # identity per number however the customer typed it.
        normalized = normalize_phone(v)
        if not normalized:
            raise ValueError('أدخل رقم جوال سعودي صحيح')
        return normalized


# Shared quote/checkout budget; bounded memory and synchronized across threads.
# Still per-process: reverse-proxy protection is needed for distributed traffic.
checkout_limiter = CheckoutLimiter()


def throttle(request: Request):
    source = request.client.host if request.client else 'unknown'
    retry = checkout_limiter.check(source)
    if retry:
        raise HTTPException(429, 'عدد محاولات كبير؛ حاول لاحقًا',
                            headers={'Retry-After': str(retry)})


def order_event(conn, oid, event_type, previous, current, note=''):
    # Events contain no customer name, phone, address or payment provider secret.
    actor, ip = admin_auth.current_actor()
    conn.execute('''INSERT INTO order_events (order_id,created,event_type,previous,current,note,actor,ip)
                    VALUES (?,?,?,?,?,?,?,?)''', (oid, utc_now(), event_type, previous, current, note[:250], actor, ip))


def order_whatsapp_url(cfg, oid):
    phone=cfg.get('whatsapp','')
    if cfg.get('whatsapp_active')!='1' or not re.fullmatch(r'9665[0-9]{8}',phone): return None
    message=f'مرحبًا، أود متابعة طلبي لدى ليف ريف رقم {oid} وترتيب التأكيد والدفع معكم.'
    return 'https://wa.me/'+phone+'?text='+quote(message)


def order_payload(row):
    return {'id':row['id'], 'created':row['created'], 'status':row['payment_status'],
            'fulfilment':row['fulfilment_status'], 'total':row['total'], 'shipping':row['shipping'],
            'subtotal':row['subtotal'], 'method':row['method'],
            'reservation_expires_at':public_reservation_expires_at(row),
            'delivery':delivery.order_delivery(row),
            'transfer_account':json.loads(row['transfer_account_json']),
            'items':[{k: v for k, v in item.items() if k != 'cost_halalas'}
                     if isinstance(item, dict) else item
                     for item in json.loads(row['items_json'])]}


async def moyasar_call(method, path, data=None):
    if DB_BACKEND in database.NO_ELECTRONIC_PAYMENT_BACKENDS:raise HTTPException(409,'الدفع الإلكتروني غير متاح في وضع التشغيل الحالي')
    if not PAYMENT_KEY:
        raise HTTPException(503, 'بوابة الدفع غير مهيأة')
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            res = await client.request(method, PAYMENTS_API+path, auth=(PAYMENT_KEY,''), json=data)
        res.raise_for_status()
        payload = res.json()
        if not isinstance(payload, dict):
            raise ValueError('Payment provider response is not an object')
        return payload
    except (httpx.HTTPError, ValueError):
        raise HTTPException(502, 'تعذر الاتصال بمزود الدفع؛ لم يتم تأكيد الدفع')


class CartQuote(DeliverySlotFields):
    items: list[Line] = Field(min_length=1, max_length=35)
    zone_id: str = Field(max_length=80)
    coupon_code: str = Field(default='', max_length=32)

    @field_validator('coupon_code')
    @classmethod
    def coupon_value(cls, value):
        return coupons.normalize(value)


def reject_duplicate_cart_lines(items):
    """Keep checkout and quote on exactly the same duplicate-line rule."""
    identities={(x.id,x.variant_id,tuple(x.modifier_ids),tuple(sorted((c.product_id,c.variant_id,c.modifier_id) for c in getattr(x,'box_choices',[]) or []))) for x in items}
    if len(identities) != len(items):
        raise HTTPException(400, 'يوجد منتج مكرر في السلة')


def box_available_in_zone(conn, zone, plan):
    city_ids = plan.get('city_ids') or []
    if not city_ids:
        return True
    plan = {**plan, 'city_ids': city_ids}
    city_id = zone['id']
    if zone['district']:
        row = conn.execute("SELECT id FROM zones WHERE city=? AND district='' AND enabled=1", (zone['city'],)).fetchone()
        city_id = row['id'] if row else None
    return bool(city_id and city_id in plan['city_ids'])


def resolve_cart_box(conn, line, zone, archived=None):
    plan = subscriptions.cart_box(conn, subscriptions.box_line_plan_id(line.id))
    if plan is None:
        raise HTTPException(409, 'هذا البوكس غير متاح للطلب عبر السلة حالياً')
    if line.variant_id != 'default' or line.modifier_ids:
        raise HTTPException(400, 'خيارات البوكس غير صالحة')
    if line.quantity > 5:
        raise HTTPException(400, 'الحد الأقصى ٥ بوكسات من النوع نفسه')
    if not box_available_in_zone(conn, zone, plan):
        raise HTTPException(409, 'هذا البوكس غير متاح في مدينة التوصيل المختارة')
    unit = plan['price_halalas']
    if line.expected_unit_halalas is not None and line.expected_unit_halalas != unit:
        raise HTTPException(409, {'code': 'price_changed', 'message': 'تغير سعر البوكس؛ راجع السلة واعتمد السعر الجديد قبل الطلب'})
    selection = plan.get('selection')
    chosen = []
    if not selection:
        if line.box_choices:
            raise HTTPException(400, 'هذا البوكس لا يقبل تخصيص مكونات')
    else:
        pick = selection['pick_count']
        keys = [(c.product_id, c.variant_id, c.modifier_id) for c in line.box_choices]
        if len(keys) != len(set(keys)):
            raise HTTPException(400, 'لا تكرر المكون نفسه في البوكس')
        if len(keys) != pick:
            raise HTTPException(400, f'اختر {pick} مكونات لهذا البوكس')
        allowed = {(c['product_id'], c['variant_id'], c.get('modifier_id', '')): c
                   for c in selection['choices']}
        for key in keys:
            choice = allowed.get(key)
            if choice is None:
                raise HTTPException(409, 'أحد مكونات البوكس المختارة غير متاح')
            chosen.append(dict(choice))
    if not plan.get('contents') and not chosen:
        raise HTTPException(409, 'هذا البوكس غير متاح للطلب عبر السلة حالياً')
    return plan, unit, chosen


def box_content_demand(plan, box_quantity, chosen=()):
    """Aggregate base contents plus customer-chosen components per variant."""
    demand = {}
    for content in [*(plan.get('contents') or []), *chosen]:
        modifier_ids = [content['modifier_id']] if content.get('modifier_id') else []
        key = (content['product_id'], content['variant_id'], tuple(modifier_ids))
        demand[key] = demand.get(key, 0) + content['quantity'] * box_quantity
    return [(pid, vid, list(mids), qty) for (pid, vid, mids), qty in demand.items()]


def check_box_contents(conn, plan, box_quantity, archived, demand, chosen=()):
    """Read-only quote check: contents must exist and tracked stock suffice."""
    for pid, vid, mids, qty in box_content_demand(plan, box_quantity, chosen):
        product = checkout_rules.purchasable_product(conn, pid, archived)
        _, variant, _mods = product_options.resolve(product, vid, mids)
        key = (pid, vid)
        demand[key] = demand.get(key, 0) + qty
        if variant['stock'] is not None and demand[key] > variant['stock']:
            raise product_options.availability_changed('مكونات البوكس غير متوفرة بالكمية المطلوبة')


def reserve_box_contents(conn, plan, box_quantity, archived, chosen=()):
    """Reserve tracked base + chosen contents; cancellation releases them."""
    from types import SimpleNamespace
    reserved = []
    for pid, vid, mids, qty in box_content_demand(plan, box_quantity, chosen):
        product = checkout_rules.purchasable_product(conn, pid, archived)
        line = SimpleNamespace(variant_id=vid, modifier_ids=mids, quantity=qty,
                               expected_unit_halalas=None)
        reserved.append(product_options.reserve(conn, product, line))
    return reserved


def box_snapshot(conn, lines, archived):
    """Frozen component names for the order/admin, resolved server-side."""
    snapshot = []
    for content in lines:
        product = checkout_rules.purchasable_product(conn, content['product_id'], archived)
        snapshot.append(subscriptions.resolve_line(content, {content['product_id']: dict(product)}))
    return snapshot


@app.get('/api/delivery-options')
def delivery_options(zone_id: str):
    """Next seven Riyadh days for one enabled city/zone; counts only."""
    with db() as conn:
        zone = checkout_rules.delivery_zone(conn, zone_id)
        result = delivery.options_for(conn, zone, config(conn), delivery_now(), include_subscriptions=subscription_capacity_include(conn))
    return JSONResponse(result, headers={'Cache-Control': 'no-store'})


@app.post('/api/checkout/quote')
def checkout_quote(request: Request, payload: CartQuote):
    throttle(request)
    reject_duplicate_cart_lines(payload.items)
    with db() as conn:
        cfg=config(conn)
        if not ALLOW_CHECKOUT or cfg['shop_active']!='1':raise HTTPException(409,'الطلبات لم تُفعّل بعد')
        zone=checkout_rules.delivery_zone(conn, payload.zone_id)
        # Preview enforces a supplied slot exactly like order creation
        # (day, window, cutoff, capacity) without reserving anything.
        slot=(delivery.validate_selection(conn, zone, cfg, payload.delivery_date,
                                          payload.delivery_window_start,
                                          payload.delivery_window_end,
                                         delivery_now(), include_subscriptions=subscription_capacity_include(conn))
              if payload.delivery_date else None)
        archived=archived_category_ids(conn);subtotal=0;demand={};free_delivery=False
        products={}
        for line in payload.items:
            if line.box_choices and not subscriptions.box_line_plan_id(line.id):
                raise HTTPException(400, 'تخصيص المكونات للبوكسات فقط')
            if subscriptions.box_line_plan_id(line.id):
                plan,unit,chosen=resolve_cart_box(conn,line,zone)
                check_box_contents(conn,plan,line.quantity,archived,demand,chosen)
                subtotal+=unit*line.quantity
                if plan.get('delivery_included'): free_delivery=True
                continue
            # The quote is read-only; reuse a validated row across preparation choices.
            if line.id not in products:
                products[line.id]=checkout_rules.purchasable_product(conn, line.id, archived)
            p=products[line.id]
            _,variant,mods,price=product_options.resolve_priced_line(p,line)
            key=(line.id,line.variant_id);demand[key]=demand.get(key,0)+line.quantity
            if variant['stock'] is not None and demand[key] > variant['stock']:
                raise product_options.availability_changed('الكمية المطلوبة غير متوفرة للعبوة المختارة')
            subtotal+=price*line.quantity
        values=checkout_rules.priced_amounts(conn, payload.coupon_code, subtotal, zone, cfg, shipping_halalas=0 if free_delivery else None)
        # Do not expose internal coupon IDs or the private coupon document.
        if values['coupon']:
            values['coupon'].pop('id');values['coupon'].pop('maximum_uses_per_phone',None)
        values['delivery']={'required':True,'selected':slot}
        return values


@app.get('/api/admin/coupons')
def coupon_list(_:bool=Depends(auth)):
    with db() as conn:return coupons.admin(conn)


@app.post('/api/admin/coupons')
def coupon_create(payload:coupons.Edit,_:bool=Depends(auth)):
    with db() as conn:
        database.begin_write(conn)
        doc=coupons.checked(conn,payload.revision)
        if len(doc['items'])>=coupons.LIMIT:raise HTTPException(409,'الحد الأقصى 100 كود؛ عطّل الأكواد القديمة')
        if any(x['code']==payload.code for x in doc['items']):raise HTTPException(409,'كود الخصم موجود بالفعل')
        item={'id':uuid.uuid4().hex,**payload.model_dump(mode='json',exclude={'revision'})}
        doc['items'].append(item)
        audit(conn,'coupon_created',item['id'],None,item)
        return coupons.save(conn,doc)


@app.put('/api/admin/coupons/{cid}')
def coupon_update(cid:str,payload:coupons.Edit,_:bool=Depends(auth)):
    with db() as conn:
        database.begin_write(conn)
        doc=coupons.checked(conn,payload.revision)
        item=next((x for x in doc['items'] if x['id']==cid),None)
        if item is None:raise HTTPException(404,'الكود غير موجود')
        if payload.code!=item['code']:raise HTTPException(409,'رمز الكود ثابت؛ عطّله وأنشئ كودًا آخر')
        before=dict(item);item.update(payload.model_dump(mode='json',exclude={'revision'}))
        if 'maximum_uses_per_phone' not in payload.model_fields_set:
            # Older admin clients do not send the per-phone limit; keep the
            # stored value (or the approved default) instead of resetting it.
            item['maximum_uses_per_phone']=before.get('maximum_uses_per_phone',1)
        if payload.maximum_uses is not None and payload.maximum_uses<coupons.used(conn,cid):
            raise HTTPException(409,'حد الاستخدام أقل من الاستخدامات المسجلة')
        audit(conn,'coupon_updated',cid,before,item)
        return coupons.save(conn,doc)


@app.post('/api/checkout')
async def checkout(request: Request, order: Checkout):
    throttle(request)
    if DB_BACKEND in database.NO_ELECTRONIC_PAYMENT_BACKENDS and order.method=='moyasar':
        raise HTTPException(409,'الدفع الإلكتروني غير متاح في وضع التشغيل الحالي')
    reject_duplicate_cart_lines(order.items)
    # Free this customer's due reservations first so expiry, not the
    # per-phone caps, decides whether they may order again.
    await expire_due_orders(phone_normalized=order.phone)
    with db() as conn:
        database.begin_write(conn)
        cfg = config(conn)
        # Idempotent replay is resolved before the shop gate: a customer who
        # already created an order must recover it (and its payment link)
        # even if the shop closed in the meantime.
        fingerprint_data=order.model_dump(exclude={'request_key'})
        for _item in fingerprint_data.get('items', []):
            if not _item.get('box_choices'):
                _item.pop('box_choices', None)
        if not order.coupon_code:fingerprint_data.pop('coupon_code')
        if order.expected_total_halalas is None:fingerprint_data.pop('expected_total_halalas')
        if not order.location_url:fingerprint_data.pop('location_url')  # Preserve old retry fingerprints.
        if not order.delivery_date:
            for field in ('delivery_date','delivery_window_start','delivery_window_end'):
                fingerprint_data.pop(field)  # Pre-schedule retries recover their order.
        fingerprint=hashlib.sha256(json.dumps(fingerprint_data,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        # Orders stored before canonical phones fingerprinted the local
        # 05... form; accept that spelling of the same number on retry.
        legacy_data={**fingerprint_data,'phone':'0'+order.phone[3:]}
        legacy_fingerprint=hashlib.sha256(json.dumps(legacy_data,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        previous=conn.execute('SELECT * FROM checkout_requests WHERE request_key=?',(order.request_key,)).fetchone()
        if previous:
            if not (hmac.compare_digest(previous['fingerprint'],fingerprint)
                    or hmac.compare_digest(previous['fingerprint'],legacy_fingerprint)):
                raise HTTPException(409,'محاولة الطلب مرتبطة ببيانات مختلفة؛ راجع الطلب')
            saved=conn.execute('SELECT * FROM orders WHERE id=?',(previous['order_id'],)).fetchone()
            if (saved['method']=='moyasar' and saved['fulfilment_status']!='canceled' and saved['payment_status'] in ('awaiting_payment','payment_setup_failed')
                    and (not valid_invoice_id(saved['invoice_id']) or not trusted_invoice_url(saved['invoice_url']))):
                raise HTTPException(409,'الطلب مسجّل ونتيجة تجهيز الدفع تحتاج مراجعة؛ لا تنشئ طلبًا جديدًا، تواصل مع المتجر')
            return {'id':saved['id'],'token':saved['token'],'total':saved['total'],'payment_status':saved['payment_status'],
                    'delivery':delivery.order_delivery(saved),
                    'reservation_expires_at':public_reservation_expires_at(saved),
                    'payment_url':saved['invoice_url'] if saved['payment_status']=='awaiting_payment' and trusted_invoice_url(saved['invoice_url']) else None,
                    'message':'تم استرجاع الطلب المسجّل','whatsapp':cfg['whatsapp'] if saved['method']=='whatsapp' else None}
        if not ALLOW_CHECKOUT or cfg['shop_active']!='1': raise HTTPException(409, 'الطلبات لم تُفعّل بعد')
        z = checkout_rules.delivery_zone(conn, order.zone_id)
        accounts=transfer_accounts.available(conn,cfg) if order.method=='bank' and cfg['bank_active']=='1' else []
        if order.method=='bank' and not accounts: raise HTTPException(409,'التحويل غير مفعّل')
        if order.method=='whatsapp' and not (cfg['whatsapp_active']=='1' and cfg['whatsapp']): raise HTTPException(409,'واتساب غير مفعّل')
        if order.method=='moyasar' and not (cfg['moyasar_active']=='1' and PAYMENT_KEY and PUBLIC_URL and (not PAYMENT_KEY.startswith('sk_live_') or ALLOW_LIVE_PAYMENTS)): raise HTTPException(409,'الدفع الإلكتروني غير مفعّل')
        destination=transfer_accounts.select(conn,cfg,order.transfer_account_id,accounts=accounts) if order.method=='bank' else {}
        # Delivery day/window/cutoff/capacity, counted in this same
        # serialized transaction so the last slot cannot be sold twice.
        slot=delivery.validate_selection(conn, z, cfg, order.delivery_date,
                                         order.delivery_window_start,
                                         order.delivery_window_end,
                                         delivery_now(), include_subscriptions=subscription_capacity_include(conn))
        # Inside the serialized creation transaction: concurrent submits
        # for one phone cannot both slip past the caps.
        enforce_phone_limits(conn, order.phone, cfg)
        lines=[]
        box_reservations=[]
        archived_categories=archived_category_ids(conn)
        free_delivery=False
        for line in order.items:
            if line.box_choices and not subscriptions.box_line_plan_id(line.id):
                raise HTTPException(400, 'تخصيص المكونات للبوكسات فقط')
            if subscriptions.box_line_plan_id(line.id):
                plan,unit,chosen=resolve_cart_box(conn,line,z)
                box_reservations.extend(reserve_box_contents(conn,plan,line.quantity,archived_categories,chosen))
                lines.append({'id':line.id,'name':plan['name'],'weight':1,'unit':'بوكس',
                              'variant_id':'default','variant_name':'بوكس يومي','base_halalas':unit,
                              'modifiers':[],'quantity':line.quantity,'unit_halalas':unit,
                              'line_halalas':unit*line.quantity,'cost_halalas':None,'stock_tracked':False,'is_box':True,
                              'box_contents':box_snapshot(conn,plan.get('contents') or [],archived_categories),
                              'box_choices':box_snapshot(conn,chosen,archived_categories)})
                if plan.get('delivery_included'): free_delivery=True
                continue
            p=checkout_rules.purchasable_product(conn, line.id, archived_categories)
            lines.append(product_options.reserve(conn, p, line))
        subtotal = sum(x['line_halalas'] for x in lines)
        amounts = checkout_rules.priced_amounts(conn, order.coupon_code, subtotal, z, cfg, shipping_halalas=0 if free_delivery else None, phone_normalized=order.phone)
        total = amounts['total']
        if order.expected_total_halalas is not None and order.expected_total_halalas != total:
            raise HTTPException(409, {'code':'quote_changed','message':'تغير إجمالي الطلب؛ أعد تطبيق الكود وراجع المبلغ قبل الإرسال'})
        if order.method=='moyasar' and total<=0:
            # A zero-total invoice can never be paid; fail before creating an
            # order whose stock and coupon would be trapped in setup failure.
            raise HTTPException(409,'إجمالي الطلب صفر؛ أكمل الطلب عبر واتساب أو التحويل بدل الدفع الإلكتروني')
        oid=uuid.uuid4().hex[:12].upper()
        token=secrets.token_urlsafe(25)
        invtoken=secrets.token_urlsafe(26) if order.method=='moyasar' else None
        status='awaiting_payment' if order.method=='moyasar' else ('awaiting_transfer' if order.method=='bank' else 'awaiting_confirmation')
        # The provider mode is frozen on the order: rotating keys later must
        # never reinterpret a test invoice as real payment (or vice versa).
        payment_mode=('test' if PAYMENT_KEY.startswith('sk_test_') else
                      'live' if PAYMENT_KEY.startswith('sk_live_') else 'unknown') if order.method=='moyasar' else None
        created_at=datetime.now(timezone.utc)
        expires_at=reservation_deadline(order.method,cfg,created_at)
        conn.execute('''INSERT INTO orders (id,token,created,customer,phone,phone_normalized,reservation_expires_at,zone_id,district,address,notes,items_json,subtotal,shipping,total,method,payment_status,invoice_token,payment_mode,delivery_date,delivery_window_start,delivery_window_end,delivery_city,created_epoch_us)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                     (oid,token,created_at.isoformat(),order.customer.strip(),order.phone,order.phone,expires_at,z['id'],z['district'] or z['city'],order.address.strip(),(order.notes.strip()+('\nرابط الموقع: '+order.location_url if order.location_url else '')).strip(),json.dumps(lines,ensure_ascii=False),subtotal,amounts['shipping'],total,order.method,status,invtoken,payment_mode,slot['date'],slot['window_start'],slot['window_end'],slot['city'],operations.epoch_us(created_at)))
        review_minutes=int(cfg.get('pending_review_minutes','0'))
        if review_minutes:
            due=(datetime.now(timezone.utc)+timedelta(minutes=review_minutes)).isoformat()
            conn.execute('UPDATE orders SET review_due_at=? WHERE id=?',(due,oid))
        conn.execute('UPDATE orders SET transfer_account_json=? WHERE id=?',(json.dumps(destination,ensure_ascii=False),oid))
        conn.execute('INSERT INTO checkout_requests(request_key,fingerprint,order_id) VALUES (?,?,?)',(order.request_key,fingerprint,oid))
        product_options.save_reservations(conn, oid, [*lines, *box_reservations])
        order_event(conn, oid, 'order_created', '', 'new', f"طريقة الطلب: {order.method} · التوصيل: {slot['label']}")
        coupons.record(conn, oid, amounts)
        if order.method in ('whatsapp','bank'):notifications.enqueue(conn,oid)
    payment_url=None
    if order.method=='moyasar':
        # Hosted invoice: credentials remain server-side; never accept amount from client.
        try:
            invoice=await moyasar_call('POST','/invoices',{'amount':total,'currency':'SAR',
                    'description':f'Leaf reef order {oid}',
                    'success_url':f'{PUBLIC_URL}/status?ref={quote(oid)}&token={quote(token)}',
                    'back_url':f'{PUBLIC_URL}/status?ref={quote(oid)}&token={quote(token)}',
                    'callback_url':f'{PUBLIC_URL}/api/moyasar/invoice-callback/{quote(invtoken)}',
                    # Lets admin recovery find an invoice whose creation
                    # response was lost before its id could be stored.
                    'metadata':{'order_id':oid}})
        except HTTPException:
            with db() as conn:
                database.begin_write(conn)
                conn.execute('UPDATE orders SET payment_status=? WHERE id=?',('payment_setup_failed',oid))
                order_event(conn, oid, 'payment_setup_failed', status, 'payment_setup_failed')
            raise
        invoice_id=invoice.get('id') if isinstance(invoice,dict) else None
        payment_url=invoice.get('url') if isinstance(invoice,dict) else None
        if not valid_invoice_id(invoice_id) or not trusted_invoice_url(payment_url):
            # Fail safely rather than redirect to an untrusted URL.
            with db() as conn:
                database.begin_write(conn)
                conn.execute('UPDATE orders SET payment_status=? WHERE id=?',('payment_setup_failed',oid))
                order_event(conn, oid, 'payment_setup_failed', status, 'payment_setup_failed')
            raise HTTPException(502,'تعذر تجهيز الفاتورة الإلكترونية، حاول لاحقًا')
        with db() as conn:
            conn.execute('UPDATE orders SET invoice_id=?, invoice_url=? WHERE id=?',(invoice_id,payment_url,oid))
            order_event(conn, oid, 'invoice_created', '', str(invoice_id)[:90])
    return {'id':oid,'token':token,'total':total,'payment_status':status,'payment_url':payment_url,
            'delivery':slot,
            'reservation_expires_at':expires_at,
            'message':'تم إنشاء الطلب، ولم يتم تأكيد الدفع بعد',
            'whatsapp':cfg['whatsapp'] if order.method=='whatsapp' else None}


def valid_invoice_id(value):
    return isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,128}', value) is not None


def trusted_invoice_url(value):
    """Only allow the payment provider's HTTPS invoice host."""
    if not isinstance(value, str) or any(c.isspace() or ord(c) < 32 for c in value) or '\\' in value:
        return False
    try:
        parsed = urlsplit(value)
    except ValueError:
        return False
    return parsed.scheme == 'https' and parsed.netloc.lower() == 'checkout.moyasar.com' and parsed.path.startswith('/invoices/')


# Public order-status reads must not let a tracking-link holder hammer the
# payment provider through us: at most 3 provider pulls per invoice per
# minute on the public path. The provider callback and the authenticated
# admin check bypass the budget so a genuine payment is never delayed.
RECONCILE_PUBLIC_LIMIT=3
RECONCILE_PUBLIC_WINDOW_SECONDS=60
_reconcile_public_attempts={}

def _reconcile_public_allowed(invoice_id):
    now=time.monotonic()
    attempts=[t for t in _reconcile_public_attempts.get(invoice_id,[])
              if now-t<RECONCILE_PUBLIC_WINDOW_SECONDS]
    if len(attempts)>=RECONCILE_PUBLIC_LIMIT:
        _reconcile_public_attempts[invoice_id]=attempts
        return False
    if len(_reconcile_public_attempts)>=4096 and invoice_id not in _reconcile_public_attempts:
        for key in [k for k,v in _reconcile_public_attempts.items()
                    if not v or now-v[-1]>=RECONCILE_PUBLIC_WINDOW_SECONDS]:
            del _reconcile_public_attempts[key]
        if len(_reconcile_public_attempts)>=4096:return False
    attempts.append(now)
    _reconcile_public_attempts[invoice_id]=attempts
    return True


TERMINAL_PAYMENT_STATUSES = ('refunded', 'expired', 'canceled')


def _record_waste(conn, live, terminal_state, source='payment_terminal'):
    """Explicit waste record for prepared goods that will not be sold.

    Shared by terminal-payment closure (source='payment_terminal') and
    admin cancellation from preparing/delivering (source='order_cancel').
    Quantities/costs come from the frozen items_json snapshot, tracked
    and untracked alike. Idempotent: a second attempt finds the
    waste_recorded event and writes nothing, so the two paths can never
    double-record. Stock itself is not touched here — reservations were
    already deducted and are consumed, never restored, by the caller.
    """
    oid = live['id']
    if conn.execute("SELECT 1 FROM order_events WHERE order_id=? AND event_type='waste_recorded'",
                    (oid,)).fetchone():
        return False
    try:
        items = json.loads(live['items_json'])
    except (TypeError, ValueError):
        items = []
    lines = [{'id': x.get('id'), 'name': x.get('name'),
              'variant_id': x.get('variant_id', 'default'),
              'quantity': x.get('quantity'),
              'unit_halalas': x.get('unit_halalas'),
              'cost_halalas': x.get('cost_halalas'),
              'stock_tracked': bool(x.get('stock_tracked'))}
             for x in items if isinstance(x, dict)
             and type(x.get('quantity')) is int and x['quantity'] > 0]
    actor, ip = admin_auth.current_actor()
    # Direct insert: order_event truncates notes, waste quantities must not.
    conn.execute('INSERT INTO order_events (order_id,created,event_type,previous,current,note,actor,ip) '
                 'VALUES (?,?,?,?,?,?,?,?)',
                 (oid, utc_now(), 'waste_recorded', live['fulfilment_status'],
                  'canceled' if live['fulfilment_status'] != 'delivered' else 'delivered',
                  json.dumps({'reason': 'waste', 'source': source,
                              'terminal_payment_status': terminal_state,
                              'items': lines}, ensure_ascii=False),
                  actor, ip))
    for line in lines:
        if isinstance(line['id'], str):
            audit(conn, 'inventory_adjusted', line['id'],
                  {'order_id': oid},
                  {'reason': 'waste', 'source': source,
                   'order_id': oid, 'terminal_payment_status': terminal_state,
                   'variant_id': line['variant_id'],
                   'stock_tracked': line['stock_tracked'],
                   'quantity': line['quantity'], 'delta': -line['quantity']})
    return True


def _close_terminal_order(conn, oid, terminal_state, note):
    """Close an order whose payment reached a terminal provider state.

    Runs inside the caller's transaction. Before preparation
    (new/accepted) held stock and the coupon are released; once
    preparation/delivery started (or the order was delivered) prepared
    stock is consumed with an explicit waste record instead of being
    restored. Already-cancelled orders and repeated calls release
    nothing twice: reservations only move while 'held', the coupon
    release and the waste record are each idempotent.
    """
    live = conn.execute('SELECT * FROM orders WHERE id=?', (oid,)).fetchone()
    if not live or live['fulfilment_status'] == 'canceled':
        return False
    old_fulfilment = live['fulfilment_status']
    if old_fulfilment == 'delivered':
        # Delivered is already closed and monotonic; only the waste and
        # coupon settlement remain, once.
        if conn.execute("SELECT 1 FROM order_events WHERE order_id=? AND event_type='waste_recorded'",
                        (oid,)).fetchone():
            return False
        product_options.finish_reservations(conn, oid, restore=False)
        coupons.release(conn, oid)
        _record_waste(conn, live, terminal_state)
        return True
    prepared = old_fulfilment in ('preparing', 'delivering')
    product_options.finish_reservations(conn, oid, restore=not prepared)
    coupons.release(conn, oid)
    if prepared:
        _record_waste(conn, live, terminal_state)
    conn.execute("UPDATE orders SET fulfilment_status='canceled',"
                 'reservation_expiry_retry_at=NULL WHERE id=?', (oid,))
    order_event(conn, oid, 'fulfilment_changed', old_fulfilment, 'canceled', note)
    return True


async def reconcile_invoice(row, *, force=False):
    # A locally terminal payment never calls the provider again, but an
    # order left open by older manual handling is still closed now.
    if row['payment_status'] in TERMINAL_PAYMENT_STATUSES:
        if _row_value(row, 'fulfilment_status') != 'canceled':
            with db() as conn:
                database.begin_write(conn)
                _close_terminal_order(
                    conn, row['id'], row['payment_status'],
                    'أُغلق الطلب تلقائيًا بعد حالة دفع نهائية لدى مزود الدفع')
        return row['payment_status']
    if not valid_invoice_id(row['invoice_id']): return row['payment_status']
    # payment_setup_failed is NOT terminal: a recovered orphan invoice may
    # still prove payment (see recover_order_payment).
    if not force and not _reconcile_public_allowed(row['invoice_id']):
        return row['payment_status']
    invoice = await moyasar_call('GET', f"/invoices/{row['invoice_id']}")
    # Never trust browser return URLs or callback bodies as payment evidence.
    if not (isinstance(invoice,dict) and invoice.get('id') == row['invoice_id'] and invoice.get('currency') == 'SAR'
            and type(invoice.get('amount')) is int and invoice['amount'] == row['total']):
        return row['payment_status']
    remote = invoice.get('status')
    if remote == 'paid':
        # Mode frozen at order creation; legacy rows without it fall back to
        # the current key prefix, preserving their historical behaviour.
        try:
            mode = row['payment_mode']
        except (KeyError, IndexError):
            mode = None
        if mode is None:
            mode = 'test' if PAYMENT_KEY.startswith('sk_test_') else 'live'
        if mode not in ('test', 'live'):
            return row['payment_status']
        new_state = 'test_paid' if mode == 'test' else 'paid'
    elif remote in TERMINAL_PAYMENT_STATUSES:
        # Preserve the provider's own terminal state: expired stays
        # expired, it is not rewritten as canceled.
        new_state = remote
    else:
        return row['payment_status']
    with db() as conn:
        database.begin_write(conn)
        live = conn.execute('SELECT payment_status,invoice_id,total,refunded_halalas FROM orders WHERE id=?', (row['id'],)).fetchone()
        if not live: return row['payment_status']
        old = live['payment_status']
        if live['invoice_id'] != row['invoice_id'] or live['total'] != row['total']:
            return old
        # Never regress a confirmed payment on a stale provider response.
        allowed = {
            'awaiting_payment': {'paid', 'test_paid', 'refunded', 'expired', 'canceled'},
            'payment_setup_failed': {'paid', 'test_paid', 'refunded', 'expired', 'canceled'},
            'paid': {'refunded'}, 'test_paid': {'refunded'},
        }
        if new_state == old or new_state not in allowed.get(old, set()):
            return old
        payment = _paid_provider_payment(invoice, row)
        provider_refunded = (_payment_refunded_halalas(payment, row['total'])
                             if payment else 0)
        if new_state == 'refunded':
            provider_refunded = row['total']
        refunded = max(live['refunded_halalas'] or 0, provider_refunded)
        updated = conn.execute('UPDATE orders SET payment_status=?,'
                               'payment_id=COALESCE(?,payment_id),refunded_halalas=?,'
                               'refund_status=CASE WHEN ? >= total THEN \'refunded\' '
                               'WHEN ? > 0 THEN \'partial\' ELSE refund_status END '
                               'WHERE id=? AND payment_status=? AND invoice_id=? AND total=?',
                               (new_state, payment['id'] if payment else None,
                                refunded, refunded, refunded,
                                row['id'], old, row['invoice_id'], row['total']))
        if updated.rowcount != 1:
            current = conn.execute('SELECT payment_status FROM orders WHERE id=?', (row['id'],)).fetchone()
            return current['payment_status'] if current else old
        order_event(conn, row['id'], 'provider_payment', old, new_state)
        if new_state in TERMINAL_PAYMENT_STATUSES:
            # Same transaction: stock/coupon release or waste settlement
            # can never diverge from the recorded terminal state.
            _close_terminal_order(
                conn, row['id'], new_state,
                'أُغلق الطلب تلقائيًا بعد حالة دفع نهائية لدى مزود الدفع')
        if new_state=='paid':
            # Owner must learn about a paid Moyasar order, not only
            # WhatsApp/bank ones. Same durable queue; no new live sending.
            notifications.enqueue(conn, row['id'])
        return new_state


@app.post('/api/moyasar/invoice-callback/{callback_token}')
async def invoice_callback(callback_token: str):
    with db() as conn:
        row=conn.execute('SELECT * FROM orders WHERE invoice_token=? AND method=?',(callback_token,'moyasar')).fetchone()
    if not row: raise HTTPException(404)
    # Do not trust webhook body or status. Pull confirmed invoice from Moyasar server using secret key.
    await reconcile_invoice(row, force=True)
    return {'received':True}


@app.get('/api/orders/{oid}')
async def public_order(oid: str, token: str):
    with db() as conn:
        row=conn.execute('SELECT * FROM orders WHERE id=? AND token=?',(oid,token)).fetchone()
    if not row: raise HTTPException(404)
    # Opportunistic expiry for this order; Moyasar orders are only
    # cancelled after provider proof inside expire_due_orders.
    await expire_due_orders(order_id=oid)
    with db() as conn:
        row=conn.execute('SELECT * FROM orders WHERE id=? AND token=?',(oid,token)).fetchone()
    # Payment status is NOT taken from the user redirect URL. A provider
    # outage shows the last recorded state instead of failing the page.
    if row['method']=='moyasar':
        try:
            status = await reconcile_invoice(row)
        except HTTPException:
            status = row['payment_status']
    else:
        status = row['payment_status']
    result=order_payload(row); result['status']=status
    if status in ('paid','test_paid') or status in TERMINAL_PAYMENT_STATUSES: result['reservation_expires_at']=None
    with db() as conn:
        result['whatsapp_url']=order_whatsapp_url(config(conn), row['id'])
        result['discount']=coupons.order_discount(conn,row['id'])
    if row['method']=='moyasar' and status not in ('paid','test_paid','refunded','expired','canceled') and valid_invoice_id(row['invoice_id']) and trusted_invoice_url(row['invoice_url']):
        result['payment_url']=row['invoice_url']
    return result


@app.post('/api/admin/orders/{oid}/check-payment')
async def check_order_payment(oid:str,_:bool=Depends(auth)):
    with db() as conn:
        row=conn.execute('SELECT * FROM orders WHERE id=?',(oid,)).fetchone()
    if not row:raise HTTPException(404)
    if row['method']!='moyasar':raise HTTPException(400,'التحويل اليدوي يحتاج مراجعة حساب المنشأة')
    if not valid_invoice_id(row['invoice_id']):raise HTTPException(409,'لا توجد فاتورة مرتبطة يمكن فحصها؛ راجع مزود الدفع قبل الإلغاء')
    status=await reconcile_invoice(row, force=True)
    labels = {
        'awaiting_payment': 'بانتظار الدفع؛ لا يوجد تأكيد دفع جديد',
        'paid': 'مدفوع',
        'test_paid': 'دفع اختباري فقط، وليس تحصيلًا حقيقيًا',
        'expired': 'فاتورة منتهية',
        'canceled': 'دفع ملغى',
        'refunded': 'دفع مسترد',
        'payment_setup_failed': 'تعذر إعداد الفاتورة',
    }
    label = labels.get(status, 'تحتاج مراجعة')
    closed='؛ وأُغلق الطلب وسُوّي الحجز تلقائيًا' if status in TERMINAL_PAYMENT_STATUSES else ''
    return {'payment_status':status,'message':f'الحالة المسجلة: {label}{closed}'}


class PaymentRecovery(BaseModel):
    # Legacy orders created before invoice metadata existed cannot be proven
    # unpaid by API lookup alone; the owner confirms a dashboard check.
    confirm_no_provider_invoice: bool = False
    note: str = Field(default='', max_length=250)


def _provider_invoice_matches(invoice, row):
    return (isinstance(invoice, dict) and valid_invoice_id(invoice.get('id'))
            and invoice.get('currency') == 'SAR'
            and type(invoice.get('amount')) is int and invoice['amount'] == row['total'])


@app.post('/api/admin/orders/{oid}/recover-payment')
async def recover_order_payment(oid:str, payload:PaymentRecovery, _:bool=Depends(auth)):
    """Cancel an unpaid Moyasar order after proving non-payment at provider.

    Finds the invoice by stored id or by order_id metadata (orphan invoices
    whose creation response was lost), cancels still-payable invoices at the
    provider, then releases stock reservations and the coupon use. A paid
    invoice is reconciled and never cancelled here.
    """
    with db() as conn:
        row=conn.execute('SELECT * FROM orders WHERE id=?',(oid,)).fetchone()
    if not row:raise HTTPException(404)
    if row['method']!='moyasar':raise HTTPException(400,'الاسترداد متاح لطلبات الدفع الإلكتروني فقط')
    if row['fulfilment_status']=='canceled':
        return {'ok':True,'already_canceled':True,'payment_status':row['payment_status']}
    if row['payment_status']=='refunded':
        # Settlement path: close with stock release or a waste record,
        # exactly as a provider-reported refund does in reconcile.
        with db() as conn:
            database.begin_write(conn)
            _close_terminal_order(conn,oid,'refunded',
                                  payload.note.strip() or 'أُغلق الطلب بعد تسوية الدفع المسترد')
        return {'ok':True,'payment_status':'refunded','fulfilment':'canceled',
                'message':'سُوّي الدفع المسترد وأُغلق الطلب'}
    if row['fulfilment_status']=='delivered':raise HTTPException(409,'طلب مسلّم لا يُلغى من مسار الاسترداد')
    if row['payment_status'] in ('paid','test_paid'):
        raise HTTPException(409,'الطلب مدفوع؛ استخدم استرداد الدفع قبل الإلغاء')
    if row['payment_status'] not in ('awaiting_payment','payment_setup_failed','expired','canceled'):
        raise HTTPException(409,'حالة الدفع الحالية لا تسمح بالاسترداد')
    invoices=[]
    if valid_invoice_id(row['invoice_id']):
        invoice=await moyasar_call('GET', f"/invoices/{row['invoice_id']}")
        if not _provider_invoice_matches(invoice,row) or invoice['id']!=row['invoice_id']:
            raise HTTPException(409,'بيانات الفاتورة لدى المزود لا تطابق الطلب؛ لم يتغير شيء')
        invoices=[invoice]
    else:
        listing=await moyasar_call('GET', f"/invoices?metadata[order_id]={quote(oid)}")
        found=listing.get('invoices') if isinstance(listing,dict) else None
        if not isinstance(found,list):
            raise HTTPException(502,'تعذر التحقق من فواتير المزود؛ لم يتغير شيء')
        for invoice in found:
            metadata=invoice.get('metadata') if isinstance(invoice,dict) else None
            if not isinstance(metadata,dict) or metadata.get('order_id')!=oid:
                continue
            if not _provider_invoice_matches(invoice,row):
                raise HTTPException(409,'وجدت فاتورة مرتبطة بالطلب بمبلغ مختلف؛ راجع مزود الدفع يدويًا')
            invoices.append(invoice)
    paid=[inv for inv in invoices if inv.get('status')=='paid']
    if paid:
        # Attach the orphan invoice and reconcile truthfully; never cancel.
        invoice=paid[0]
        with db() as conn:
            database.begin_write(conn)
            if not valid_invoice_id(row['invoice_id']):
                conn.execute('UPDATE orders SET invoice_id=?,invoice_url=? WHERE id=?',
                             (invoice['id'], invoice.get('url') if trusted_invoice_url(invoice.get('url')) else None, oid))
                order_event(conn,oid,'invoice_recovered','','paid','وجدت فاتورة مدفوعة مرتبطة بالطلب لدى المزود')
            live=conn.execute('SELECT * FROM orders WHERE id=?',(oid,)).fetchone()
        status=await reconcile_invoice(live, force=True)
        raise HTTPException(409,f'الفاتورة مدفوعة لدى المزود وسُجلت الحالة {status}؛ لم يُلغ الطلب')
    unknown=[inv for inv in invoices if inv.get('status') not in
             ('initiated','on_hold','expired','canceled','failed','voided')]
    if unknown:
        raise HTTPException(409,'حالة فاتورة لدى المزود غير محسومة؛ راجعها يدويًا قبل الإلغاء')
    if not invoices and not payload.confirm_no_provider_invoice:
        raise HTTPException(409,'لا توجد فاتورة مرتبطة برقم الطلب لدى المزود. إن تحققت من لوحة المزود أنه لا توجد فاتورة لهذا الطلب، أكّد ذلك صراحة لإلغاء الطلب وتحرير الحجز')
    for invoice in invoices:
        if invoice.get('status') in ('initiated','on_hold'):
            canceled=await moyasar_call('PUT', f"/invoices/{invoice['id']}/cancel")
            if not _provider_invoice_matches(canceled,row) or canceled.get('status')!='canceled' or canceled['id']!=invoice['id']:
                raise HTTPException(502,'تعذر إلغاء الفاتورة لدى المزود بصورة مؤكدة؛ لم يُلغ الطلب')
    note=payload.note.strip() or ('أُلغي بعد ثبوت عدم الدفع لدى مزود الدفع' if invoices
                                  else 'أُلغي بعد تأكيد المالك عدم وجود فاتورة لدى المزود')
    with db() as conn:
        database.begin_write(conn)
        live=conn.execute('SELECT * FROM orders WHERE id=?',(oid,)).fetchone()
        if live['fulfilment_status']=='canceled':
            return {'ok':True,'already_canceled':True,'payment_status':live['payment_status']}
        if invoices and not valid_invoice_id(live['invoice_id']):
            conn.execute('UPDATE orders SET invoice_id=? WHERE id=?',(invoices[0]['id'],oid))
        terminal='expired' if invoices and all(inv.get('status')=='expired' for inv in invoices) else 'canceled'
        coupon_released=_cancel_unpaid_order(conn,oid,note,'payment_recovery_canceled',
                                             payment_status=terminal)
    return {'ok':True,'payment_status':'canceled','fulfilment':'canceled',
            'coupon_released':coupon_released,
            'message':'أُلغي الطلب وحُرّر حجز المخزون'+(' وأُعيد استخدام الكود' if coupon_released else '')}


class RefundRequest(BaseModel):
    # Omitted amount refunds everything still refundable. Amounts are
    # integer halalas and are always re-validated against the server-side
    # order total and the provider's own refunded figure.
    amount_halalas: int | None = Field(default=None, ge=1, strict=True)
    note: str = Field(default='', max_length=250)


# A refund claim younger than this is treated as in flight: a second
# request must not clear it and race the first provider call. The
# provider timeout is 15s, so a claim older than this whose refund the
# provider proves absent may safely be retried.
REFUND_CLAIM_STALE_SECONDS = 120


def _provider_payments(invoice):
    payments = invoice.get('payments') if isinstance(invoice, dict) else None
    return [p for p in payments if isinstance(p, dict)] if isinstance(payments, list) else []


def _payment_refunded_halalas(payment, total):
    for key in ('refunded', 'refunded_amount', 'amount_refunded'):
        value = payment.get(key)
        if type(value) is int and value >= 0:
            return min(value, total)
    return total if payment.get('status') == 'refunded' else 0


def _paid_provider_payment(invoice, row):
    """The provider payment that actually paid this invoice, if provable."""
    for payment in _provider_payments(invoice):
        if (valid_invoice_id(payment.get('id'))
                and payment.get('status') in ('paid', 'refunded')
                and type(payment.get('amount')) is int
                and payment['amount'] == row['total']):
            return payment
    return None


def _finalize_refund(conn, oid, amount, payment_id, note):
    """Record a provider-confirmed refund inside the caller's transaction.

    Only the holder of the matching pending claim finalizes, so a retry
    after a lost response records the refund exactly once. A full refund
    settles and closes the order through the terminal-state path.
    """
    live = conn.execute('SELECT * FROM orders WHERE id=?', (oid,)).fetchone()
    if not live:
        raise HTTPException(404)
    if live['refund_status'] != 'processing' or live['refund_pending_halalas'] != amount:
        if live['payment_status'] == 'refunded' and live['refunded_halalas'] >= live['total']:
            return {'ok': True, 'already_refunded': True,
                    'payment_status': 'refunded',
                    'refunded_halalas': live['refunded_halalas']}
        raise HTTPException(409, 'تغيرت حالة الاسترداد؛ راجع الطلب قبل إعادة المحاولة')
    refunded = min(live['total'], live['refunded_halalas'] + amount)
    full = refunded >= live['total']
    conn.execute(
        'UPDATE orders SET payment_id=?,refunded_halalas=?,refund_pending_halalas=0,'
        'refund_claimed_at=NULL,refund_status=?,payment_status=? WHERE id=?',
        (payment_id, refunded, 'refunded' if full else 'partial',
         'refunded' if full else live['payment_status'], oid))
    order_event(conn, oid, 'payment_refunded' if full else 'payment_partially_refunded',
                live['payment_status'], 'refunded' if full else 'paid',
                note or f'استرداد {amount} هللة عبر مزود الدفع')
    audit(conn, 'payment_refunded', oid, None,
          {'amount_halalas': amount, 'refunded_halalas': refunded,
           'payment_id': payment_id, 'full': full})
    if full:
        _close_terminal_order(conn, oid, 'refunded',
                              'أُغلق الطلب بعد استرداد كامل عبر مزود الدفع')
    return {'ok': True, 'already_refunded': False,
            'payment_status': 'refunded' if full else 'paid',
            'refund_status': 'refunded' if full else 'partial',
            'amount_halalas': amount, 'refunded_halalas': refunded,
            'remaining_halalas': live['total'] - refunded,
            'message': 'تم الاسترداد الكامل وإغلاق الطلب' if full
                       else 'تم الاسترداد الجزئي'}


@app.post('/api/admin/orders/{oid}/refund')
async def refund_order_payment(oid: str, payload: RefundRequest, _: bool = Depends(auth)):
    """Refund a genuinely paid Moyasar order through the provider.

    The paid payment is discovered from the provider invoice (never from
    the browser), claimed in the database before the provider call, and
    finalized only on provider confirmation. A lost provider response
    leaves the claim in place; a later retry first proves from the
    provider whether the refund landed, so it can never refund twice.
    test_paid is not genuine payment and is always refused.
    """
    with db() as conn:
        row = conn.execute('SELECT * FROM orders WHERE id=?', (oid,)).fetchone()
    if not row:
        raise HTTPException(404)
    if row['method'] != 'moyasar':
        raise HTTPException(400, 'الاسترداد عبر المزود متاح لطلبات الدفع الإلكتروني فقط')
    if row['payment_status'] == 'test_paid' or _row_value(row, 'payment_mode') == 'test':
        raise HTTPException(409, 'دفع الاختبار ليس تحصيلًا حقيقيًا ولا يُسترد')
    if row['payment_status'] == 'refunded' and row['refunded_halalas'] >= row['total']:
        return {'ok': True, 'already_refunded': True, 'payment_status': 'refunded',
                'refunded_halalas': row['refunded_halalas'],
                'message': 'المبلغ مسترد بالكامل من قبل'}
    if row['payment_status'] != 'paid':
        raise HTTPException(409, 'الاسترداد متاح للطلبات المدفوعة حقيقيًا فقط')
    if not valid_invoice_id(row['invoice_id']):
        raise HTTPException(409, 'لا توجد فاتورة مرتبطة يمكن الاسترداد منها؛ راجع مزود الدفع')
    invoice = await moyasar_call('GET', f"/invoices/{row['invoice_id']}")
    if not _provider_invoice_matches(invoice, row) or invoice['id'] != row['invoice_id']:
        raise HTTPException(409, 'بيانات الفاتورة لدى المزود لا تطابق الطلب؛ لم يتغير شيء')
    payment = _paid_provider_payment(invoice, row)
    if payment is None:
        raise HTTPException(409, 'لم تُوجد دفعة مدفوعة مطابقة داخل فاتورة المزود؛ لم يتغير شيء')
    payment_id = payment['id']
    provider_refunded = _payment_refunded_halalas(payment, row['total'])
    note = payload.note.strip()
    with db() as conn:
        database.begin_write(conn)
        live = conn.execute('SELECT * FROM orders WHERE id=?', (oid,)).fetchone()
        if live['payment_status'] != 'paid':
            raise HTTPException(409, 'تغيرت حالة الدفع؛ راجع الطلب قبل الاسترداد')
        if live['refund_status'] == 'processing' and live['refund_pending_halalas'] > 0:
            pending = live['refund_pending_halalas']
            if provider_refunded >= live['refunded_halalas'] + pending:
                # The earlier attempt landed but its response was lost.
                return _finalize_refund(conn, oid, pending, payment_id, note)
            claimed_at = None
            if live['refund_claimed_at']:
                try:
                    claimed_at = datetime.fromisoformat(live['refund_claimed_at'])
                except ValueError:
                    claimed_at = None
            fresh = (claimed_at is not None
                     and datetime.now(timezone.utc) - claimed_at
                     < timedelta(seconds=REFUND_CLAIM_STALE_SECONDS))
            if fresh:
                raise HTTPException(409, 'يوجد استرداد جارٍ لهذا الطلب؛ انتظر ثم راجع الحالة')
            # Stale claim and the provider proves the refund never
            # landed: clear it and fall through to a fresh claim.
            conn.execute("UPDATE orders SET refund_status=NULL,refund_pending_halalas=0,"
                         'refund_claimed_at=NULL WHERE id=?', (oid,))
            live = conn.execute('SELECT * FROM orders WHERE id=?', (oid,)).fetchone()
        if provider_refunded > live['refunded_halalas']:
            # A refund made outside the system: adopt the provider truth
            # before deciding what remains refundable.
            discovered = provider_refunded - live['refunded_halalas']
            full = provider_refunded >= live['total']
            conn.execute(
                'UPDATE orders SET payment_id=?,refunded_halalas=?,refund_status=?,'
                'payment_status=? WHERE id=?',
                (payment_id, provider_refunded, 'refunded' if full else 'partial',
                 'refunded' if full else 'paid', oid))
            order_event(conn, oid,
                        'payment_refunded' if full else 'payment_partially_refunded',
                        'paid', 'refunded' if full else 'paid',
                        f'اكتُشف استرداد {discovered} هللة لدى مزود الدفع')
            if full:
                _close_terminal_order(conn, oid, 'refunded',
                                      'أُغلق الطلب بعد اكتشاف استرداد كامل لدى المزود')
                return {'ok': True, 'already_refunded': True,
                        'payment_status': 'refunded',
                        'refunded_halalas': provider_refunded,
                        'message': 'المبلغ مسترد بالكامل لدى المزود وسُوّي الطلب'}
            live = conn.execute('SELECT * FROM orders WHERE id=?', (oid,)).fetchone()
        remaining = live['total'] - live['refunded_halalas']
        amount = payload.amount_halalas if payload.amount_halalas is not None else remaining
        if amount < 1 or amount > remaining:
            raise HTTPException(409, 'مبلغ الاسترداد يتجاوز المتبقي القابل للاسترداد')
        claimed = conn.execute(
            "UPDATE orders SET payment_id=?,refund_status='processing',"
            'refund_pending_halalas=?,refund_claimed_at=? WHERE id=? '
            "AND payment_status='paid' AND (refund_status IS NULL OR refund_status='partial')",
            (payment_id, amount, utc_now(), oid))
        if claimed.rowcount != 1:
            raise HTTPException(409, 'يوجد استرداد جارٍ لهذا الطلب؛ انتظر ثم راجع الحالة')
    try:
        result = await moyasar_call('POST', f'/payments/{payment_id}/refund',
                                    {'amount': amount})
    except HTTPException:
        # Ambiguous: the refund may have landed. Keep the claim; a retry
        # reconciles against the provider before ever refunding again.
        raise HTTPException(502, 'تعذر تأكيد الاسترداد لدى المزود؛ لم تُسجل نتيجة بعد، أعد المحاولة لاحقًا للتحقق دون استرداد مكرر')
    confirmed = (isinstance(result, dict) and result.get('id') == payment_id
                 and (result.get('status') == 'refunded'
                      or _payment_refunded_halalas(result, row['total'])
                      >= provider_refunded + amount))
    if not confirmed:
        raise HTTPException(502, 'رد مزود الدفع لا يؤكد الاسترداد؛ أعد المحاولة لاحقًا للتحقق دون استرداد مكرر')
    with db() as conn:
        database.begin_write(conn)
        return _finalize_refund(conn, oid, amount, payment_id, note)


class ReservationExtension(BaseModel):
    # Omitted minutes extend by the method's configured duration.
    minutes: int | None = Field(default=None, ge=1, le=10080, strict=True)
    note: str = Field(default='', max_length=250)


@app.post('/api/admin/orders/{oid}/extend-reservation')
def extend_order_reservation(oid:str, payload:ReservationExtension, _:bool=Depends(auth)):
    """Owner extension of an unpaid reservation deadline."""
    with db() as conn:
        database.begin_write(conn)
        row=conn.execute('SELECT * FROM orders WHERE id=?',(oid,)).fetchone()
        if not row:raise HTTPException(404)
        if row['fulfilment_status'] in ('canceled','delivered') or row['payment_status'] not in UNPAID_PAYMENT_STATUSES:
            raise HTTPException(409,'تمديد الحجز متاح للطلبات غير المدفوعة غير المغلقة فقط')
        cfg=config(conn)
        minutes=payload.minutes or reservation_settings(cfg)[f"reservation_expiry_{row['method']}_minutes"]
        now=datetime.now(timezone.utc)
        current=None
        if row['reservation_expires_at']:
            try:
                current=datetime.fromisoformat(row['reservation_expires_at'])
                if current.tzinfo is None:current=current.replace(tzinfo=timezone.utc)
            except ValueError:
                current=None
        base=max(now,current) if current else now
        expires_at=(base+timedelta(minutes=minutes)).isoformat()
        conn.execute('UPDATE orders SET reservation_expires_at=?,reservation_expiry_retry_at=NULL WHERE id=?',
                     (expires_at,oid))
        order_event(conn,oid,'reservation_extended',row['reservation_expires_at'] or '',
                    expires_at,payload.note.strip() or f'مدّد المالك حجز الطلب {minutes} دقيقة')
    return {'ok':True,'reservation_expires_at':expires_at,'message':'تم تمديد حجز الطلب'}


def _cancel_unpaid_order(conn, oid, note, event_type, payment_status='canceled'):
    """Cancel an unpaid order in the caller's transaction.

    Releases held stock reservations and the coupon use, and records both
    the payment and fulfilment transitions. Returns whether a coupon use
    was returned, or None when the order was already cancelled. Callers
    must already have proven non-payment where a provider is involved.
    """
    live=conn.execute('SELECT * FROM orders WHERE id=?',(oid,)).fetchone()
    if live['fulfilment_status']=='canceled':
        return None
    if live['payment_status'] in ('paid','test_paid','refunded') or live['fulfilment_status']=='delivered':
        raise HTTPException(409,'تغيرت حالة الطلب؛ لم يُلغ')
    old_payment,old_fulfilment=live['payment_status'],live['fulfilment_status']
    # The provider's own terminal state wins: an expired invoice is not
    # rewritten as canceled, here or by a later sweep.
    final_payment=old_payment if old_payment in ('expired','canceled') else payment_status
    conn.execute("UPDATE orders SET payment_status=?,fulfilment_status='canceled',"
                 'reservation_expiry_retry_at=NULL WHERE id=?',(final_payment,oid))
    prepared=old_fulfilment in ('preparing','delivering')
    product_options.finish_reservations(conn,oid,restore=old_fulfilment in ('new','accepted'))
    coupon_released=coupons.release(conn,oid)
    if prepared:
        _record_waste(conn,live,final_payment)
    order_event(conn,oid,event_type,old_payment,final_payment,note)
    order_event(conn,oid,'fulfilment_changed',old_fulfilment,'canceled',note)
    return coupon_released


def _defer_reservation_expiry(oid, now, reason):
    """Leave an unprovable Moyasar order for a later safe retry."""
    retry=(now+timedelta(minutes=RESERVATION_EXPIRY_RETRY_MINUTES)).isoformat()
    with db() as conn:
        database.begin_write(conn)
        live=conn.execute('SELECT payment_status,fulfilment_status FROM orders WHERE id=?',(oid,)).fetchone()
        if not live or live['fulfilment_status']!='new' or live['payment_status'] not in UNPAID_PAYMENT_STATUSES:
            return
        conn.execute('UPDATE orders SET reservation_expiry_retry_at=? WHERE id=?',(retry,oid))
        order_event(conn,oid,'reservation_expiry_deferred',live['payment_status'],
                    live['payment_status'],reason)


async def _expire_moyasar_order(row, now):
    """Expire one due Moyasar order only after proving non-payment.

    Returns 'expired', 'paid' or 'deferred'. Any provider uncertainty
    (unreachable, mismatched, unknown status, or no invoice found) defers
    with backoff; the order is never cancelled by guessing.
    """
    oid=row['id']
    try:
        if valid_invoice_id(row['invoice_id']):
            invoice=await moyasar_call('GET', f"/invoices/{row['invoice_id']}")
            if not _provider_invoice_matches(invoice,row) or invoice['id']!=row['invoice_id']:
                _defer_reservation_expiry(oid,now,'بيانات الفاتورة لدى المزود لا تطابق الطلب؛ أُجّل انتهاء الحجز للمراجعة')
                return 'deferred'
            invoices=[invoice]
        else:
            listing=await moyasar_call('GET', f"/invoices?metadata[order_id]={quote(oid)}")
            found=listing.get('invoices') if isinstance(listing,dict) else None
            if not isinstance(found,list):
                _defer_reservation_expiry(oid,now,'تعذر التحقق من فواتير المزود؛ أُجّل انتهاء الحجز')
                return 'deferred'
            invoices=[]
            for invoice in found:
                metadata=invoice.get('metadata') if isinstance(invoice,dict) else None
                if not isinstance(metadata,dict) or metadata.get('order_id')!=oid:
                    continue
                if not _provider_invoice_matches(invoice,row):
                    _defer_reservation_expiry(oid,now,'وجدت فاتورة مرتبطة بالطلب بمبلغ مختلف؛ أُجّل انتهاء الحجز للمراجعة')
                    return 'deferred'
                invoices.append(invoice)
    except HTTPException:
        _defer_reservation_expiry(oid,now,'تعذر الاتصال بمزود الدفع؛ أُجّل انتهاء الحجز لإعادة المحاولة')
        return 'deferred'
    paid=[inv for inv in invoices if inv.get('status')=='paid']
    if paid:
        invoice=paid[0]
        with db() as conn:
            database.begin_write(conn)
            if not valid_invoice_id(row['invoice_id']):
                conn.execute('UPDATE orders SET invoice_id=?,invoice_url=? WHERE id=?',
                             (invoice['id'], invoice.get('url') if trusted_invoice_url(invoice.get('url')) else None, oid))
                order_event(conn,oid,'invoice_recovered','','paid','وجدت فاتورة مدفوعة مرتبطة بالطلب لدى المزود')
            live=conn.execute('SELECT * FROM orders WHERE id=?',(oid,)).fetchone()
        await reconcile_invoice(live)
        return 'paid'
    if not invoices:
        _defer_reservation_expiry(oid,now,'لا توجد فاتورة مرتبطة برقم الطلب لدى المزود؛ أُجّل انتهاء الحجز لمراجعة المالك')
        return 'deferred'
    if any(inv.get('status') not in ('initiated','on_hold','expired','canceled','failed','voided')
           for inv in invoices):
        _defer_reservation_expiry(oid,now,'حالة فاتورة لدى المزود غير محسومة؛ أُجّل انتهاء الحجز للمراجعة')
        return 'deferred'
    try:
        for invoice in invoices:
            if invoice.get('status') in ('initiated','on_hold'):
                canceled=await moyasar_call('PUT', f"/invoices/{invoice['id']}/cancel")
                if not _provider_invoice_matches(canceled,row) or canceled.get('status')!='canceled' or canceled['id']!=invoice['id']:
                    _defer_reservation_expiry(oid,now,'تعذر إلغاء الفاتورة لدى المزود بصورة مؤكدة؛ أُجّل انتهاء الحجز')
                    return 'deferred'
    except HTTPException:
        _defer_reservation_expiry(oid,now,'تعذر إلغاء الفاتورة لدى المزود؛ أُجّل انتهاء الحجز لإعادة المحاولة')
        return 'deferred'
    with db() as conn:
        database.begin_write(conn)
        live=conn.execute('SELECT * FROM orders WHERE id=?',(oid,)).fetchone()
        if live['fulfilment_status']!='new' or live['payment_status'] not in UNPAID_PAYMENT_STATUSES:
            return 'deferred'
        if not valid_invoice_id(live['invoice_id']):
            conn.execute('UPDATE orders SET invoice_id=? WHERE id=?',(invoices[0]['id'],oid))
        terminal='expired' if all(inv.get('status')=='expired' for inv in invoices) else 'canceled'
        _cancel_unpaid_order(conn,oid,'انتهت مهلة حجز الطلب بعد ثبوت عدم الدفع لدى مزود الدفع',
                             'reservation_expired',payment_status=terminal)
    return 'expired'


async def expire_due_orders(now=None, limit=20, order_id=None, phone_normalized=None):
    """Cancel due unpaid reservations and release stock and coupons.

    Runs from the in-app background loop and opportunistically at safe
    entry points (checkout, customer order status), so no external cron
    is assumed. Only orders still in fulfilment 'new' expire: paid orders
    and orders the owner has accepted/confirmed never expire. Legacy
    orders without a stored deadline are left for the owner.
    """
    now=now or datetime.now(timezone.utc)
    placeholders=','.join('?' for _ in UNPAID_PAYMENT_STATUSES)
    query=('SELECT * FROM orders WHERE reservation_expires_at IS NOT NULL '
           "AND reservation_expires_at<=? AND fulfilment_status='new' "
           f'AND payment_status IN ({placeholders}) '
           'AND (reservation_expiry_retry_at IS NULL OR reservation_expiry_retry_at<=?)')
    params=[now.isoformat(), *UNPAID_PAYMENT_STATUSES, now.isoformat()]
    if order_id:
        query+=' AND id=?';params.append(order_id)
    if phone_normalized:
        query+=' AND phone_normalized=?';params.append(phone_normalized)
    query+=' ORDER BY reservation_expires_at LIMIT ?';params.append(limit)
    # Selection only: end with ROLLBACK on PostgreSQL so a sweep with no
    # due orders publishes no commit boundary ahead of the caller's own
    # transaction (checkout creation must stay the first COMMIT).
    with db(read_only=True) as conn:
        candidates=[dict(r) for r in conn.execute(query,params)]
    result={'checked':len(candidates),'expired':0,'paid':0,'deferred':0}
    for row in candidates:
        if row['method']=='moyasar':
            outcome=await _expire_moyasar_order(row,now)
        else:
            outcome='deferred'
            with db() as conn:
                database.begin_write(conn)
                live=conn.execute('SELECT * FROM orders WHERE id=?',(row['id'],)).fetchone()
                # Re-check inside the write transaction: the owner may have
                # extended, confirmed or paid the order since selection.
                if (live['fulfilment_status']=='new'
                        and live['payment_status'] in UNPAID_PAYMENT_STATUSES
                        and live['reservation_expires_at']
                        and live['reservation_expires_at']<=now.isoformat()):
                    _cancel_unpaid_order(conn,row['id'],
                                         'انتهت مهلة حجز الطلب دون تأكيد الدفع',
                                         'reservation_expired')
                    outcome='expired'
        result[outcome]+=1
    return result


async def _reservation_expiry_loop():
    while True:
        try:
            await expire_due_orders()
        except Exception:
            # A failed sweep (for example the database being briefly
            # unavailable) must not kill the loop; deadlines are stored,
            # so the next sweep or safe entry point retries them.
            pass
        await asyncio.sleep(RESERVATION_SWEEP_INTERVAL_SECONDS)


def electronic_payment_readiness():
    """Configuration status only; never expose credentials or imply provider qualification."""
    if DB_BACKEND == 'postgres-manual':
        return 'manual_backend'
    if DB_BACKEND == 'postgres-preview':
        return 'preview_backend'
    if not PAYMENT_KEY or not PUBLIC_URL:
        return 'missing_configuration'
    if PAYMENT_KEY.startswith('sk_live_'):
        return 'live_configured' if ALLOW_LIVE_PAYMENTS else 'live_blocked'
    if PAYMENT_KEY.startswith('sk_test_'):
        return 'test_configured'
    return 'unknown_configuration'


def _launch_counts(conn, cfg, archived, zones):
    """Server-side readiness counts.

    Saleable includes explicit packages: enabled, in a visible category,
    with at least one priced package in stock (untracked counts as in
    stock). Content counts (description/image) cover saleable products;
    untracked counts every enabled visible product with an untracked
    package, priced or not.
    """
    visible = {r['id'] for r in conn.execute(
        'SELECT id FROM categories WHERE enabled=1') if r['id'] not in archived}
    counts = {'saleable': 0, 'hidden': 0, 'unpriced': 0, 'out_of_stock': 0,
              'missing_description': 0, 'missing_image': 0, 'untracked': 0}
    saleable_categories = set()
    subscription_products = []
    for product in conn.execute(
            'SELECT * FROM products WHERE archived=0 AND enabled=1'):
        if product['cat'] not in visible:
            counts['hidden'] += 1
            continue
        subscription_products.append(dict(product))
        options = product_options.read_options(product)
        packages = product_options.package_options(
            product, include_unavailable=True, cfg=options)
        if any(package.get('stock') is None for package in packages):
            counts['untracked'] += 1
        if not packages:
            counts['unpriced'] += 1
        elif not product_options.package_options(product, cfg=options):
            counts['out_of_stock'] += 1
        else:
            counts['saleable'] += 1
            saleable_categories.add(product['cat'])
            if not (product['description'] or '').strip():
                counts['missing_description'] += 1
            if not product['image']:
                counts['missing_image'] += 1
    counts['empty_visible_categories'] = len(visible - saleable_categories)
    methods = []
    if cfg.get('whatsapp_active') == '1' and re.fullmatch(
            r'9665[0-9]{8}', cfg.get('whatsapp', '')):
        methods.append('whatsapp')
    if cfg.get('bank_active') == '1' and (
            transfer_accounts.available(conn, cfg) or cfg.get('bank_iban')):
        methods.append('bank')
    if (cfg.get('moyasar_active') == '1'
            and electronic_payment_readiness() == 'live_configured'):
        methods.append('moyasar')
    counts['methods'] = methods
    counts['enabled_zones'] = sum(1 for z in zones if z['enabled'])
    counts['subscription_products'] = subscription_products
    return counts


def launch_blockers(conn, cfg, archived, zones):
    """Reasons the shop must not open, as [{code,label,count}]."""
    counts = _launch_counts(conn, cfg, archived, zones)
    checks = [
        ('no_saleable_products', 'لا يوجد منتج قابل للبيع',
         counts['saleable'] == 0, 0),
        ('unpriced_enabled_products', 'منتجات مفعّلة بلا سعر معتمد',
         counts['unpriced'] > 0, counts['unpriced']),
        ('hidden_enabled_products', 'منتجات مفعّلة في أقسام مخفية',
         counts['hidden'] > 0, counts['hidden']),
        ('no_delivery_zones', 'لا توجد مناطق توصيل مفعّلة',
         counts['enabled_zones'] == 0, 0),
        ('no_payment_method', 'لا توجد طريقة طلب أو دفع مهيأة',
         not counts['methods'], 0),
        ('missing_delivery_policy', 'سياسة التوصيل غير محفوظة',
         not cfg.get('storefront_delivery_policy', '').strip(), 0),
        ('missing_returns_policy', 'سياسة الاسترجاع غير محفوظة',
         not cfg.get('storefront_returns_policy', '').strip(), 0),
        ('missing_privacy_policy', 'سياسة الخصوصية غير محفوظة',
         not cfg.get('storefront_privacy_policy', '').strip(), 0),
        ('missing_terms', 'الشروط والأحكام غير محفوظة',
         not cfg.get('storefront_terms', '').strip(), 0),
        ('missing_description', 'منتجات قابلة للبيع بلا وصف',
         counts['missing_description'] > 0, counts['missing_description']),
        ('missing_image', 'منتجات قابلة للبيع بلا صورة',
         counts['missing_image'] > 0, counts['missing_image']),
    ]
    return [{'code': code, 'label': label, 'count': count}
            for code, label, blocked, count in checks if blocked]


def launch_review(conn, cfg, archived, zones):
    """Saved configuration checks only; no claim of operational approval."""
    counts = _launch_counts(conn, cfg, archived, zones)
    methods = counts['methods']
    subscription_cities_active = [z for z in zones if z['enabled'] and not z['district']]
    offers = subscriptions.public(conn, counts['subscription_products'],
                                  subscription_cities_active)
    subscription_plans = offers['plans'] if offers else []
    subscription_read = DB_BACKEND in database.POSTGRES_BACKENDS and os.getenv('LEAFREEF_ALLOW_SUBSCRIPTION_ADMIN_READ','0')=='1'
    subscription_write = subscription_read and os.getenv('LEAFREEF_ALLOW_SUBSCRIPTION_ADMIN_WRITE','0')=='1'
    delivery_document=delivery.parse_document(cfg.get(delivery.KEY))
    enabled_cities={delivery.normalize_city(z['city']) for z in zones if z['enabled']}
    cities_using_defaults=sum(1 for city in enabled_cities if city not in delivery_document)
    return {'delivery_schedule_saved':bool(enabled_cities) and not cities_using_defaults,
            'cities_using_default_delivery_schedule':cities_using_defaults,
            'subscription_review':{'weekly_offers':sum(p['cadence']=='weekly' for p in subscription_plans),
                                    'monthly_offers':sum(p['cadence']=='monthly' for p in subscription_plans),
                                    'active_cities':len(subscription_cities_active),
                                    'inquiry_visible':bool(subscription_plans and subscription_cities_active and ALLOW_CHECKOUT and cfg['shop_active']=='1' and 'whatsapp' in methods),
                                    'admin_read':subscription_read,'enrollment':subscription_write,
                                    'activation':subscription_write and os.getenv('LEAFREEF_ALLOW_SUBSCRIPTION_ACTIVATION','0')=='1',
                                    'collection':subscription_write and os.getenv('LEAFREEF_ALLOW_SUBSCRIPTION_COLLECTION','0')=='1',
                                    'renewal':subscription_write and os.getenv('LEAFREEF_ALLOW_SUBSCRIPTION_RENEWAL','0')=='1',
                                    'delivery':subscription_write and os.getenv('LEAFREEF_ALLOW_SUBSCRIPTION_DELIVERY_OPERATIONS','0')=='1',
                                    'purchase':subscription_purchase_gate(),
                                    'customer_link':subscription_purchase_gate() or subscription_complete_admin_gate()},
            'saleable_products':counts['saleable'],
            'hidden_enabled_products':counts['hidden'],
            'unpriced_enabled_products':counts['unpriced'],
            'out_of_stock_enabled_products':counts['out_of_stock'],
            'missing_description_products':counts['missing_description'],
            'missing_image_products':counts['missing_image'],
            'empty_visible_categories':counts['empty_visible_categories'],
            'untracked_enabled_products':counts['untracked'],
            'launch_blockers':launch_blockers(conn, cfg, archived, zones),
            'enabled_delivery_zones':counts['enabled_zones'],
            'configured_methods':methods,
            'delivery_policy_saved':bool(cfg.get('storefront_delivery_policy','').strip()),
            'returns_policy_saved':bool(cfg.get('storefront_returns_policy','').strip()),
            'privacy_policy_saved':bool(cfg.get('storefront_privacy_policy','').strip()),
            'terms_saved':bool(cfg.get('storefront_terms','').strip()),
            'checkout_gate_open':ALLOW_CHECKOUT,'shop_active_saved':cfg['shop_active']=='1'}


def _admin_product(row, owner):
    product={**dict(row), 'options':product_options.read_options(row)}
    product['stock_untracked']=any(
        package.get('stock') is None
        for package in product_options.package_options(
            row, include_unavailable=True, cfg=product['options']))
    if not owner:
        product['options'].pop('cost_halalas', None)
        product['options']['variants']=[
            {k:v for k,v in variant.items() if k!='cost_halalas'}
            for variant in product['options'].get('variants', [])]
        product.pop('options_json', None)
    return product


@app.get('/api/admin/data')
def admin_data(identity=Depends(auth)):
    with db() as conn:
        from app.operations import order_summary
        operations_summary = order_summary(conn)
        archived=archived_category_ids(conn)
        orders=[dict(r) for r in conn.execute("SELECT o.id,o.created,o.customer,o.phone,o.zone_id,o.district,o.address,o.notes,o.items_json,o.subtotal,o.shipping,o.total,o.method,o.payment_status,o.fulfilment_status,o.review_due_at,o.admin_note,o.delivered_at,o.transfer_account_json,o.delivery_date,o.delivery_window_start,o.delivery_window_end,o.delivery_city,o.reservation_expires_at,o.payment_mode,o.refund_status,o.refunded_halalas,o.refund_pending_halalas,(o.invoice_id IS NOT NULL) AS has_invoice, CASE WHEN z.district='' THEN o.district ELSE z.city END AS city FROM orders o LEFT JOIN zones z ON z.id=o.zone_id WHERE o.fulfilment_status IN ('new','accepted','preparing','delivering') OR (o.fulfilment_status='delivered' AND o.payment_status IN ('awaiting_payment','awaiting_transfer','awaiting_confirmation','payment_setup_failed','expired','canceled')) OR o.id IN (SELECT id FROM orders ORDER BY created DESC,id DESC LIMIT 250) ORDER BY o.created DESC,o.id DESC")]
        discounts=coupons.order_discounts(conn,[o['id'] for o in orders])
        for saved in orders:saved['discount']=discounts.get(saved['id'])
        zones=[dict(r) for r in conn.execute('SELECT * FROM zones ORDER BY city,district')]
        cfg=config(conn)
        owner=identity['role']=='owner'
        if not owner:
            for saved in orders:
                try:
                    items=json.loads(saved['items_json'])
                    saved['items_json']=json.dumps(
                        [{k:v for k,v in item.items() if k!='cost_halalas'}
                         if isinstance(item,dict) else item for item in items],
                        ensure_ascii=False)
                except (TypeError,ValueError):
                    pass
            # Money destinations and the full audit trail are owner-only;
            # operators/viewers get the operational view without them.
            cfg={**cfg,'bank_iban':'','bank_name':'','bank_owner':''}
        return {'config':cfg, 'launch_gate_open':ALLOW_CHECKOUT,
                'me':{'username':identity['username'],'role':identity['role'],
                      'bootstrap':identity['bootstrap']},
                'launch_review':launch_review(conn,cfg,archived,zones),
                'electronic_payment_readiness':electronic_payment_readiness(),
                'transfer_accounts':transfer_accounts.list_accounts(conn) if owner else [],
                'categories':[{**dict(r),'archived':r['id'] in archived} for r in conn.execute('SELECT * FROM categories ORDER BY sort,id')],
                'products':[_admin_product(r, owner) for r in conn.execute('SELECT * FROM products ORDER BY sort')],
                'audit':[dict(r) for r in conn.execute('SELECT * FROM audit_log ORDER BY id DESC LIMIT 80')] if owner else [],
                'zones':zones,
                'delivery_schedule':delivery.admin_view(conn),
                'cities':[z for z in zones if z['district']==''],
                'orders':orders, 'operations_summary':operations_summary}


@app.get('/api/admin/reports/{name}')
def admin_report(name: str, request: Request, _=Depends(auth)):
    if name not in reports.REPORTS:
        raise HTTPException(404, 'التقرير غير موجود')
    def parse_date(value):
        if not value:
            return None
        try:
            return datetime.strptime(value, '%Y-%m-%d').date()
        except ValueError:
            raise HTTPException(400, 'صيغة التاريخ YYYY-MM-DD')
    try:
        with db() as conn:
            report = reports.REPORTS[name](
                conn, parse_date(request.query_params.get('from')),
                parse_date(request.query_params.get('to')))
    except ValueError as error:
        raise HTTPException(400, str(error))
    if request.query_params.get('format') == 'csv':
        return Response(
            reports.report_csv(name, report), media_type='text/csv',
            headers={'Content-Disposition':
                     f'attachment; filename="leafreef-{name}.csv"'})
    return report


SOCIAL_PLATFORMS = {'tiktok': 'تيك توك', 'instagram': 'إنستغرام', 'snapchat': 'سناب شات'}


def valid_social_url(platform, url):
    if not url:
        return True
    if any(character.isspace() or ord(character) < 32 for character in url) or '\\' in url:
        return False
    try:
        parsed = urlsplit(url)
    except ValueError:
        return False
    domain = f'{platform}.com'
    return parsed.scheme == 'https' and parsed.netloc.lower() in (domain, f'www.{domain}')


class AdminConfig(BaseModel):
    # Owner-only launch-gate override; audited, never stored in config.
    launch_override_reason: str = Field(default='', max_length=300)
    announcement_text: str = Field(default='', max_length=180)
    announcement_enabled: bool = False
    storefront_headline: str = Field(default='', max_length=80)
    storefront_subtitle: str = Field(default='', max_length=100)
    storefront_footnote: str = Field(default='', max_length=160)
    storefront_promo_title: str = Field(default='', max_length=90)
    storefront_promo_text: str = Field(default='', max_length=220)
    storefront_promo_enabled: bool = False
    storefront_about: str = Field(default='', max_length=300)
    storefront_about_title: str = Field(default='', max_length=60)
    storefront_order_title: str = Field(default='', max_length=60)
    storefront_order_steps: str = Field(default='', max_length=420)
    storefront_hero_photo_mode: Literal['legacy', 'none'] = 'legacy'
    storefront_journey_title: str = Field(default='', max_length=60)
    storefront_journey_steps: str = Field(default='', max_length=420)
    storefront_journey_enabled: bool = False
    storefront_tiktok_url: str = Field(default='', max_length=500)
    storefront_instagram_url: str = Field(default='', max_length=500)
    storefront_snapchat_url: str = Field(default='', max_length=500)
    storefront_delivery_policy: str = Field(default='', max_length=1000)
    storefront_returns_policy: str = Field(default='', max_length=1000)
    storefront_privacy_policy: str = Field(default='', max_length=4000)
    storefront_terms: str = Field(default='', max_length=4000)
    shipping_note: str | None = Field(default=None, max_length=160)
    storefront_featured_ids: list[str] = Field(default_factory=list, max_length=6)
    shop_active: bool
    whatsapp: str = Field(default='',max_length=20)
    whatsapp_active: bool
    bank_active: bool
    bank_name: str = Field(default='',max_length=90)
    bank_iban: str = Field(default='',max_length=40)
    bank_owner: str = Field(default='',max_length=90)
    moyasar_active: bool
    minimum_halalas: int = Field(ge=0,le=1000000)
    pending_review_minutes: int = Field(default=0,ge=0,le=10080)
    reservation_expiry_moyasar_minutes: int = Field(default=30,ge=1,le=10080,strict=True)
    reservation_expiry_bank_minutes: int = Field(default=180,ge=1,le=10080,strict=True)
    reservation_expiry_whatsapp_minutes: int = Field(default=120,ge=1,le=10080,strict=True)
    max_active_unpaid_orders_per_phone: int = Field(default=2,ge=1,le=100,strict=True)
    max_orders_per_phone_per_day: int = Field(default=5,ge=1,le=100,strict=True)


# Config keys whose change can redirect money or open/close the store.
# Their before/after values are audited (IBAN masked to last 4); no secret
# or payment key ever lives in config, so nothing here can leak one.
AUDITED_CONFIG_KEYS=('shop_active','whatsapp','whatsapp_active','bank_active',
                     'bank_name','bank_iban','bank_owner','moyasar_active')

def _transfer_snapshot(row):
    if not row:return None
    return {'kind':row['kind'],'name':row['name'],'owner':row['owner'],
            'reference':mask_reference(row['reference']),'enabled':bool(row['enabled'])}

@app.put('/api/admin/config')
def save_config(payload: AdminConfig, request: Request, _: bool=Depends(auth)):
    if DB_BACKEND in database.NO_ELECTRONIC_PAYMENT_BACKENDS and payload.moyasar_active:
        raise HTTPException(409,'وضع التشغيل الحالي لا يتيح الدفع الإلكتروني')
    phone=re.sub(r'\D','',payload.whatsapp)
    if phone and not re.fullmatch(r'9665\d{8}',phone): raise HTTPException(400,'رقم واتساب يجب أن يبدأ بـ 9665')
    if payload.shop_active and not ALLOW_CHECKOUT:
        raise HTTPException(409, 'فتح استقبال الطلبات مقفل من إعدادات الخادم LEAFREEF_ALLOW_CHECKOUT')
    if payload.shop_active and not phone and payload.whatsapp_active: raise HTTPException(400,'أدخل رقم واتساب أو عطّل خيار واتساب')
    bank_iban=''
    if payload.bank_iban.strip():
        try:bank_iban=validate_saudi_iban(payload.bank_iban)
        except ValueError as error:raise HTTPException(400,str(error))
    if payload.bank_active and not bank_iban:
        with db() as conn:
            if not conn.execute('SELECT 1 FROM transfer_accounts WHERE enabled=1').fetchone():raise HTTPException(400,'أضف حساب تحويل مفعّلًا أولًا')
    if payload.moyasar_active and not (PAYMENT_KEY and PUBLIC_URL and (not PAYMENT_KEY.startswith('sk_live_') or ALLOW_LIVE_PAYMENTS)): raise HTTPException(409,'أضف مفتاح ميسر وPUBLIC_URL في إعدادات الخادم وافتح بوابة الدفع الحي عند استخدام مفتاح حي')
    values={**payload.model_dump(exclude={'launch_override_reason'}), 'whatsapp':phone,'bank_iban':bank_iban}
    if values.get('shipping_note') is None:values.pop('shipping_note',None)
    if 'pending_review_minutes' not in payload.model_fields_set:values.pop('pending_review_minutes',None)
    for key in RESERVATION_SETTING_DEFAULTS:
        if key not in payload.model_fields_set: values.pop(key,None)
    storefront_keys = (
        'announcement_text', 'announcement_enabled',
        'storefront_headline', 'storefront_subtitle', 'storefront_footnote',
        'storefront_promo_title', 'storefront_promo_text', 'storefront_promo_enabled',
        'storefront_about', 'storefront_featured_ids', 'storefront_delivery_policy', 'storefront_returns_policy',
        'storefront_privacy_policy', 'storefront_terms',
        'storefront_about_title', 'storefront_order_title', 'storefront_order_steps',
        'storefront_hero_photo_mode',
        'storefront_journey_title', 'storefront_journey_steps', 'storefront_journey_enabled',
        *(f'storefront_{platform}_url' for platform in SOCIAL_PLATFORMS),
    )
    for key in storefront_keys:
        if key not in payload.model_fields_set: values.pop(key,None)
    for key in ('announcement_text','storefront_headline','storefront_subtitle',
                'storefront_footnote','storefront_promo_title','storefront_promo_text','storefront_about','storefront_delivery_policy','storefront_returns_policy','storefront_privacy_policy','storefront_terms','shipping_note'):
        if key in values: values[key]=values[key].strip()
    for key in ('storefront_about_title', 'storefront_order_title', 'storefront_journey_title'):
        if key in values:
            values[key] = values[key].strip()
    if 'storefront_order_steps' in values:
        steps = [line.strip() for line in values['storefront_order_steps'].splitlines() if line.strip()]
        values['storefront_order_steps'] = '\n'.join(steps)
    if 'storefront_journey_steps' in values:
        steps = [line.strip() for line in values['storefront_journey_steps'].splitlines() if line.strip()]
        if len(steps) > 4 or any(len(step) > 100 for step in steps):
            raise HTTPException(400, 'أدخل حتى أربع خطوات، كل خطوة لا تتجاوز 100 حرف')
        values['storefront_journey_steps'] = '\n'.join(steps)
    for platform, name in SOCIAL_PLATFORMS.items():
        key = f'storefront_{platform}_url'
        if key in values:
            url = values[key].strip()
            if not valid_social_url(platform, url):
                raise HTTPException(400, f'أدخل رابط {name} كاملًا يبدأ بـ https:// ومن نطاق المنصة')
            values[key] = url
    with db() as conn:
        database.begin_write(conn)
        before_cfg=config(conn)
        if payload.shop_active and before_cfg.get('shop_active')!='1':
            # Opening transition only: closing is never blocked, and
            # re-saving while already open does not re-litigate content.
            proposed={**before_cfg}
            for k,v in values.items():
                proposed[k]='1' if v is True else '0' if v is False else str(v)
            zones=[dict(r) for r in conn.execute('SELECT * FROM zones')]
            blockers=launch_blockers(conn,proposed,archived_category_ids(conn),zones)
            if blockers:
                reason=payload.launch_override_reason.strip()
                if len(reason)<5:
                    raise HTTPException(409,{
                        'code':'launch_blocked',
                        'message':'لا يمكن فتح المتجر بعد: '+ '، '.join(
                            b['label']+(f" ({b['count']})" if b['count'] else '')
                            for b in blockers),
                        'blockers':blockers})
                audit(conn,'shop_launch_override','config',None,
                      {'reason':reason,'blockers':blockers},request=request)
        legacy_before=_transfer_snapshot(conn.execute("SELECT kind,name,owner,reference,enabled FROM transfer_accounts WHERE id='legacy'").fetchone())
        if 'storefront_featured_ids' in values:
            ids=values['storefront_featured_ids']
            if len(set(ids))!=len(ids) or any(not conn.execute('SELECT 1 FROM products WHERE id=?',(pid,)).fetchone() for pid in ids):
                raise HTTPException(400,'اختر حتى ستة منتجات موجودة دون تكرار')
            values['storefront_featured_ids']=json.dumps(ids)
        for k,v in values.items(): conn.execute('INSERT INTO config(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(k,'1' if v is True else '0' if v is False else str(v)))
        transfer_accounts.migrate_legacy(conn)
        before_audit={};after_audit={}
        for key in AUDITED_CONFIG_KEYS:
            if key not in values:continue
            stored='1' if values[key] is True else '0' if values[key] is False else str(values[key])
            previous=before_cfg.get(key,'')
            if previous!=stored:
                before_audit[key]=mask_reference(previous) if key=='bank_iban' else previous
                after_audit[key]=mask_reference(stored) if key=='bank_iban' else stored
        if after_audit:audit(conn,'config_updated','config',before_audit,after_audit,request=request)
        legacy_after=_transfer_snapshot(conn.execute("SELECT kind,name,owner,reference,enabled FROM transfer_accounts WHERE id='legacy'").fetchone())
        if legacy_after!=legacy_before:
            audit(conn,'transfer_account_created' if legacy_before is None else 'transfer_account_updated',
                  'legacy',legacy_before,legacy_after,request=request)
    return {'ok':True}


@app.post('/api/admin/transfer-accounts')
def create_transfer_account(value: transfer_accounts.Account, request: Request, _:bool=Depends(auth)):
    aid=uuid.uuid4().hex
    with db() as conn:
        database.begin_write(conn)
        if conn.execute('SELECT COUNT(*) FROM transfer_accounts').fetchone()[0]>=20:raise HTTPException(400,'الحد الأقصى 20 حسابًا')
        conn.execute('INSERT INTO transfer_accounts(id,kind,name,owner,reference,enabled) VALUES (?,?,?,?,?,?)',(aid,value.kind,value.name,value.owner,value.reference,int(value.enabled)))
        audit(conn,'transfer_account_created',aid,None,_transfer_snapshot(value.model_dump()),request=request)
    return {'id':aid}


@app.put('/api/admin/transfer-accounts/{aid}')
def update_transfer_account(aid:str,value:transfer_accounts.Account,request:Request,_:bool=Depends(auth)):
    with db() as conn:
        database.begin_write(conn)
        before=_transfer_snapshot(conn.execute('SELECT kind,name,owner,reference,enabled FROM transfer_accounts WHERE id=?',(aid,)).fetchone())
        if before is None:raise HTTPException(404)
        conn.execute('UPDATE transfer_accounts SET kind=?,name=?,owner=?,reference=?,enabled=? WHERE id=?',(value.kind,value.name,value.owner,value.reference,int(value.enabled),aid))
        audit(conn,'transfer_account_updated',aid,before,_transfer_snapshot(value.model_dump()),request=request)
    return {'ok':True}


class ProductCreate(BaseModel):
    create_key: str | None = Field(default=None,pattern=r'^[a-f0-9]{32}$')
    name: str = Field(min_length=2,max_length=100)
    cat: str = Field(min_length=2,max_length=25)
    weight: int | None = Field(default=None, ge=1,le=50000)
    unit: Literal['جم','بوكس'] = 'جم'
    price_halalas: int | None = Field(default=None,ge=0,le=10000000)
    description: str = Field(default='', max_length=500)
    emoji: str = Field(default='🥬',max_length=8)
    enabled: bool = False

    @field_validator('name')
    @classmethod
    def clean_product_name(cls, value):
        if len(value.strip()) < 2: raise ValueError('أدخل اسم منتج واضحًا')
        return value.strip()


@app.post('/api/admin/products')
def create_product(product:ProductCreate, _:bool=Depends(auth)):
    if product.enabled and not product.price_halalas:raise HTTPException(400,'حدد السعر قبل تفعيل المنتج')
    with db() as conn:
        database.begin_write(conn)
        if product.create_key:
            previous=conn.execute('SELECT product_id FROM product_create_requests WHERE request_key=?',(product.create_key,)).fetchone()
            if previous:return {'id':previous['product_id']}
        require_assignable_category(conn,product.cat)
        pid='NEW-'+uuid.uuid4().hex[:10].upper()
        sort=(conn.execute('SELECT COALESCE(MAX(sort),0)+1 FROM products').fetchone()[0])
        conn.execute('''INSERT INTO products (id,cat,name,weight,unit,price_halalas,image,emoji,enabled,sort,description,archived,updated_at,price_approved)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                     (pid,product.cat,product.name.strip(),product.weight or 1,product.unit,product.price_halalas,None,product.emoji,int(product.enabled),sort,product.description.strip(),0,utc_now(),int(bool(product.enabled))))
        if product.create_key:conn.execute('INSERT INTO product_create_requests VALUES (?,?)',(product.create_key,pid))
        audit(conn, 'product_created', pid, None, {'name':product.name, 'weight':product.weight, 'price_halalas':product.price_halalas, 'enabled':product.enabled})
    return {'id':pid}


def audit(conn, action: str, target: str, before, after, request=None):
    # Actor/IP come from the request-scoped ContextVar set by auth (or
    # 'system' for background/provider actions) and are stored in their
    # own columns (migration 007) plus _actor/_ip inside after_json for
    # readers of older rows. Never a password or key.
    actor, ip = admin_auth.current_actor()
    if request is not None:
        ip = _request_ip(request)
        if actor == 'system':
            actor = ADMIN_USER
    if isinstance(after, dict):
        after = {**after, '_actor': actor, '_ip': ip}
    conn.execute('INSERT INTO audit_log (created,action,target,before_json,after_json,actor,ip) VALUES (?,?,?,?,?,?,?)',
                 (utc_now(), action, target, json.dumps(before, ensure_ascii=False) if before is not None else None,
                  json.dumps(after, ensure_ascii=False) if after is not None else None, actor, ip))


def archived_category_ids(conn):
    # Archive metadata lives in existing config so PostgreSQL needs no DDL grants.
    row=conn.execute("SELECT value FROM config WHERE key='archived_categories'").fetchone()
    if not row: return set()
    value=json.loads(row['value'])
    if not isinstance(value,list) or any(not isinstance(cid,str) for cid in value):
        raise RuntimeError('Invalid category archive metadata')
    return set(value)


def save_category_archives(conn, ids):
    conn.execute("INSERT INTO config(key,value) VALUES ('archived_categories',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                 (json.dumps(sorted(ids)),))


def require_assignable_category(conn, cid):
    if not conn.execute('SELECT 1 FROM categories WHERE id=?',(cid,)).fetchone():
        raise HTTPException(400,'القسم غير موجود')
    if cid in archived_category_ids(conn):
        raise HTTPException(409,'القسم محذوف؛ استعده أو اختر قسمًا آخر')


class CategoryUpdate(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    sort: int = Field(ge=0, le=100000)
    enabled: bool
    # Optional for compatibility with the existing category API clients.
    emoji: str | None = Field(default=None, max_length=8)
    description: str | None = Field(default=None, max_length=300)

    @field_validator('emoji')
    @classmethod
    def clean_emoji(cls, value):
        if value is None: return value
        return value.strip() or '🌿'

    @field_validator('description')
    @classmethod
    def clean_category_description(cls, value):
        return value.strip() if value is not None else None

    @field_validator('name')
    @classmethod
    def clean_name(cls, value):
        value = value.strip()
        if len(value) < 2:
            raise ValueError('أدخل اسم قسم واضحًا')
        return value


@app.post('/api/admin/categories')
def create_category(value: CategoryUpdate, _: bool=Depends(auth)):
    with db() as conn:
        database.begin_write(conn)
        if conn.execute('SELECT 1 FROM categories WHERE name=?', (value.name,)).fetchone():
            raise HTTPException(409, 'اسم القسم مستخدم بالفعل')
        cid = 'CAT-' + uuid.uuid4().hex[:12]
        conn.execute('INSERT INTO categories(id,name,emoji,description,sort,enabled) VALUES (?,?,?,?,?,?)',
                     (cid,value.name,value.emoji or '🌿',value.description or '',value.sort,int(value.enabled)))
        audit(conn,'category_created',cid,None,value.model_dump())
    return {'id':cid}


@app.post('/api/admin/products/{product_id}/duplicate')
def duplicate_product(product_id: str, _: bool=Depends(auth)):
    with db() as conn:
        database.begin_write(conn)
        old=conn.execute('SELECT * FROM products WHERE id=? AND archived=0',(product_id,)).fetchone()
        if not old: raise HTTPException(404,'المنتج غير موجود')
        require_assignable_category(conn,old['cat'])
        pid='NEW-'+uuid.uuid4().hex[:10].upper()
        conn.execute('INSERT INTO products(id,cat,name,weight,unit,price_halalas,image,emoji,enabled,sort,description,archived,updated_at,price_approved) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
          (pid,old['cat'],old['name'][:94]+' (نسخة)',old['weight'],old['unit'],old['price_halalas'],old['image'],old['emoji'],0,old['sort']+1,old['description'],0,utc_now(),0))
        audit(conn,'product_created',pid,None,{'copied_from':product_id,'enabled':False})
    return {'id':pid}


@app.put('/api/admin/categories/{category_id}')
def update_category(category_id: str, value: CategoryUpdate, _: bool=Depends(auth)):
    with db() as conn:
        database.begin_write(conn)
        old = conn.execute('SELECT * FROM categories WHERE id=?', (category_id,)).fetchone()
        if not old:
            raise HTTPException(404, 'القسم غير موجود')
        if category_id in archived_category_ids(conn):
            raise HTTPException(409,'استعد القسم المحذوف قبل تعديله أو إظهاره')
        if conn.execute('SELECT id FROM categories WHERE name=? AND id!=?', (value.name, category_id)).fetchone():
            raise HTTPException(409, 'اسم القسم مستخدم بالفعل')
        conn.execute('UPDATE categories SET name=?,sort=?,enabled=?,emoji=?,description=? WHERE id=?',
                     (value.name, value.sort, int(value.enabled),
                      old['emoji'] if value.emoji is None else value.emoji,
                      old['description'] if value.description is None else value.description,
                      category_id))
        new = dict(conn.execute('SELECT * FROM categories WHERE id=?', (category_id,)).fetchone())
        audit(conn, 'category_updated', category_id, dict(old), new)
    return {'ok': True}


class CategoryVisibility(BaseModel):
    enabled: bool


@app.put('/api/admin/categories/{category_id}/visibility')
def category_visibility(category_id: str, value: CategoryVisibility, _: bool=Depends(auth)):
    with db() as conn:
        database.begin_write(conn)
        require_assignable_category(conn,category_id)
        old=dict(conn.execute('SELECT * FROM categories WHERE id=?',(category_id,)).fetchone())
        if bool(old['enabled'])!=value.enabled:
            conn.execute('UPDATE categories SET enabled=? WHERE id=?',(int(value.enabled),category_id))
            audit(conn,'category_updated',category_id,old,{**old,'enabled':int(value.enabled)})
    return {'ok':True}


@app.post('/api/admin/categories/{category_id}/archive')
def archive_category(category_id: str, _: bool=Depends(auth)):
    with db() as conn:
        database.begin_write(conn)
        old=conn.execute('SELECT * FROM categories WHERE id=?',(category_id,)).fetchone()
        if not old: raise HTTPException(404,'القسم غير موجود')
        ids=archived_category_ids(conn)
        if category_id not in ids:
            ids.add(category_id)
            save_category_archives(conn,ids)
            conn.execute('UPDATE categories SET enabled=0 WHERE id=?',(category_id,))
            audit(conn,'category_archived',category_id,dict(old),{'archived':True,'enabled':0})
    return {'ok':True}


@app.post('/api/admin/categories/{category_id}/restore')
def restore_category(category_id: str, _: bool=Depends(auth)):
    with db() as conn:
        database.begin_write(conn)
        if not conn.execute('SELECT 1 FROM categories WHERE id=?',(category_id,)).fetchone():
            raise HTTPException(404,'القسم غير موجود')
        ids=archived_category_ids(conn)
        if category_id in ids:
            ids.remove(category_id)
            save_category_archives(conn,ids)
            conn.execute('UPDATE categories SET enabled=0 WHERE id=?',(category_id,))
            audit(conn,'category_restored',category_id,{'archived':True},{'archived':False,'enabled':0})
    return {'ok':True}


class BulkProducts(BaseModel):
    ids: list[str] = Field(min_length=1,max_length=50)
    action: Literal['disable','move']
    category_id: str | None = Field(default=None,max_length=25)


@app.put('/api/admin/products/bulk')
def bulk_products(value:BulkProducts,_:bool=Depends(auth)):
    if len(set(value.ids))!=len(value.ids):raise HTTPException(400,'قائمة المنتجات مكررة')
    with db() as conn:
        database.begin_write(conn)
        if value.action=='move': require_assignable_category(conn,value.category_id)
        rows=[]
        for pid in value.ids:
            row=conn.execute('SELECT * FROM products WHERE id=? AND archived=0',(pid,)).fetchone()
            if not row:raise HTTPException(409,'أحد المنتجات لم يعد متاحًا؛ حدّث القائمة وأعد التحديد')
            rows.append(row)
        for row in rows:
            changes={'enabled':0} if value.action=='disable' else {'cat':value.category_id}
            key=next(iter(changes))
            conn.execute(f'UPDATE products SET {key}=?,updated_at=? WHERE id=?',(changes[key],utc_now(),row['id']))
            audit(conn,'product_updated',row['id'],dict(row),{**dict(row),**changes})
    return {'updated':len(rows)}


class ProductUpdate(BaseModel):
    options: product_options.Options | None = None
    name: str | None = Field(default=None, min_length=2, max_length=100)
    cat: str | None = Field(default=None, min_length=2, max_length=25)
    description: str | None = Field(default=None, max_length=500)
    weight: int | None = Field(default=None, ge=1, le=50000)
    unit: Literal['جم','بوكس'] | None = None
    price_halalas: int | None = Field(default=None, ge=0, le=10000000)
    emoji: str | None = Field(default=None, max_length=8)
    enabled: bool | None = None
    sort: int | None = Field(default=None, ge=0, le=100000)


@app.put('/api/admin/products/{product_id}')
def update_product(product_id:str, value:ProductUpdate, identity=Depends(auth)):
    # PATCH-like partial update; explicit null price means unpriced/unavailable.
    changes=value.model_dump(exclude_unset=True)
    options_value=changes.pop('options', None)
    if 'options' in value.model_fields_set and options_value is None:
        raise HTTPException(400, 'لا يمكن إفراغ الخيارات')
    if not changes and options_value is None: raise HTTPException(400, 'لم تُرسل أي تغييرات')
    with db() as conn:
        database.begin_write(conn)
        old=conn.execute('SELECT * FROM products WHERE id=? AND archived=0',(product_id,)).fetchone()
        if not old: raise HTTPException(404)
        if 'cat' in changes and changes['cat']!=old['cat']: require_assignable_category(conn,changes['cat'])
        for key in ('name','description'):
            if key in changes and changes[key] is not None:changes[key]=changes[key].strip()
        for key in ('cat','weight','unit','name','emoji','sort'):
            if key in changes and changes[key] is None:raise HTTPException(400, 'لا يمكن إفراغ حقل مطلوب')
        if 'name' in changes and len(changes['name']) < 2: raise HTTPException(400,'أدخل اسم منتج واضحًا')
        effective = {**dict(old), **changes}
        if 'price_halalas' in changes:
            # Saving a price is the explicit admin approval; old V3 sample prices stay unapproved.
            changes['price_approved']=int(bool(changes['price_halalas']))
            effective['price_approved']=changes['price_approved']
        if options_value is not None and identity['role']!='owner':
            # Cost is owner-only and stripped from non-owner payloads;
            # preserve the stored values instead of wiping them on save.
            stored_options=product_options.read_options(old)
            options_value['cost_halalas']=stored_options.get('cost_halalas')
            stored_costs={v['id']:v.get('cost_halalas')
                          for v in stored_options.get('variants',[])}
            for variant in options_value.get('variants',[]):
                variant['cost_halalas']=stored_costs.get(variant['id'])
        proposed_options = options_value if options_value is not None else product_options.read_options(old)
        effective['options_json'] = json.dumps(proposed_options, ensure_ascii=False)
        enabling = effective['enabled'] and (changes.get('enabled') is True or 'price_halalas' in changes)
        if enabling:
            if proposed_options.get('package_mode', 'legacy') == 'legacy' \
                    and not product_options.legacy_default_available(effective, proposed_options):
                # Legacy sells the product's own base package; it cannot be turned
                # on without an approved, positive base price (explicit mode is the
                # way to sell unapproved-base products through configured packages).
                raise HTTPException(400, 'اعتمد سعر العبوة الأساسية قبل تفعيل البيع')
            if not product_options.has_sale_option(effective):
                raise HTTPException(400, 'اعتمد السعر صراحةً قبل تفعيل المنتج')
        if options_value is not None:
            product_options.configure(conn, product_id, old, value.options)
        changes['updated_at']=utc_now()
        assignments=','.join(f'{k}=?' for k in changes)
        conn.execute(f'UPDATE products SET {assignments} WHERE id=?', (*[int(v) if isinstance(v,bool) else v for v in changes.values()], product_id))
        current=dict(conn.execute('SELECT * FROM products WHERE id=?',(product_id,)).fetchone())
        audit(conn, 'product_updated', product_id, dict(old), current)
    return {'ok':True}


@app.post('/api/admin/products/{product_id}/archive')
def archive_product(product_id:str, _:bool=Depends(auth)):
    with db() as conn:
        old=conn.execute('SELECT * FROM products WHERE id=? AND archived=0',(product_id,)).fetchone()
        if not old:raise HTTPException(404)
        conn.execute('UPDATE products SET archived=1,enabled=0,updated_at=? WHERE id=?',(utc_now(), product_id))
        audit(conn, 'product_archived', product_id, dict(old), {'archived':1,'enabled':0})
    return {'ok':True}


@app.post('/api/admin/products/{product_id}/restore')
def restore_product(product_id:str, _:bool=Depends(auth)):
    with db() as conn:
        old=conn.execute('SELECT * FROM products WHERE id=? AND archived=1',(product_id,)).fetchone()
        if not old:raise HTTPException(404)
        conn.execute('UPDATE products SET archived=0,enabled=0,updated_at=? WHERE id=?',(utc_now(), product_id))
        audit(conn, 'product_restored', product_id, dict(old), {'archived':0,'enabled':0})
    return {'ok':True}


@app.post('/api/admin/products/{product_id}/image')
async def upload_product_image(product_id:str, image:UploadFile=File(...), _:bool=Depends(auth)):
    with db() as conn:
        old=conn.execute('SELECT * FROM products WHERE id=? AND archived=0',(product_id,)).fetchone()
    if not old:raise HTTPException(404)
    async with media_upload.staged_webp(image, MEDIA_PATH, MAX_UPLOAD_BYTES, max_side=1200) as (image_url, _):
        with db() as conn:
            cur=conn.execute('UPDATE products SET image=?, updated_at=? WHERE id=? AND archived=0',
                             (image_url, utc_now(), product_id))
            if cur.rowcount != 1:
                raise HTTPException(409,'المنتج لم يعد متاحًا للتعديل')
            audit(conn, 'product_image_updated', product_id, {'image':old['image']}, {'image':image_url})
    return {'ok':True,'image':image_url}


class CityInput(BaseModel):
    city: str = Field(min_length=2,max_length=80)
    fee_halalas: int = Field(ge=0,le=1000000)
    enabled: bool = True

    @field_validator('city')
    @classmethod
    def city_name(cls,value):
        value=' '.join(value.split())
        if len(value)<2:raise ValueError('أدخل اسم المدينة')
        return value


def check_city_name(conn,city,exclude=''):
    rows=conn.execute("SELECT id,city FROM zones WHERE district='' AND id!=?",(exclude,))
    if any(' '.join(row['city'].split()).casefold()==city.casefold() for row in rows):
        raise HTTPException(409,'المدينة مسجلة؛ عدّل رسومها بدل إضافتها مرتين')


@app.post('/api/admin/cities')
def create_city(value:CityInput,_:bool=Depends(auth)):
    with db() as conn:
        database.begin_write(conn)
        check_city_name(conn,value.city)
        zid=uuid.uuid4().hex[:12]
        conn.execute('INSERT INTO zones VALUES(?,?,?,?,?)',(zid,value.city,'',value.fee_halalas,int(value.enabled)))
        audit(conn,'city_created',zid,None,value.model_dump())
    return {'id':zid}


@app.put('/api/admin/cities/{zid}')
def update_city(zid:str,value:CityInput,_:bool=Depends(auth)):
    with db() as conn:
        database.begin_write(conn)
        old=conn.execute("SELECT * FROM zones WHERE id=? AND district=''",(zid,)).fetchone()
        if not old:raise HTTPException(404)
        check_city_name(conn,value.city,zid)
        conn.execute('UPDATE zones SET city=?,fee_halalas=?,enabled=? WHERE id=?',(value.city,value.fee_halalas,int(value.enabled),zid))
        delivery.rename_city(conn, old['city'], value.city, delivery_now())
        audit(conn,'city_updated',zid,dict(old),value.model_dump())
    return {'ok':True}


@app.get('/api/admin/delivery-schedule')
def delivery_schedule_read(_:bool=Depends(auth)):
    with db() as conn:
        return delivery.admin_view(conn)


@app.put('/api/admin/delivery-schedule')
def delivery_schedule_save(payload:delivery.Edit,_:bool=Depends(auth)):
    with db() as conn:
        database.begin_write(conn)
        known={delivery.normalize_city(row['city'])
               for row in conn.execute('SELECT city FROM zones')}
        if payload.city not in known:
            raise HTTPException(404,'المدينة غير موجودة؛ أضفها أولًا')
        before,after=delivery.save_settings(conn,payload)
        audit(conn,'delivery_schedule_updated',payload.city,before,after)
        return {'ok':True,**delivery.admin_view(conn)}


class ZoneInput(BaseModel):
    # Any registered, enabled city (a district='' zone row) may gain
    # districts; the old three-city Literal contradicted CityInput, which
    # already allowed registering new cities. Membership is checked
    # against the database in resolve_district_city below.
    city: str = Field(min_length=2,max_length=80)
    district: str = Field(min_length=2,max_length=90)
    fee_halalas: int = Field(ge=0,le=1000000)
    enabled: bool = True

    @field_validator('city')
    @classmethod
    def city_name(cls,value):
        value=' '.join(value.split())
        if len(value)<2:raise ValueError('أدخل اسم المدينة')
        return value


def normalized_district(district: str):
    return ' '.join(district.strip().split())


def resolve_district_city(conn, city: str) -> str:
    """Canonical name of a registered, enabled city, else 400.

    Matching is whitespace/case-normalized like check_city_name, and the
    stored city spelling wins so district rows always join their city row
    exactly (delivery rename, box city lookup).
    """
    for row in conn.execute("SELECT city FROM zones WHERE district='' AND enabled=1"):
        if ' '.join(row['city'].split()).casefold() == city.casefold():
            return row['city']
    raise HTTPException(400,'المدينة غير مسجلة أو غير مفعّلة؛ سجّلها وفعّلها أولًا ثم أضف أحياءها')


def reject_duplicate_zone(conn, city: str, district: str, exclude: str = ''):
    # Strict app-level guard for legacy databases that may contain duplicate
    # zones; normalized on both city and district so spacing/case variants
    # of an existing district cannot slip past (UNIQUE(city,district) in
    # migration 008 is the database-level backstop for exact spellings).
    found = conn.execute('SELECT id,city,district FROM zones WHERE id!=?', (exclude,))
    if any(' '.join(r['city'].split()).casefold() == city.casefold()
           and normalized_district(r['district']).casefold() == district.casefold()
           for r in found):
        raise HTTPException(409,'الحي مسجل بالفعل في المدينة؛ عدّل سعره بدل إضافته مرتين')


@app.post('/api/admin/zones')
def save_zone(zone:ZoneInput, _:bool=Depends(auth)):
    district=normalized_district(zone.district)
    if len(district)<2: raise HTTPException(400,'أدخل اسم حي صحيح')
    zid=uuid.uuid4().hex[:12]
    with db() as conn:
        database.begin_write(conn)
        city=resolve_district_city(conn,zone.city)
        reject_duplicate_zone(conn,city,district)
        conn.execute('INSERT INTO zones VALUES(?,?,?,?,?)',(zid,city,district,zone.fee_halalas,int(zone.enabled)))
        audit(conn, 'zone_created', zid, None, {'city':city,'district':district,'fee_halalas':zone.fee_halalas,'enabled':zone.enabled})
    return {'id':zid}


@app.put('/api/admin/zones/{zid}')
def update_zone(zid:str, zone:ZoneInput, _:bool=Depends(auth)):
    district=normalized_district(zone.district)
    if len(district)<2: raise HTTPException(400,'أدخل اسم حي صحيح')
    with db() as conn:
        database.begin_write(conn)
        old=conn.execute('SELECT * FROM zones WHERE id=?',(zid,)).fetchone()
        # City rows are edited through /api/admin/cities, never converted
        # into a district by this endpoint.
        if not old or not old['district']: raise HTTPException(404)
        city=resolve_district_city(conn,zone.city)
        reject_duplicate_zone(conn,city,district,zid)
        conn.execute('UPDATE zones SET city=?,district=?,fee_halalas=?,enabled=? WHERE id=?',
                     (city,district,zone.fee_halalas,int(zone.enabled),zid))
        audit(conn,'zone_updated',zid,dict(old),dict(conn.execute('SELECT * FROM zones WHERE id=?',(zid,)).fetchone()))
    return {'ok':True}


class OrderUpdate(BaseModel):
    fulfilment: Literal['new','accepted','preparing','delivering','delivered','canceled']
    verify_bank_transfer: bool = False
    confirm_collection: bool = False
    note: str = Field(default='', max_length=250)


ALLOWED_PROGRESS = {
    'new': {'accepted','canceled'},
    'accepted': {'preparing','canceled'},
    'preparing': {'delivering','canceled'},
    'delivering': {'delivered','canceled'},
    'delivered': set(),
    'canceled': set(),
}


@app.put('/api/admin/orders/{oid}')
def manage_order(oid:str, payload:OrderUpdate, _:bool=Depends(auth)):
    note=payload.note.strip()
    with db() as conn:
        database.begin_write(conn)
        row=conn.execute('SELECT * FROM orders WHERE id=?',(oid,)).fetchone()
        if not row:raise HTTPException(404)
        old_fulfilment=row['fulfilment_status']
        if payload.fulfilment!=old_fulfilment and payload.fulfilment not in ALLOWED_PROGRESS.get(old_fulfilment, set()):
            raise HTTPException(409,'تغيير حالة الطلب غير مسموح. اتبع خطوات تجهيز الطلب بالترتيب')
        if payload.verify_bank_transfer and payload.confirm_collection:
            raise HTTPException(400,'لا تؤكد نوعين من المدفوعات في نفس العملية')
        if (payload.verify_bank_transfer or payload.confirm_collection) and payload.fulfilment=='canceled':
            raise HTTPException(409,'لا يمكن تأكيد التحصيل وإلغاء الطلب معًا')
        if payload.verify_bank_transfer:
            if row['method']!='bank' or row['payment_status']!='awaiting_transfer':
                raise HTTPException(409,'تأكيد الحوالة متاح فقط للطلب البنكي المعلق')
        if payload.confirm_collection:
            if row['method']!='whatsapp' or row['payment_status']!='awaiting_confirmation':
                raise HTTPException(409,'التحصيل اليدوي متاح فقط لطلب واتساب غير المدفوع')
            if len(note)<5:
                raise HTTPException(400,'اكتب ملاحظة توضح وسيلة التحصيل الفعلية قبل التأكيد')
        paid = (payload.verify_bank_transfer or payload.confirm_collection or row['payment_status']=='paid')
        if payload.fulfilment=='delivered' and not paid:
            raise HTTPException(409,'التسليم يتطلب دفعًا حقيقيًا مؤكدًا؛ دفعات الاختبار لا تُقبل')
        if payload.fulfilment=='canceled' and row['method']=='moyasar' and row['payment_status'] not in ('expired','canceled','refunded'):
            raise HTTPException(409, 'تحقق من إلغاء الفاتورة أو انتهائها لدى مزود الدفع قبل إلغاء الطلب')
        if payload.fulfilment=='canceled' and row['payment_status'] in ('paid','test_paid'):
            raise HTTPException(409,'الطلب المدفوع يحتاج مراجعة الاسترداد قبل الإلغاء')
        if old_fulfilment in ('delivered','canceled') and (payload.verify_bank_transfer or payload.confirm_collection):
            raise HTTPException(409,'لا يمكن تحصيل مبالغ على طلب مغلق')
        new_pay='paid' if (payload.verify_bank_transfer or payload.confirm_collection) else row['payment_status']
        if new_pay!=row['payment_status']:
            conn.execute('UPDATE orders SET payment_status=? WHERE id=?',(new_pay,oid))
            kind='bank_transfer_verified' if payload.verify_bank_transfer else 'manual_collection_verified'
            order_event(conn,oid,kind,row['payment_status'],new_pay,note or 'تم التحقق يدويًا من وصول المبلغ')
        if payload.fulfilment=='canceled':
            product_options.finish_reservations(conn, oid, restore=old_fulfilment in ('new','accepted'))
            if old_fulfilment in ('preparing','delivering'):
                # Prepared goods are consumed, not silently lost: record
                # waste for tracked and untracked lines alike.
                _record_waste(conn, row, row['payment_status'],
                              source='order_cancel')
            # A cancelled unpaid order returns its coupon use (auditable
            # coupon_released event); paid orders cannot reach this branch.
            coupons.release(conn, oid)
        elif payload.fulfilment=='delivered':
            product_options.finish_reservations(conn, oid)
        changed=(payload.fulfilment!=old_fulfilment)
        if changed:
            stamp=datetime.now(timezone.utc)
            conn.execute("UPDATE orders SET fulfilment_status=?,delivered_at=CASE WHEN ?='delivered' THEN ? ELSE delivered_at END,delivered_epoch_us=CASE WHEN ?='delivered' THEN ? ELSE delivered_epoch_us END WHERE id=?",
                         (payload.fulfilment,payload.fulfilment,stamp.isoformat(),payload.fulfilment,operations.epoch_us(stamp),oid))
            order_event(conn,oid,'fulfilment_changed',old_fulfilment,payload.fulfilment,note)
        elif note and new_pay==row['payment_status']:
            order_event(conn,oid,'admin_note',old_fulfilment,old_fulfilment,note)
        if note:
            conn.execute('UPDATE orders SET admin_note=? WHERE id=?',(note,oid))
    return {'ok':True,'payment_status':new_pay,'fulfilment':payload.fulfilment}


class ManualCollection(BaseModel):
    note: str = Field(min_length=5, max_length=250)

    @field_validator('note')
    @classmethod
    def meaningful_note(cls, value):
        clean = value.strip()
        if len(clean) < 5:
            raise ValueError('اكتب كيف تحققت من استلام كامل المبلغ')
        return clean


@app.post('/api/admin/orders/{oid}/confirm-collection')
def confirm_manual_collection(oid: str, payload: ManualCollection, _: bool=Depends(auth)):
    # Financial confirmation is independent of delivery, including after delivery.
    # A retried confirmation preserves the first event and never changes stock.
    with db() as conn:
        database.begin_write(conn)
        row=conn.execute('SELECT * FROM orders WHERE id=?',(oid,)).fetchone()
        if not row: raise HTTPException(404)
        pending={'bank':'awaiting_transfer','whatsapp':'awaiting_confirmation'}
        if row['method'] not in pending or row['fulfilment_status']=='canceled':
            raise HTTPException(409,'تأكيد التحصيل متاح للطلبات اليدوية غير الملغية فقط')
        if row['payment_status']=='paid':
            return {'ok':True,'payment_status':'paid','already_confirmed':True}
        if row['payment_status']!=pending[row['method']]:
            raise HTTPException(409,'حالة الدفع لا تسمح بتأكيد التحصيل اليدوي')
        conn.execute("UPDATE orders SET payment_status='paid' WHERE id=?",(oid,))
        kind='bank_transfer_verified' if row['method']=='bank' else 'manual_collection_verified'
        order_event(conn,oid,kind,row['payment_status'],'paid',payload.note)
    return {'ok':True,'payment_status':'paid','already_confirmed':False}


@app.post('/api/admin/orders/{oid}/complete-manual')
def complete_manual_order(oid: str, _: bool=Depends(auth)):
    # Completion records fulfilment only; it never asserts payment or invents stages.
    with db() as conn:
        database.begin_write(conn)
        row=conn.execute('SELECT * FROM orders WHERE id=?',(oid,)).fetchone()
        if not row: raise HTTPException(404)
        if row['method'] not in ('whatsapp','bank'):
            raise HTTPException(409,'هذا الإجراء للطلبات المتفق عليها مباشرة فقط')
        previous=row['fulfilment_status']
        if previous=='canceled': raise HTTPException(409,'الطلب ملغي')
        if previous=='delivered': return {'ok':True}
        if previous not in ('new','accepted','preparing','delivering'):
            raise HTTPException(409,'حالة الطلب غير صالحة للإغلاق')
        product_options.finish_reservations(conn,oid)
        stamp=datetime.now(timezone.utc)
        conn.execute("UPDATE orders SET fulfilment_status='delivered',delivered_at=?,delivered_epoch_us=? WHERE id=?",(stamp.isoformat(),operations.epoch_us(stamp),oid))
        order_event(conn,oid,'fulfilment_changed',previous,'delivered','إنهاء الطلب بعد التواصل المباشر؛ دون تغيير حالة الدفع')
    return {'ok':True}


@app.get('/api/admin/orders/delivered-unpaid')
def delivered_unpaid_orders(_: bool=Depends(auth)):
    """All delivered-unpaid claims, oldest first, beyond the 250 window."""
    from app.operations import delivered_unpaid_summary
    with db() as conn:
        orders=[dict(r) for r in conn.execute("SELECT o.id,o.created,o.customer,o.phone,o.zone_id,o.district,o.address,o.notes,o.items_json,o.subtotal,o.shipping,o.total,o.method,o.payment_status,o.fulfilment_status,o.review_due_at,o.admin_note,o.delivered_at,o.transfer_account_json,o.delivery_date,o.delivery_window_start,o.delivery_window_end,o.delivery_city,o.reservation_expires_at,o.payment_mode,o.refund_status,o.refunded_halalas,o.refund_pending_halalas,(o.invoice_id IS NOT NULL) AS has_invoice, CASE WHEN z.district='' THEN o.district ELSE z.city END AS city FROM orders o LEFT JOIN zones z ON z.id=o.zone_id WHERE o.fulfilment_status='delivered' AND o.payment_status IN ('awaiting_payment','awaiting_transfer','awaiting_confirmation','payment_setup_failed','expired','canceled') ORDER BY COALESCE(o.delivered_at,o.created) ASC,o.id ASC")]
        discounts=coupons.order_discounts(conn,[o['id'] for o in orders])
        for saved in orders:saved['discount']=discounts.get(saved['id'])
        return {'delivered_unpaid':delivered_unpaid_summary(conn),'orders':orders}


@app.get('/api/admin/orders/{oid}/history')
def order_history(oid:str, _:bool=Depends(auth)):
    with db() as conn:
        row=conn.execute('SELECT id,created,method,payment_status,fulfilment_status,admin_note,delivered_at FROM orders WHERE id=?',(oid,)).fetchone()
        if not row: raise HTTPException(404)
        events=[dict(r) for r in conn.execute("SELECT created,event_type,previous,current,note,actor,ip FROM order_events WHERE order_id=? ORDER BY id DESC", (oid,))]
    return {'order':dict(row),'events':events}


@app.get('/api/health')
def health():
    # Shallow liveness: process is up. Docker healthchecks use this so a
    # database outage does not restart-loop the app container.
    return {'ok':True,'service':'leafreef'}


@app.get('/api/health/deep')
def health_deep():
    # Deep readiness for external monitoring: actually touch the database
    # with a trivial read. Failure detail is deliberately withheld (no DSN,
    # host, schema or driver text) — only the coarse state is public.
    try:
        with db() as conn:
            row = conn.execute("SELECT value FROM config WHERE key='shop_active'").fetchone()
        if row is None:
            raise RuntimeError('config row missing')
    except Exception:
        return JSONResponse({'ok':False,'service':'leafreef','database':'unavailable'}, status_code=503)
    return {'ok':True,'service':'leafreef','database':'ok'}



@app.get('/api/admin/banners')
def banner_list(_: bool=Depends(auth)):
    with db() as conn:
        return banners.admin_view(banners.read(conn))


@app.post('/api/admin/banners')
def banner_create(payload: banners.Edit, _: bool=Depends(auth)):
    with db() as conn:
        database.begin_write(conn)
        doc=banners.checked(conn,payload.revision)
        banners.require_slot(doc, adding=True)
        item={**payload.model_dump(exclude={'revision'}, exclude_none=True),'id':uuid.uuid4().hex,'image':''}
        item.update(title=item['title'].strip(),text=item['text'].strip(),alt=item['alt'].strip())
        if not item['title']:raise HTTPException(400,'اكتب عنوان البنر')
        if item.get('action_category_id'):
            require_assignable_category(conn, item['action_category_id'])
        banners.validate_schedule(item)
        # New banners remain drafts until an image is uploaded and explicitly shown.
        item['enabled']=False
        doc['items'].append(item)
        audit(conn,'banner_created',item['id'],None,item)
        return banners.admin_view(banners.save(conn,doc))


@app.post('/api/admin/banners/{bid}/duplicate')
def banner_duplicate(bid: str, revision: str, _: bool=Depends(auth)):
    with db() as conn:
        database.begin_write(conn)
        doc = banners.checked(conn, revision)
        source = banners.require_editable(banners.find(doc, bid))
        banners.require_slot(doc, adding=True)
        copy = {key: value for key, value in source.items() if key not in banners.SCHEDULE_FIELDS}
        suffix = ' (نسخة)'
        copy.update(id=uuid.uuid4().hex, title=source['title'][:90-len(suffix)].rstrip()+suffix, enabled=False)
        doc['items'].append(copy)
        audit(conn, 'banner_duplicated', copy['id'], None, copy)
        return banners.admin_view(banners.save(conn, doc))


@app.patch('/api/admin/banners/{bid}/archive')
def banner_set_archive(bid: str, payload: banners.ArchiveEdit, _: bool=Depends(auth)):
    with db() as conn:
        database.begin_write(conn)
        doc = banners.checked(conn, payload.revision)
        item = banners.find(doc, bid)
        if bool(item.get('archived')) != payload.archived:
            if not payload.archived:
                banners.require_slot(doc)
            old = dict(item)
            item.update(archived=payload.archived, enabled=False)
            action = 'banner_archived' if payload.archived else 'banner_restored'
            audit(conn, action, bid, old, item)
            doc = banners.save(conn, doc)
        return banners.admin_view(doc)


@app.put('/api/admin/banners/{bid}')
def banner_update(bid: str, payload: banners.Edit, _: bool=Depends(auth)):
    with db() as conn:
        database.begin_write(conn)
        doc=banners.checked(conn,payload.revision);item=banners.require_editable(banners.find(doc,bid));old=dict(item)
        values=payload.model_dump(exclude={'revision'})
        for key in ('title','text','alt'):values[key]=values[key].strip()
        if not values['title']:raise HTTPException(400,'اكتب عنوان البنر')
        banners.validate_activation(values['enabled'], item)
        for field in (*banners.SCHEDULE_FIELDS, 'action_label', 'action_category_id'):
            if field not in payload.model_fields_set:
                values.pop(field)
        category_id = values.get('action_category_id')
        if category_id and category_id != item.get('action_category_id'):
            require_assignable_category(conn, category_id)
        banners.validate_schedule({**item, **values})
        item.update(values)
        audit(conn,'banner_updated',bid,old,item)
        return banners.admin_view(banners.save(conn,doc))


@app.patch('/api/admin/banners/{bid}/visibility')
def banner_set_visibility(bid: str, payload: banners.VisibilityEdit, _: bool=Depends(auth)):
    with db() as conn:
        database.begin_write(conn)
        doc = banners.checked(conn, payload.revision)
        item = banners.require_editable(banners.find(doc, bid))
        banners.validate_activation(payload.enabled, item)
        if item['enabled'] != payload.enabled:
            old = dict(item)
            item['enabled'] = payload.enabled
            audit(conn, 'banner_visibility_updated', bid, old, item)
            doc = banners.save(conn, doc)
        return banners.admin_view(doc)


@app.post('/api/admin/banners/{bid}/image')
async def banner_image(bid: str, revision: str, image: UploadFile=File(...), _: bool=Depends(auth)):
    with db() as conn:
        banners.require_editable(banners.find(banners.checked(conn,revision),bid))
    async with media_upload.staged_webp(image, MEDIA_PATH, MAX_UPLOAD_BYTES, max_side=1600) as (image_url, _):
        with db() as conn:
            database.begin_write(conn)
            doc=banners.checked(conn,revision);item=banners.require_editable(banners.find(doc,bid));old=dict(item)
            item['image']=image_url
            audit(conn,'banner_image_updated',bid,old,item)
            result=banners.save(conn,doc)
    # Retain previous files: they may appear in backup snapshots.
    return banners.admin_view(result)


@app.get('/api/admin/subscription-offers')
def subscription_offers_read(_: bool=Depends(auth)):
    with db() as conn:
        return subscriptions.read(conn)


def subscription_eligible_products(conn):
    archived = archived_category_ids(conn)
    visible = {r['id'] for r in conn.execute('SELECT id FROM categories WHERE enabled=1') if r['id'] not in archived}
    return [dict(p) for p in conn.execute('SELECT * FROM products WHERE enabled=1 AND archived=0 ORDER BY sort,id')
            if p['cat'] in visible]


@app.get('/api/admin/subscription-offers/choices')
def subscription_offers_choices(_: bool=Depends(auth)):
    with db() as conn:
        return subscriptions.choices(subscription_eligible_products(conn))


def subscription_cities(conn):
    return [dict(row) for row in conn.execute(
        "SELECT id,city,enabled FROM zones WHERE district='' ORDER BY city,id"
    )]


def subscription_enrollment_cities(conn):
    return [dict(row) for row in conn.execute(
        "SELECT id,district,enabled,fee_halalas FROM zones WHERE district='' ORDER BY id"
    )]



# --- Subscription completion wiring (purchase, customer link, gates) ---
# PostgreSQL-only behind closed-by-default environment gates; SQLite and
# every existing gate keep failing safe.  See docs/SUBSCRIPTIONS_COMPLETE_AR.md.
def subscription_pg():
    # All three PostgreSQL modes carry subscriptions; postgres-live is the
    # only one that may also carry Moyasar (see subscription_methods).
    return DB_BACKEND in database.POSTGRES_BACKENDS


def subscription_purchase_gate():
    return (subscription_pg() and ALLOW_CHECKOUT
            and os.getenv('LEAFREEF_ALLOW_SUBSCRIPTION_PURCHASE', '0') == '1')


def subscription_complete_admin_gate():
    return (subscription_pg()
            and os.getenv('LEAFREEF_ALLOW_SUBSCRIPTION_ADMIN_READ', '0') == '1'
            and os.getenv('LEAFREEF_ALLOW_SUBSCRIPTION_ADMIN_WRITE', '0') == '1')


def subscription_capacity_include(conn):
    """Count subscription deliveries in shared capacity only when the
    migration-006 tables actually exist in this PostgreSQL schema."""
    if not subscription_pg():
        return False
    try:
        rows = conn.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema=current_schema() AND table_name IN "
            "('subscription_deliveries','subscription_delivery_details',"
            "'subscription_cycles','subscription_contracts')").fetchall()
    except Exception:
        return False
    return len(rows) == 4


def subscription_methods(conn, cfg):
    accounts = transfer_accounts.available(conn, cfg) if cfg.get('bank_active') == '1' else []
    whatsapp = cfg.get('whatsapp', '') if cfg.get('whatsapp_active') == '1' \
        and re.fullmatch(r'9665[0-9]{8}', cfg.get('whatsapp', '')) else ''
    # Moyasar subscriptions run only on postgres-live (preview/manual are
    # electronic-payment-free), behind the same gates as order payments:
    # saved moyasar_active, a live key, ALLOW_LIVE_PAYMENTS and PUBLIC_URL.
    moyasar = (DB_BACKEND == 'postgres-live' and cfg.get('moyasar_active') == '1'
               and bool(PAYMENT_KEY) and bool(PUBLIC_URL)
               and (not PAYMENT_KEY.startswith('sk_live_') or ALLOW_LIVE_PAYMENTS)
               and PAYMENT_KEY.startswith('sk_live_'))
    return {'bank': bool(accounts), 'bank_accounts': accounts,
            'whatsapp': whatsapp, 'moyasar': moyasar}


def subscription_purchase_catalog(conn, cfg, accounts):
    disabled = {'enabled': False, 'methods': [], 'terms_text': '', 'skip_policy': ''}
    if not subscription_purchase_gate():
        return disabled
    try:
        policy = subscription_policy.read(conn)['policy']
    except Exception:
        return disabled
    methods = subscription_methods(conn, cfg)
    available = [name for name in ('bank', 'whatsapp', 'moyasar') if methods.get(name)]
    if not policy.purchase_ready or not available:
        return disabled
    return {'enabled': True, 'methods': available,
            'terms_text': policy.terms_text, 'skip_policy': policy.skip_policy}


def subscription_context(conn):
    cfg = config(conn)
    return {
        'cfg': cfg,
        'products': subscription_eligible_products(conn),
        'cities': [dict(row) for row in conn.execute(
            "SELECT id,city,district,enabled,fee_halalas FROM zones "
            "WHERE district='' ORDER BY id")],
        'methods': subscription_methods(conn, cfg),
        'shop_active': ALLOW_CHECKOUT and cfg.get('shop_active') == '1',
    }


class _SubscriptionHooks:
    """Capacity/inventory/payment-gate binding for the admin routers."""

    def credit_limit(self, conn):
        try:
            return subscription_policy.read(conn)['policy'].credit_limit_halalas
        except Exception:
            return 0

    def binding(self, conn, cursor, contract_id, cycle_id, city_id=None):
        subscription_complete.prepare_cycle_binding(
            conn, cursor, contract_id, cycle_id, config(conn), city_id=city_id)

    def on_delivery(self, conn, cursor, contract_id, delivery_id, target):
        if target == 'preparing':
            subscription_complete.reserve_delivery(conn, cursor, delivery_id)
        elif target == 'delivered':
            subscription_complete.release_delivery(conn, delivery_id, restore=False)

    def after_collection(self, conn, cursor, contract_id, cycle_id):
        row = cursor.execute(
            "SELECT status FROM subscription_contracts WHERE id=%s",
            (contract_id,)).fetchone()
        if row is None or row[0] != 'pending':
            return {'activation': 'not_pending'}
        try:
            result = subscription_complete.activate_paid_contract(
                conn, cursor, contract_id, cfg=config(conn))
            return {'activation': result['status']}
        except ValueError:
            subscription_complete.event(
                cursor, contract_id, 'activation_pending_after_payment')
            return {'activation': 'pending_review'}

    def status_action(self, conn, cursor, contract_id, expected, target, mode):
        cfg = config(conn)
        if (expected, target) == ('active', 'paused'):
            result = subscription_complete.pause_contract(
                conn, cursor, contract_id, mode=mode, actor='admin')
            return {'status': result['status'], **result}
        if (expected, target) == ('paused', 'active'):
            result = subscription_complete.resume_contract(
                conn, cursor, contract_id, cfg=cfg, actor='admin')
            return {'status': result['status'], **result}
        if target == 'canceled' and expected in ('pending', 'active', 'paused'):
            result = subscription_complete.cancel_contract(
                conn, cursor, contract_id, actor='admin', immediate=True)
            return {'status': result['status'], **result}
        return None


subscription_hooks = _SubscriptionHooks()


class _SubscriptionMoyasar:
    """First-cycle hosted invoice; credentials and gates stay in main.

    Only a live-mode paid invoice counts as subscription payment; a test
    invoice never activates a contract (mirrors test_paid for orders).
    """

    async def create_invoice(self, *, contract_id, cycle_id, total_halalas,
                             customer_token, callback_token):
        if (DB_BACKEND != 'postgres-live'
                or not PAYMENT_KEY.startswith('sk_live_') or not ALLOW_LIVE_PAYMENTS):
            raise HTTPException(409, 'الدفع الإلكتروني غير مفعّل')
        invoice = await moyasar_call('POST', '/invoices', {
            'amount': total_halalas, 'currency': 'SAR',
            'description': f'Leaf reef subscription {contract_id}',
            'success_url': f'{PUBLIC_URL}/subscription?token={quote(customer_token or "")}',
            'back_url': f'{PUBLIC_URL}/subscription?token={quote(customer_token or "")}',
            'callback_url': f'{PUBLIC_URL}/api/subscription/moyasar/callback/{quote(callback_token)}',
            'metadata': {'subscription_contract_id': contract_id,
                         'subscription_cycle_id': cycle_id}})
        invoice_id = invoice.get('id') if isinstance(invoice, dict) else None
        url = invoice.get('url') if isinstance(invoice, dict) else None
        if not valid_invoice_id(invoice_id) or not trusted_invoice_url(url):
            raise HTTPException(502, 'تعذر تجهيز الفاتورة الإلكترونية')
        return {'id': invoice_id, 'url': url, 'mode': 'live'}

    async def verify_invoice(self, invoice_id, total_halalas):
        if (DB_BACKEND != 'postgres-live'
                or not PAYMENT_KEY.startswith('sk_live_') or not ALLOW_LIVE_PAYMENTS):
            return False
        try:
            invoice = await moyasar_call('GET', f'/invoices/{invoice_id}')
        except HTTPException:
            return False
        return (isinstance(invoice, dict) and invoice.get('id') == invoice_id
                and invoice.get('currency') == 'SAR'
                and type(invoice.get('amount')) is int
                and invoice['amount'] == total_halalas
                and invoice.get('status') == 'paid')


app.include_router(make_subscription_purchase_router(
    db, auth,
    purchase_enabled=subscription_purchase_gate,
    admin_enabled=subscription_complete_admin_gate,
    secret=lambda: ADMIN_PASS,
    context=subscription_context,
    moyasar=_SubscriptionMoyasar(),
))


# A separate mutation gate; the existing admin prefix protects POST with CSRF.
app.include_router(make_subscription_enrollment_router(
    db, auth, lambda: (
        DB_BACKEND in database.POSTGRES_BACKENDS
        and os.getenv('LEAFREEF_ALLOW_SUBSCRIPTION_ADMIN_READ', '0') == '1'
        and os.getenv('LEAFREEF_ALLOW_SUBSCRIPTION_ADMIN_WRITE', '0') == '1'
    ), lambda: ADMIN_PASS, subscription_eligible_products, subscription_enrollment_cities
))


app.include_router(make_subscription_activation_router(
    db, auth, lambda: (
        DB_BACKEND in database.POSTGRES_BACKENDS
        and os.getenv('LEAFREEF_ALLOW_SUBSCRIPTION_ADMIN_READ', '0') == '1'
        and os.getenv('LEAFREEF_ALLOW_SUBSCRIPTION_ADMIN_WRITE', '0') == '1'
        and os.getenv('LEAFREEF_ALLOW_SUBSCRIPTION_ACTIVATION', '0') == '1'
    ), subscription_hooks))


app.include_router(make_subscription_collection_router(
    db, auth, lambda: (
        DB_BACKEND in database.POSTGRES_BACKENDS
        and os.getenv('LEAFREEF_ALLOW_SUBSCRIPTION_ADMIN_READ', '0') == '1'
        and os.getenv('LEAFREEF_ALLOW_SUBSCRIPTION_ADMIN_WRITE', '0') == '1'
        and os.getenv('LEAFREEF_ALLOW_SUBSCRIPTION_COLLECTION', '0') == '1'
    ), subscription_hooks))


app.include_router(make_subscription_renewal_router(
    db, auth, lambda: (
        DB_BACKEND in database.POSTGRES_BACKENDS
        and os.getenv('LEAFREEF_ALLOW_SUBSCRIPTION_ADMIN_READ', '0') == '1'
        and os.getenv('LEAFREEF_ALLOW_SUBSCRIPTION_ADMIN_WRITE', '0') == '1'
        and os.getenv('LEAFREEF_ALLOW_SUBSCRIPTION_RENEWAL', '0') == '1'
    ), subscription_hooks))


app.include_router(make_subscription_status_router(
    db, auth, lambda: (
        DB_BACKEND in database.POSTGRES_BACKENDS
        and os.getenv('LEAFREEF_ALLOW_SUBSCRIPTION_ADMIN_READ', '0') == '1'
        and os.getenv('LEAFREEF_ALLOW_SUBSCRIPTION_ADMIN_WRITE', '0') == '1'
        and os.getenv('LEAFREEF_ALLOW_SUBSCRIPTION_STATUS', '0') == '1'
    ), subscription_hooks))


app.include_router(make_subscription_delivery_router(
    db, auth, lambda: (
        DB_BACKEND in database.POSTGRES_BACKENDS
        and os.getenv('LEAFREEF_ALLOW_SUBSCRIPTION_ADMIN_READ', '0') == '1'
        and os.getenv('LEAFREEF_ALLOW_SUBSCRIPTION_ADMIN_WRITE', '0') == '1'
        and os.getenv('LEAFREEF_ALLOW_SUBSCRIPTION_DELIVERY_OPERATIONS', '0') == '1'
    ), subscription_hooks))


@app.get('/api/admin/subscription-offers/cities')
def subscription_offers_cities(_: bool=Depends(auth)):
    with db() as conn:
        return subscription_cities(conn)


@app.post('/api/admin/subscription-offers/image')
async def subscription_offer_image(image: UploadFile=File(...), _: bool=Depends(auth)):
    # Uploads a box image; the plan save (PUT /api/admin/subscription-offers) attaches it.
    async with media_upload.staged_webp(image, MEDIA_PATH, MAX_UPLOAD_BYTES, max_side=1200) as (image_url, _dims):
        pass
    return {'image': image_url}


@app.put('/api/admin/subscription-offers')
def subscription_offers_update(edit: subscriptions.Offers, revision: str, _: bool=Depends(auth)):
    with db() as conn:
        database.begin_write(conn)
        city_ids = {city['id'] for city in subscription_cities(conn)}
        before, result = subscriptions.update(conn, revision, edit, subscription_eligible_products(conn), city_ids)
        audit(conn, 'subscription_offers_updated', 'subscription_offers', before['offers'], result['offers'])
        return result


@app.get('/api/admin/appearance')
def appearance_read(_: bool=Depends(auth)):
    with db() as conn:
        return storefront_appearance.read(conn)


@app.post('/api/admin/appearance/hero/{slot}/image')
async def appearance_image(slot: storefront_appearance.Slot, revision: str, image: UploadFile=File(...), _: bool=Depends(auth)):
    with db() as conn:
        storefront_appearance.checked(conn, revision)
    async with media_upload.staged_webp(image, MEDIA_PATH, MAX_UPLOAD_BYTES, max_side=1600) as (image_url, _):
        with db() as conn:
            database.begin_write(conn)
            doc=storefront_appearance.checked(conn, revision)
            old=dict(doc['hero'])
            doc['hero'][slot]=image_url
            audit(conn,'appearance_image_updated',slot,old,doc['hero'])
            result=storefront_appearance.save(conn,doc)
    return result


class AppearanceReadingEdit(BaseModel):
    reading_size: Literal['standard', 'large']


@app.put('/api/admin/appearance/reading')
def appearance_reading(edit: AppearanceReadingEdit, revision: str, _: bool=Depends(auth)):
    with db() as conn:
        database.begin_write(conn)
        doc=storefront_appearance.checked(conn,revision)
        before=dict(doc['hero'])
        doc['hero']['reading_size']=edit.reading_size
        audit(conn,'appearance_reading_updated','theme',before,doc['hero'])
        return storefront_appearance.save(conn,doc)


class AppearancePaletteEdit(BaseModel):
    palette: Literal['fresh', 'olive']


@app.put('/api/admin/appearance/palette')
def appearance_palette(edit: AppearancePaletteEdit, revision: str, _: bool=Depends(auth)):
    with db() as conn:
        database.begin_write(conn)
        doc=storefront_appearance.checked(conn,revision)
        before=dict(doc['hero'])
        doc['hero']['palette']=edit.palette
        audit(conn,'appearance_palette_updated','theme',before,doc['hero'])
        return storefront_appearance.save(conn,doc)


class HeroButtonEdit(BaseModel):
    label: str = Field(max_length=40)
    enabled: bool = False


@app.put('/api/admin/appearance/button')
def appearance_button(edit: HeroButtonEdit, revision: str, _: bool=Depends(auth)):
    label = edit.label.strip()
    if edit.enabled and not label:
        raise HTTPException(400, 'أدخل نص الزر')
    with db() as conn:
        database.begin_write(conn)
        doc=storefront_appearance.checked(conn,revision)
        before=dict(doc['hero'])
        doc['hero']['button']={'label':label,'enabled':edit.enabled}
        audit(conn,'appearance_button_updated','hero',before,doc['hero'])
        return storefront_appearance.save(conn,doc)


class AppearanceSectionsEdit(BaseModel):
    hidden: list[Literal['preparationJourney','storeBanners','storePromo','featuredSection']] | None = Field(default=None,max_length=4)
    order: list[Literal['preparationJourney','storeBanners','storePromo']] = Field(min_length=3,max_length=3)


@app.put('/api/admin/appearance/sections')
def appearance_sections_edit(edit: AppearanceSectionsEdit, revision: str, _: bool=Depends(auth)):
    if len(set(edit.order)) != 3:
        raise HTTPException(400, 'يجب اختيار كل قسم مرة واحدة')
    with db() as conn:
        database.begin_write(conn)
        doc=storefront_appearance.checked(conn,revision)
        before=dict(doc['hero'])
        doc['hero']['sections']=edit.order
        if edit.hidden is not None:
            doc['hero']['hidden_sections']=list(dict.fromkeys(edit.hidden))
        audit(conn,'appearance_sections_updated','layout',before,doc['hero'])
        return storefront_appearance.save(conn,doc)


@app.post('/api/admin/appearance/{action}')
def appearance_publish(action: Literal['publish','restore'], revision: str, _: bool=Depends(auth)):
    with db() as conn:
        database.begin_write(conn)
        doc=storefront_appearance.checked(conn,revision)
        before=doc['published']
        result=storefront_appearance.publish(conn,doc,restore=action=='restore')
        audit(conn,'appearance_'+action,'hero',before,result['published'])
        return result


@app.get('/api/admin/notifications/whatsapp')
def whatsapp_notification_status(_: bool=Depends(auth)):
    with db() as conn:
        try:
            notifications.Settings.load();configured=True
        except ValueError:configured=False
        return {'enabled':notifications.enabled(),'configured':configured,'items':notifications.summary(conn)}




STORE_PAGES = {
    'about': ('من نحن | ليف ريف', 'تعرّف على ليف ريف: خضار تُختار وتُغسل وتُقطّع بعناية لتصل طازجة إلى مطبخك في أبها وخميس مشيط.'),
    'how-we-prepare': ('كيف نجهّز طلبك | ليف ريف', 'اكتشف كيف نختار الخضار ونغسلها ونقطّعها ونجهّز الطلب بعناية قبل أن يصل إلى مطبخك.'),
    'delivery': ('التوصيل والمدن | ليف ريف', 'مدن التوصيل ورسومه وسياسة التجهيز والتوصيل في ليف ريف.'),
    'contact': ('التواصل والدعم | ليف ريف', 'تواصل مع ليف ريف عبر واتساب أو قنوات التواصل الاجتماعية للاستفسار عن الطلبات والبوكسات.'),
    'policies': ('سياسات المتجر | ليف ريف', 'سياسات التجهيز والتوصيل والملاحظات على الطلب والاسترجاع والأسعار والدفع في ليف ريف.'),
    'privacy': ('سياسة الخصوصية | ليف ريف', 'سياسة خصوصية ليف ريف كما يعتمدها صاحب المتجر.'),
    'terms': ('الشروط والأحكام | ليف ريف', 'شروط وأحكام الشراء من ليف ريف كما يعتمدها صاحب المتجر.'),
}


def store_page_response(slug: str):
    title, description = STORE_PAGES[slug]
    url = storefront_url()
    tags = []
    if url:
        canonical = f'{url}{slug}'
        image = f'{url}static/assets/storefront-share.jpg'
        tags = [
            f'<link rel="canonical" href="{escape(canonical, quote=True)}">',
            '<meta property="og:type" content="website">',
            f'<meta property="og:title" content="{escape(title, quote=True)}">',
            f'<meta property="og:description" content="{escape(description, quote=True)}">',
            f'<meta property="og:url" content="{escape(canonical, quote=True)}">',
            f'<meta property="og:image" content="{escape(image, quote=True)}">',
            '<meta name="twitter:card" content="summary_large_image">',
        ]
    if not url or not ALLOW_CHECKOUT:
        tags.append('<meta name="robots" content="noindex">')
    html = (ROOT/'static/page.html').read_text(encoding='utf-8')
    html = re.sub(r'<title>.*?</title>', lambda _: f'<title>{escape(title)}</title>', html, count=1, flags=re.S)
    html = re.sub(r'<meta name="description" content="[^"]*">',
                  lambda _: f'<meta name="description" content="{escape(description, quote=True)}">', html, count=1)
    fallback = ''
    try:
        with db() as conn:
            cfg = config(conn)
            # City rows are the enabled zones without a district, matching /api/catalog.
            rows = conn.execute('SELECT city,fee_halalas,district FROM zones WHERE enabled=1 ORDER BY city,district').fetchall()
            cities = [{'city': row['city'], 'fee_halalas': row['fee_halalas']} for row in rows if not row['district']]
            shipping_note = ('رسوم التوصيل حسب المدينة' if cfg.get('shipping_note') == 'رسوم التوصيل حسب الحي'
                             else cfg.get('shipping_note', '')).strip()
            fallback = storefront_pages.article_html(slug, cfg, cities,
                                                     int(cfg.get('minimum_halalas') or 0), shipping_note)
    except (sqlite3.Error, RuntimeError):
        fallback = ''
    if fallback:
        html = html.replace('<!-- page-ssr -->', f'<noscript>{fallback}</noscript>', 1)
    else:
        html = html.replace('<!-- page-ssr -->', '', 1)
    html = html.replace('<!-- storefront-public-metadata -->', '\n'.join(tags), 1)
    return HTMLResponse(html)


@app.get('/about')
def store_about_page():
    return store_page_response('about')


@app.get('/how-we-prepare')
def store_prepare_page():
    return store_page_response('how-we-prepare')


@app.get('/delivery')
def store_delivery_page():
    return store_page_response('delivery')


@app.get('/contact')
def store_contact_page():
    return store_page_response('contact')


@app.get('/policies')
def store_policies_page():
    return store_page_response('policies')


@app.get('/privacy')
def store_privacy_page():
    return store_page_response('privacy')


@app.get('/terms')
def store_terms_page():
    return store_page_response('terms')


@app.get('/my-orders')
def my_orders_page():
    return FileResponse(ROOT/'static/my-orders.html')


@app.get('/offers')
def store_offers_page():
    title = 'العروض والبوكسات | ليف ريف'
    description = 'عروض ليف ريف والبوكسات الموسمية والعرض الترويجي الحالي في مكان واحد.'
    url = storefront_url()
    tags = []
    if url:
        canonical = f'{url}offers'
        image = f'{url}static/assets/storefront-share.jpg'
        tags = [
            f'<link rel="canonical" href="{escape(canonical, quote=True)}">',
            '<meta property="og:type" content="website">',
            f'<meta property="og:title" content="{escape(title, quote=True)}">',
            f'<meta property="og:description" content="{escape(description, quote=True)}">',
            f'<meta property="og:url" content="{escape(canonical, quote=True)}">',
            f'<meta property="og:image" content="{escape(image, quote=True)}">',
            '<meta name="twitter:card" content="summary_large_image">',
        ]
    if not url or not ALLOW_CHECKOUT:
        tags.append('<meta name="robots" content="noindex">')
    html = (ROOT/'static/offers.html').read_text(encoding='utf-8')
    html = html.replace('<!-- storefront-public-metadata -->', '\n'.join(tags), 1)
    return HTMLResponse(html)


@app.get('/search')
def store_search_page(q: str = ''):
    html = (ROOT/'static/search.html').read_text(encoding='utf-8')
    fallback = ''
    if ' '.join(q.split()):
        try:
            with db() as conn:
                fallback = storefront_search.search_noscript(conn, q, archived_category_ids(conn))
        except (sqlite3.Error, RuntimeError):
            fallback = ('<article class="notice noscriptSearch" aria-label="نتائج البحث">'
                        '<h2>نتائج البحث</h2><p>تعذّر تحميل نتائج البحث حالياً.</p></article>')
    html = html.replace('<!-- search-ssr -->', f'<noscript>{fallback}</noscript>' if fallback else '', 1)
    return HTMLResponse(html)
