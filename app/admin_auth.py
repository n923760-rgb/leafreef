"""Individual admin accounts, signed sessions, TOTP and role policy.

Standard library only. Passwords use scrypt; TOTP secrets are stored
encrypt-then-MAC under a key derived from the server-side bootstrap secret
(``ADMIN_PASSWORD`` unless ``LEAFREEF_ADMIN_SECRET`` is set), so a database
leak alone does not reveal them. Rotating that secret invalidates stored
TOTP secrets and live sessions (users re-enroll / log in again) — documented
in ADMIN_ACCOUNTS_AR.md. The environment account remains a bootstrap /
break-glass owner only.
"""
import base64
import contextvars
import hashlib
import hmac
import json
import secrets
import struct
import time
from urllib.parse import quote

ROLES = ('owner', 'operator', 'viewer')
SESSION_COOKIE = 'leafreef_admin_session'
SESSION_TTL_SECONDS = 12 * 3600
USERNAME_RE = r'^[a-z0-9][a-z0-9._-]{2,39}$'

# Who is acting in this request/task. Default is the system itself
# (background expiry, provider callbacks, checkout creation).
_actor_var = contextvars.ContextVar('leafreef_actor', default=('system', None))


def set_actor(actor, ip=None):
    return _actor_var.set((actor or 'system', ip))


def reset_actor(token):
    _actor_var.reset(token)


def current_actor():
    return _actor_var.get()


# ---------------------------------------------------------------- passwords
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1,
                            dklen=32, maxmem=64 * 1024 * 1024)
    return 'scrypt$16384$8$1$%s$%s' % (
        base64.b64encode(salt).decode(), base64.b64encode(digest).decode())


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt_b64, digest_b64 = stored.split('$')
        if scheme != 'scrypt':
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(digest_b64)
        digest = hashlib.scrypt(password.encode(), salt=salt, n=int(n), r=int(r),
                                p=int(p), dklen=len(expected),
                                maxmem=64 * 1024 * 1024)
    except (ValueError, TypeError, AttributeError):
        return False
    return hmac.compare_digest(digest, expected)


# A real hash of a random password: verifying against it for unknown users
# keeps login timing from revealing which usernames exist.
DUMMY_HASH = hash_password(secrets.token_urlsafe(24))


# ------------------------------------------------------------------- secret
def _key(secret: str, purpose: bytes) -> bytes:
    return hmac.new(purpose, secret.encode(), hashlib.sha256).digest()


def encrypt_secret(secret: str, plaintext: str) -> str:
    key = _key(secret, b'leafreef-totp-enc-v1')
    nonce = secrets.token_bytes(16)
    data = plaintext.encode()
    stream = b''
    counter = 0
    while len(stream) < len(data):
        stream += hmac.new(key, nonce + struct.pack('>I', counter),
                           hashlib.sha256).digest()
        counter += 1
    cipher = bytes(a ^ b for a, b in zip(data, stream))
    tag = hmac.new(_key(secret, b'leafreef-totp-mac-v1'), nonce + cipher,
                   hashlib.sha256).digest()
    return 'v1.' + '.'.join(base64.b64encode(x).decode()
                            for x in (nonce, cipher, tag))


def decrypt_secret(secret: str, stored: str):
    try:
        version, nonce_b64, cipher_b64, tag_b64 = stored.split('.')
        if version != 'v1':
            return None
        nonce = base64.b64decode(nonce_b64)
        cipher = base64.b64decode(cipher_b64)
        tag = base64.b64decode(tag_b64)
    except (ValueError, TypeError, AttributeError):
        return None
    expected = hmac.new(_key(secret, b'leafreef-totp-mac-v1'), nonce + cipher,
                        hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected):
        return None
    key = _key(secret, b'leafreef-totp-enc-v1')
    stream = b''
    counter = 0
    while len(stream) < len(cipher):
        stream += hmac.new(key, nonce + struct.pack('>I', counter),
                           hashlib.sha256).digest()
        counter += 1
    return bytes(a ^ b for a, b in zip(cipher, stream)).decode()


# --------------------------------------------------------------------- TOTP
def new_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip('=')


