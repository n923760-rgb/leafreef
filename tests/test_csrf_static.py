#!/usr/bin/env python3
"""pytest-discoverable static check for the CSRF hardening (LEAFREEF-SECURITY-005).

Verifies, without importing fastapi/PIL, that the admin CSRF defense is wired:
  * the middleware rejects cross-origin admin mutations,
  * admin mutations without an Origin header require an X-CSRF-Token,
  * the middleware also rejects explicit cross-site fetch metadata,
  * a short-lived, HMAC-based token with a published expiry is issued at
    /api/admin/csrf (implementation in app/csrf.py),
  * the admin frontend fetches, refreshes and sends the token on non-GET calls.

Static text checks only; behavioral coverage lives in test_csrf_lifecycle.py and
test_csrf_behavioral.py.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAIN = ROOT / "app" / "main.py"
ADMIN_JS = ROOT / "app" / "static" / "admin.js"
CSRF_MODULE = ROOT / "app" / "csrf.py"


def _checks() -> list[str]:
    fails: list[str] = []
    main_src = MAIN.read_text(encoding="utf-8")
    admin_src = ADMIN_JS.read_text(encoding="utf-8")
    csrf_src = CSRF_MODULE.read_text(encoding="utf-8")

    if "def csrf_token()" not in main_src:
        fails.append("csrf_token() helper missing")
    if "def _csrf_token_valid(" not in main_src:
        fails.append("_csrf_token_valid() helper missing")
    if "CSRF_WINDOW_SECONDS" not in main_src:
        fails.append("CSRF_WINDOW_SECONDS missing")
    if "hmac.new(" not in csrf_src:
        fails.append("HMAC-based token missing")
    if "hmac.compare_digest(" not in csrf_src:
        fails.append("constant-time token comparison missing")
    if "time.time()" not in csrf_src:
        fails.append("token lifetime is not derived from the clock")

    if "/api/admin/csrf" not in main_src:
        fails.append("csrf token endpoint missing")
    if "expires_in" not in main_src:
        fails.append("token endpoint does not publish its expiry")
    if "x-csrf-token" not in main_src:
        fails.append("middleware does not check x-csrf-token")
    if "sec-fetch-site" not in main_src:
        fails.append("middleware does not check sec-fetch-site")
    if "same_origin(" not in main_src:
        fails.append("middleware does not normalize the request origin")
    if "مطلوب رمز CSRF" not in main_src:
        fails.append("missing-Origin rejection message missing")
    if "مصدر الطلب غير مسموح" not in main_src:
        fails.append("cross-origin rejection message missing")

    if "X-CSRF-Token" not in admin_src:
        fails.append("admin.js does not send X-CSRF-Token")
    if "ensureCsrfToken" not in admin_src:
        fails.append("admin.js token helper missing")
    if "expires_in" not in admin_src:
        fails.append("admin.js ignores the token expiry")
    if "csrfRetry" not in admin_src:
        fails.append("admin.js has no token-refresh retry for long sessions")

    return fails


def test_csrf_defense_present():
    fails = _checks()
    assert not fails, fails


def main() -> int:
    fails = _checks()
    print(f"test_csrf_static: {len(fails)} failures -> {'PASS' if not fails else 'FAIL ' + str(fails)}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
