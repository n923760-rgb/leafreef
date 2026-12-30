#!/usr/bin/env python3
"""Behavioral CSRF lifecycle and origin tests (LEAFREEF-SECURITY-005-R2).

Standard-library only. Covers token issue/expiry/refresh arithmetic and every
origin decision the admin middleware makes, including the reverse-proxy
``PUBLIC_URL`` fallback and the browser fetch-metadata check.
"""
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import csrf  # noqa: E402

PASSWORD = "TEST_STRONG_PASSWORD_32_CHARACTERS"
OTHER_PASSWORD = "ANOTHER_STRONG_PASSWORD_32_CHARACTERS"
WINDOW = csrf.WINDOW_SECONDS
# Bucket-aligned instant so boundary cases are exact.
BASE = (1_700_000_000 // WINDOW) * WINDOW


def test_issue_returns_hex_token_and_bounded_expiry():
    token, expires_in = csrf.issue(PASSWORD, now=BASE)
    assert re.fullmatch(r"[0-9a-f]{64}", token)
    assert expires_in == 2 * WINDOW
    assert 1 <= csrf.issue(PASSWORD, now=BASE + WINDOW - 1)[1] <= 2 * WINDOW


def test_token_valid_in_issue_window_and_one_retired_window():
    token, _ = csrf.issue(PASSWORD, now=BASE)
    assert csrf.validate(PASSWORD, token, now=BASE) is True
    assert csrf.validate(PASSWORD, token, now=BASE + WINDOW - 1) is True
    # First second of the retired window still validates.
    assert csrf.validate(PASSWORD, token, now=BASE + WINDOW) is True
    assert csrf.validate(PASSWORD, token, now=BASE + 2 * WINDOW - 1) is True
    # Two windows later the token is expired.
    assert csrf.validate(PASSWORD, token, now=BASE + 2 * WINDOW) is False


def test_token_issued_before_the_window_is_not_valid_yet():
    token, _ = csrf.issue(PASSWORD, now=BASE)
    assert csrf.validate(PASSWORD, token, now=BASE - 1) is False


def test_refresh_after_expiry_yields_a_working_token():
    stale, _ = csrf.issue(PASSWORD, now=BASE)
    later = BASE + 2 * WINDOW
    assert csrf.validate(PASSWORD, stale, now=later) is False
    fresh, expires_in = csrf.issue(PASSWORD, now=later)
    assert csrf.validate(PASSWORD, fresh, now=later) is True
    assert csrf.validate(PASSWORD, fresh, now=later + expires_in - 1) is True
    assert csrf.validate(PASSWORD, fresh, now=later + expires_in) is False


@pytest.mark.parametrize(
    "bad",
    ["", "0" * 63, "0" * 65, "G" * 64, "A" * 64, "0" * 64 + " ", " " + "0" * 64,
     None, 123, b"0" * 64, ["0" * 64], "0" * 64 + "\n"],
)
def test_malformed_tokens_rejected(bad):
    assert csrf.validate(PASSWORD, bad, now=BASE) is False


def test_token_from_another_password_rejected():
    token, _ = csrf.issue(OTHER_PASSWORD, now=BASE)
    assert csrf.validate(PASSWORD, token, now=BASE) is False


def test_token_bound_to_one_session_subject():
    token, _ = csrf.issue(PASSWORD, now=BASE, subject="session-a")
    assert csrf.validate(PASSWORD, token, now=BASE, subject="session-a") is True
    assert csrf.validate(PASSWORD, token, now=BASE, subject="session-b") is False
    assert csrf.validate(PASSWORD, token, now=BASE) is False


def test_same_origin_accepts_the_request_origin():
    assert csrf.same_origin(
        "http://127.0.0.1:8088", request_scheme="http", request_host="127.0.0.1:8088"
    ) is True


def test_same_origin_normalizes_default_ports():
    assert csrf.same_origin(
        "https://store.example", request_scheme="https", request_host="store.example:443"
    ) is True
    assert csrf.same_origin(
        "https://store.example:443", request_scheme="https", request_host="store.example"
    ) is True


def test_same_origin_rejects_scheme_and_host_mismatch():
    assert csrf.same_origin(
        "https://store.example", request_scheme="http", request_host="store.example"
    ) is False
    assert csrf.same_origin(
        "https://store.example.evil.test", request_scheme="https", request_host="store.example"
    ) is False
    assert csrf.same_origin(
        "https://store.example:8443", request_scheme="https", request_host="store.example"
    ) is False


@pytest.mark.parametrize(
    "origin",
    ["https://user:pw@store.example", "https://store.example/path", "https://store.example?q=1",
     "https://store.example#fragment", "file://store.example", "null", "", None,
     "https://store.example:bad", "https://store.example:0", "https://store.example:",
     "https://@store.example", " https://store.example", "store.example"],
)
def test_same_origin_rejects_unsafe_or_malformed_origins(origin):
    assert csrf.same_origin(origin, request_scheme="https", request_host="store.example") is False


def test_same_origin_accepts_ipv6_host():
    assert csrf.same_origin(
        "http://[::1]:8088", request_scheme="http", request_host="[::1]:8088"
    ) is True


def test_public_url_fallback_for_tls_terminating_proxy():
    # ASGI scheme is plain http behind the proxy; the browser sends the public one.
    assert csrf.same_origin(
        "http://localhost:8089",
        request_scheme="http",
        request_host="127.0.0.1:8089",
        public_url="http://localhost:8089",
    ) is True


def test_public_url_does_not_allow_an_unrelated_origin():
    assert csrf.same_origin(
        "https://other.example",
        request_scheme="http",
        request_host="127.0.0.1:8089",
        public_url="http://localhost:8089",
    ) is False


def test_missing_request_host_without_public_url_is_rejected():
    assert csrf.same_origin("https://store.example", request_scheme="https", request_host="") is False


@pytest.mark.parametrize("value,expected", [
    ("cross-site", False), ("same-site", False), (" CROSS-SITE ", False),
    ("same-origin", True), ("none", True), ("", True), (None, True),
])
def test_fetch_metadata_site_policy(value, expected):
    assert csrf.site_allowed(value) is expected
