#!/usr/bin/env python3
"""pytest-discoverable behavioral CSRF regression tests (LEAFREEF-SECURITY-005).

Skipped automatically when fastapi/httpx are unavailable (NOT_RUN in this
environment); executed on a server where the full runtime is present.

Covers: JSON / bodyless / multipart mutations, missing vs cross Origin, and
valid / wrong / expired token. An authenticated request without browser
metadata must succeed only with a valid token.
"""
import os
import time as time_module

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

os.environ.setdefault("ADMIN_PASSWORD", "TEST_STRONG_PASSWORD_32_CHARACTERS")
os.environ.setdefault("PUBLIC_URL", "https://store.example.test")

from app import main as m  # noqa: E402

AUTH = ("leafreef-admin", "TEST_STRONG_PASSWORD_32_CHARACTERS")


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "DB_PATH", tmp_path / "leafreef.db")
    monkeypatch.setattr(m, "MEDIA_PATH", tmp_path / "media")
    monkeypatch.setattr(m, "ADMIN_PASS", "TEST_STRONG_PASSWORD_32_CHARACTERS")
    monkeypatch.setattr(m, "PUBLIC_URL", "https://store.example.test")
    monkeypatch.setattr(m, "PAYMENT_KEY", "")
    # No default Origin: these tests control Origin/token explicitly.
    with TestClient(m.app) as c:
        yield c


def test_csrf_token_endpoint_requires_auth(client):
    assert client.get("/api/admin/csrf").status_code == 401
    r = client.get("/api/admin/csrf", auth=AUTH)
    assert r.status_code == 200
    body = r.json()
    assert isinstance(body.get("token"), str) and len(body["token"]) == 64
    # The published expiry keeps a long admin session refreshable.
    assert isinstance(body.get("expires_in"), int)
    assert 1 <= body["expires_in"] <= 2 * m.CSRF_WINDOW_SECONDS


RETRY_HEADER = "X-Leafreef-CSRF-Error"


@pytest.mark.parametrize("token", [None, "bad shape", "0" * 64])
def test_bad_token_does_not_change_state_and_only_this_failure_allows_retry(client, token):
    url = "/api/admin/banners"
    before = client.get(url, auth=AUTH).json()
    headers = {} if token is None else {"X-CSRF-Token": token}
    rejected = client.post(url, auth=AUTH, json={"revision": before["revision"], "title": "x"}, headers=headers)
    assert rejected.status_code == 403
    assert rejected.headers[RETRY_HEADER] == "token-required"
    assert rejected.headers["Cache-Control"] == "no-store"
    assert client.get(url, auth=AUTH).json() == before


@pytest.mark.parametrize("origin", ["https://evil.example", "", "null"])
def test_admin_mutation_with_cross_origin_is_rejected(client, origin):
    response = client.post(
        "/api/admin/banners", auth=AUTH, json={"title": "x"},
        headers={"Origin": origin},
    )
    assert response.status_code == 403 and RETRY_HEADER not in response.headers


def test_admin_mutation_with_same_origin_passes_csrf(client):
    # Same-origin (matching the test client's own scheme+host) passes CSRF and
    # reaches the handler (the handler's 4xx/2xx is NOT a 403 CSRF).
    r = client.post(
        "/api/admin/banners", auth=AUTH, json={"title": "x"},
        headers={"Origin": "http://testserver"},
    )
    assert r.status_code != 403


def test_authenticated_mutation_without_metadata_succeeds_only_with_token(client):
    url = "/api/admin/banners"
    before = client.get(url, auth=AUTH).json()
    token = client.get("/api/admin/csrf", auth=AUTH).json()["token"]
    body = {"revision": before["revision"], "title": "تجربة العميل المصادق"}
    assert client.post(url, auth=AUTH, json=body).status_code == 403
    headers = {"X-CSRF-Token": token}
    assert client.post(url, json=body, headers=headers).status_code == 401
    r = client.post(url, auth=AUTH, json=body, headers=headers)
    assert r.status_code == 200
    assert client.get(url, auth=AUTH).json() == r.json()
    assert r.json()["items"][0]["title"] == body["title"]


def test_admin_mutation_with_wrong_token_is_rejected(client):
    assert client.post(
        "/api/admin/banners", auth=AUTH, json={"title": "x"},
        headers={"X-CSRF-Token": "0" * 64},
    ).status_code == 403