def totp_code(secret_b32: str, counter: int) -> str:
    padding = '=' * (-len(secret_b32) % 8)
    key = base64.b32decode(secret_b32 + padding)
    digest = hmac.new(key, struct.pack('>Q', counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack('>I', digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return '%06d' % (value % 1_000_000)


def verify_totp(secret_b32: str, code: str, *, now=None, last_counter=-1):
    """Return the matched counter (window ±1 step) or None.

    A counter at or below ``last_counter`` is a replay and never matches,
    even inside the acceptance window.
    """
    code = ''.join(str(code or '').split())
    if len(code) != 6 or not code.isdigit():
        return None
    moment = time.time() if now is None else now
    current = int(moment // 30)
    matched = None
    for counter in (current - 1, current, current + 1):
        if counter > last_counter and hmac.compare_digest(
                code, totp_code(secret_b32, counter)):
            matched = counter
    return matched


def otpauth_url(username: str, secret_b32: str) -> str:
    label = quote(f'Leaf reef:{username}')
    return (f'otpauth://totp/{label}?secret={secret_b32}'
            f'&issuer={quote("Leaf reef")}&digits=6&period=30')


def new_recovery_codes(count=8):
    """Return (plaintext codes shown once, stored SHA-256 hashes).

    Four 16-bit hex groups = 64 bits of entropy per code (was two
    groups / 32 bits). consume_recovery_code hashes the stripped code,
    so previously issued two-group codes keep working until used or
    replaced; only newly issued codes get the longer format.
    """
    codes = ['-'.join(secrets.token_hex(2).upper() for _ in range(4))
             for _ in range(count)]
    return codes, [hashlib.sha256(c.replace('-', '').encode()).hexdigest()
                   for c in codes]


def consume_recovery_code(hashes, code):
    """Return the remaining hashes when ``code`` matches one, else None."""
    candidate = hashlib.sha256(
        ''.join(str(code or '').split()).replace('-', '').upper().encode()
    ).hexdigest()
    remaining = []
    matched = False
    for stored in hashes or []:
        if not matched and hmac.compare_digest(candidate, stored):
            matched = True
        else:
            remaining.append(stored)
    return remaining if matched else None


# ------------------------------------------------------------------ session
def issue_session(secret: str, *, user_id, username, role, now=None,
                  ttl=SESSION_TTL_SECONDS, session_version=0) -> str:
    moment = int(time.time() if now is None else now)
    payload = {'uid': user_id, 'u': username, 'role': role,
               'sv': session_version,
               'iat': moment, 'exp': moment + ttl,
               'sid': secrets.token_urlsafe(18)}
    body = base64.urlsafe_b64encode(
        json.dumps(payload, separators=(',', ':')).encode()).decode().rstrip('=')
    signature = hmac.new(_key(secret, b'leafreef-session-v1'), body.encode(),
                         hashlib.sha256).hexdigest()
    return f'{body}.{signature}'


def verify_session(secret: str, token, *, now=None):
    """Return the session payload, or None when forged/expired/malformed."""
    if not isinstance(token, str) or token.count('.') != 1:
        return None
    body, signature = token.split('.')
    expected = hmac.new(_key(secret, b'leafreef-session-v1'), body.encode(),
                        hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, expected):
        return None
    try:
        payload = json.loads(base64.urlsafe_b64decode(
            body + '=' * (-len(body) % 4)))
    except (ValueError, TypeError):
        return None
    moment = int(time.time() if now is None else now)
    if (not isinstance(payload, dict) or payload.get('role') not in ROLES
            or not isinstance(payload.get('exp'), int)
            or payload['exp'] <= moment
            or not payload.get('u') or not payload.get('sid')):
        return None
    return payload


# -------------------------------------------------------------- role policy
# Owner-only mutations: money/settings/accounts. Everything else an
# operator may run (orders, products, stock, subscription operations);
# a viewer never mutates. Financial reports and the user list are
# owner-only reads; operational reports are operator+owner.
_OWNER_ONLY_PREFIXES = (
    '/api/admin/config', '/api/admin/transfer-accounts',
    '/api/admin/users', '/api/admin/coupons', '/api/admin/banners',
    '/api/admin/appearance', '/api/admin/cities', '/api/admin/zones',
    '/api/admin/delivery-schedule', '/api/admin/subscription-offers',
)
_OWNER_ONLY_SUFFIXES = ('/refund', '/recover-payment')
_FINANCIAL_REPORTS = ('/api/admin/reports/sales',
                      '/api/admin/reports/profitability')
# Self-service mutations every signed-in role may use.
_SELF_SERVICE = ('/api/admin/logout', '/api/admin/me/totp',
                 '/api/admin/me/password')


def role_allows(role: str, method: str, path: str) -> bool:
    if role == 'owner':
        return True
    if role not in ROLES:
        return False
    if path in _SELF_SERVICE:
        return True
    if path.startswith('/api/admin/users'):
        return False
    if any(path.startswith(p) for p in _FINANCIAL_REPORTS):
        return False
    if role == 'viewer' and path.startswith('/api/admin/reports'):
        # Operational reports are operator+; financial are owner-only.
        return False
    if method in ('GET', 'HEAD'):
        return True
    if role == 'viewer':
        return False
    # operator
    if any(path.startswith(p) for p in _OWNER_ONLY_PREFIXES):
        return False
    if any(path.endswith(s) for s in _OWNER_ONLY_SUFFIXES):
        return False
    return True


def init_schema(conn):
    """SQLite boot schema (migration 007); PostgreSQL uses the SQL file."""
    conn.execute('''CREATE TABLE IF NOT EXISTS admin_users (
        id TEXT PRIMARY KEY,
        username TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL,
        role TEXT NOT NULL CHECK(role IN ('owner','operator','viewer')),
        totp_secret_enc TEXT,
        totp_enabled INTEGER NOT NULL DEFAULT 0 CHECK(totp_enabled IN (0,1)),
        totp_last_counter INTEGER NOT NULL DEFAULT -1 CHECK(totp_last_counter>=-1),
        recovery_codes_json TEXT NOT NULL DEFAULT '[]',
        enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1)),
        session_version INTEGER NOT NULL DEFAULT 0 CHECK(session_version>=0),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        last_login_at TEXT)''')
    for table in ('audit_log', 'order_events'):
        cols = {row['name'] for row in conn.execute(f'PRAGMA table_info({table})')}
        for col in ('actor', 'ip'):
            if col not in cols:
                conn.execute(f'ALTER TABLE {table} ADD COLUMN {col} TEXT')
