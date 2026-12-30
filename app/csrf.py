"""Stateless, short-lived CSRF policy for authenticated admin mutations.

Kept dependency-free (standard library only) so the token lifecycle, expiry and
origin rules can be exercised by real behavioral tests without FastAPI.

Model
-----
A token is an HMAC-SHA256 over a time bucket, keyed by a scrypt-derived key
from ``ADMIN_PASS`` (optionally bound to one admin session id). It creates no
server state, so it protects against cross-site request forgery only (not
session fixation); a stolen token is useless without the admin credentials,
which every admin call needs, and the expensive derivation keeps a leaked
token from becoming a fast offline password-guessing oracle.

A token stays valid for the bucket it was issued in plus ``RETIRED_WINDOWS``
later buckets, so the effective lifetime is between ``WINDOW_SECONDS`` and
``(1 + RETIRED_WINDOWS) * WINDOW_SECONDS``. ``issue`` returns the exact
``expires_in`` so a browser can refresh before the token lapses instead of
failing a save after a long editing session.
"""
import hashlib
import hmac
import re
import time
from functools import lru_cache
from urllib.parse import urlsplit

WINDOW_SECONDS = 300
RETIRED_WINDOWS = 1
TOKEN_RE = re.compile(r"[0-9a-f]{64}\Z")
DEFAULT_PORTS = {"http": 80, "https": 443}
# Browser fetch metadata that must never accompany an admin mutation.
UNSAFE_SITE_VALUES = frozenset({"cross-site", "same-site"})


@lru_cache(maxsize=2)
def _derived_key(password: str) -> bytes:
    # Computationally expensive derivation (same scrypt parameters as the
    # admin password hashes), cached in-process so token issue/validate
    # stay cheap after the first call. The password itself already lives
    # in this process's environment; the cache adds no new exposure.
    return hashlib.scrypt(password.encode("utf-8"),
                          salt=b"leafreef-csrf-v1", n=16384, r=8, p=1,
                          dklen=32, maxmem=64 * 1024 * 1024)


def _secret(password: str, subject: str = "") -> bytes:
    # ``subject`` binds a token to one admin session id; empty keeps the
    # legacy bootstrap/Basic token. A token from another session never
    # validates, so a leaked token cannot be replayed across sessions.
    return hmac.new(_derived_key(password),
                    b"leafreef-csrf-v1\x00" + subject.encode("utf-8"),
                    hashlib.sha256).digest()


def _expected(secret: bytes, bucket: int) -> str:
    return hmac.new(secret, str(bucket).encode("ascii"), hashlib.sha256).hexdigest()


def issue(password: str, now: float | None = None, subject: str = "") -> tuple[str, int]:
    """Return ``(token, expires_in_seconds)`` for the current bucket."""
    moment = time.time() if now is None else now
    bucket = int(moment // WINDOW_SECONDS)
    expires_in = (bucket + 1 + RETIRED_WINDOWS) * WINDOW_SECONDS - int(moment)
    return _expected(_secret(password, subject), bucket), max(expires_in, 1)


def validate(password: str, token: object, now: float | None = None, subject: str = "") -> bool:
    """Constant-time validation of a token, including shape and expiry checks."""
    if not isinstance(token, str) or not TOKEN_RE.match(token):
        return False
    moment = time.time() if now is None else now
    bucket = int(moment // WINDOW_SECONDS)
    secret = _secret(password, subject)
    for candidate in range(bucket - RETIRED_WINDOWS, bucket + 1):
        if hmac.compare_digest(token, _expected(secret, candidate)):
            return True
    return False


def _origin_tuple(value: str | None) -> tuple[str, str, int] | None:
    """Normalize an absolute origin to ``(scheme, host, port)`` or ``None``.

    Rejects credentials, paths, queries, fragments and unknown schemes so an
    attacker cannot smuggle a matching prefix such as ``https://host.evil.test``.
    """
    if not value or any(ord(char) <= 32 or ord(char) == 127 for char in value):
        return None
    try:
        parsed = urlsplit(value)
        scheme = parsed.scheme.lower()
        if scheme not in DEFAULT_PORTS:
            return None
        if parsed.username is not None or parsed.password is not None:
            return None
        if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
            return None
        host = parsed.hostname
        port = parsed.port
        if not host or port == 0 or parsed.netloc.endswith(":"):
            return None
        return scheme, host.lower(), port if port is not None else DEFAULT_PORTS[scheme]
    except ValueError:
        return None


def same_origin(origin: str | None, *, request_scheme: str, request_host: str,
                public_url: str = "") -> bool:
    """True when ``origin`` is the request origin or the configured public one.

    ``public_url`` is the deployment's canonical origin (``PUBLIC_URL``), which
    is what a browser sends behind a TLS-terminating reverse proxy where the
    ASGI scheme is plain ``http``.
    """
    candidate = _origin_tuple(origin)
    if candidate is None:
        return False
    references = []
    if request_host:
        references.append(_origin_tuple(f"{request_scheme}://{request_host}"))
    if public_url:
        references.append(_origin_tuple(public_url))
    return any(reference is not None and reference == candidate for reference in references)


def site_allowed(sec_fetch_site: str | None) -> bool:
    """Reject explicit cross-site/same-site browser metadata; absent means allowed."""
    if not sec_fetch_site:
        return True
    return sec_fetch_site.strip().lower() not in UNSAFE_SITE_VALUES