def test_admin_mutation_with_expired_token_is_rejected(client, monkeypatch):
    token = client.get("/api/admin/csrf", auth=AUTH).json()["token"]
    # Advance the clock by two buckets so the current+previous window no longer
    # covers the issued token.
    real_time = time_module.time
    monkeypatch.setattr(time_module, "time", lambda: real_time() + 2 * m.CSRF_WINDOW_SECONDS)
    assert client.post(
        "/api/admin/banners", auth=AUTH, json={"title": "x"},
        headers={"X-CSRF-Token": token},
    ).status_code == 403


def test_cross_site_fetch_metadata_is_rejected(client):
    # A same-origin Origin is not enough when the browser marks the request
    # cross-site/same-site: the fetch-metadata check rejects it first.
    for site in ("cross-site", "same-site"):
        assert client.post(
            "/api/admin/banners", auth=AUTH, json={"title": "x"},
            headers={"Origin": "http://testserver", "Sec-Fetch-Site": site},
        ).status_code == 403
    # same-origin fetch metadata is still accepted.
    assert client.post(
        "/api/admin/banners", auth=AUTH, json={"title": "x"},
        headers={"Origin": "http://testserver", "Sec-Fetch-Site": "same-origin"},
    ).status_code != 403


def test_token_refresh_keeps_a_long_session_working(client, monkeypatch):
    url = "/api/admin/banners"
    before = client.get(url, auth=AUTH).json()
    body = {"revision": before["revision"], "title": "بعد تجديد الرمز"}
    first = client.get("/api/admin/csrf", auth=AUTH).json()["token"]
    real_time = time_module.time
    monkeypatch.setattr(time_module, "time", lambda: real_time() + 2 * m.CSRF_WINDOW_SECONDS)
    expired = client.post(url, auth=AUTH, json=body, headers={"X-CSRF-Token": first})
    assert expired.status_code == 403
    assert expired.headers[RETRY_HEADER] == "token-required"
    assert client.get(url, auth=AUTH).json() == before
    refreshed = client.get("/api/admin/csrf", auth=AUTH).json()["token"]
    assert refreshed != first
    saved = client.post(url, auth=AUTH, json=body, headers={"X-CSRF-Token": refreshed})
    assert saved.status_code == 200
    assert client.get(url, auth=AUTH).json() == saved.json()
    assert len(saved.json()["items"]) == len(before["items"]) + 1


def test_bodyless_mutation_without_metadata_is_rejected(client):
    # Bodyless POST: CSRF is checked before resource lookup, so it must be 403
    # without Origin/token regardless of the resource id.
    assert client.post("/api/admin/products/does-not-exist/duplicate", auth=AUTH).status_code == 403


def test_multipart_mutation_without_metadata_is_rejected(client):
    # Multipart upload without Origin/token must be rejected at the CSRF layer.
    assert client.post(
        "/api/admin/products/does-not-exist/image", auth=AUTH,
        files={"image": ("a.png", b"not-an-image", "image/png")},
    ).status_code == 403


@pytest.mark.parametrize('headers', [{'Origin':'https://evil.example'}, {'Sec-Fetch-Site':'cross-site'}, {}])
def test_early_csrf_rejections_have_security_headers(client, headers):
    response = client.post('/api/admin/banners', auth=AUTH, json={}, headers=headers)
    assert response.status_code == 403
    assert response.headers['cache-control'] == 'no-store'
    assert response.headers['x-content-type-options'] == 'nosniff'
    assert response.headers['x-frame-options'] == 'DENY'
    assert response.headers['x-robots-tag'] == 'noindex'
    assert (RETRY_HEADER in response.headers) == (not headers)


def test_private_static_shells_are_not_cached(client):
    # Admin shells are no longer public static files (hardening): only
    # /admin (authenticated) and /admin/login serve them.
    for path in ('/static/admin.html', '/static/admin-login.html'):
        response = client.get(path)
        assert response.status_code == 404
        assert response.headers['cache-control'] == 'no-store'
    response = client.get('/static/status.html')
    assert response.status_code == 200
    assert response.headers['cache-control'] == 'no-store'
    assert response.headers['referrer-policy'] == 'no-referrer'
