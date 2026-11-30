#!/usr/bin/env python3
"""HTTP acceptance for product and banner image uploads on real PostgreSQL.

Runs the actual FastAPI routes against a disposable bundled PostgreSQL engine.
The commit boundary is forced through ``database._commit`` so an acknowledgement
lost after the server committed, and ambiguous SQLSTATEs, are deterministic.
Because the route keeps the media on an unproven outcome, the committed row and
its file must both exist. A confirmed rollback must leave the previous reference
and remove only the new file. Skipped when psycopg/pgserver are unavailable.
"""
import json
import os
import sys
from contextlib import contextmanager
import uuid
from io import BytesIO
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import database as d  # noqa: E402
from test_checkout import client as sqlite_client, AUTH  # noqa: E402

PRODUCT_ID = "BAS-ONI-150"
PRODUCT_ENDPOINT = f"/api/admin/products/{PRODUCT_ID}/image"


def png():
    from PIL import Image
    buffer = BytesIO()
    Image.new("RGB", (24, 24), "green").save(buffer, "PNG")
    return buffer.getvalue()


def upload(client, endpoint, params=None):
    return client.post(endpoint, params=params or {}, auth=AUTH,
                       files={"image": ("qa.png", png(), "image/png")})


@contextmanager
def upload_database(sql, schema):
    if os.environ.get("LEAFREEF_PG_TEST_ENGINE") == "native":
        from native_postgres_harness import native_database
        with native_database(sql, schema) as url:
            yield url
        return
    psycopg = pytest.importorskip("psycopg")
    pgserver = pytest.importorskip("pgserver", reason="bundled disposable PostgreSQL unavailable")
    from test_postgres_export import temporary_postgres
    with temporary_postgres(pgserver) as options:
        url = "postgresql://{user}@/{dbname}?host={host}".format(**options)
        with psycopg.connect(url, autocommit=True) as control:
            control.execute(sql.read_text(encoding="utf-8"))
        yield url


@pytest.fixture
def pg_upload(sqlite_client, tmp_path, monkeypatch):
    psycopg = pytest.importorskip("psycopg", reason="real PostgreSQL acceptance requires psycopg")
    pytest.importorskip("httpx")
    pytest.importorskip("PIL")
    from fastapi.testclient import TestClient
    from scripts.export_postgres import export_postgres
    from app import main as m

    schema = "leafreef_qa_" + uuid.uuid4().hex
    sql = tmp_path / "source.sql"
    export_postgres(m.DB_PATH, sql, schema)
    with upload_database(sql, schema) as url:
        monkeypatch.setattr(m, "DB_BACKEND", "postgres-preview")
        monkeypatch.setattr(m, "DATABASE_URL", url)
        monkeypatch.setattr(m, "PG_SCHEMA", schema)
        monkeypatch.setattr(m, "ALLOW_CHECKOUT", False)
        monkeypatch.setattr(m, "ALLOW_LIVE_PAYMENTS", False)
        monkeypatch.setattr(m, "PAYMENT_KEY", "")
        monkeypatch.setattr(m, "MEDIA_PATH", tmp_path / "media")
        with TestClient(m.app, headers={"Origin": "http://testserver"},
                          raise_server_exceptions=False) as client:
            def scalar(sql_text, params=()):
                with psycopg.connect(url) as check:
                    check.execute(f'SET search_path TO "{schema}"')
                    return check.execute(sql_text, params).fetchone()[0]

            yield client, m, scalar


def media_names(media):
    return sorted(path.name for path in media.iterdir()) if media.exists() else []


@pytest.mark.parametrize("failure", ["ack_lost", "08007", "40003", "unexpected"])
def test_product_upload_keeps_media_when_commit_outcome_is_unproven(pg_upload, monkeypatch, failure):
    client, m, scalar = pg_upload
    import psycopg

    if failure == "ack_lost":
        fault = psycopg.OperationalError("simulated lost COMMIT acknowledgement")
    elif failure == "unexpected":
        fault = RuntimeError("unexpected commit failure")
    else:
        fault = psycopg.errors.lookup(failure)("ambiguous commit")
        assert fault.sqlstate == failure
    injected = []

    def commit_then_fail(connection):
        connection.commit()
        if not any(m.MEDIA_PATH.glob("*.webp")):
            return
        injected.append(fault)
        raise fault

    monkeypatch.setattr(d, "_commit", commit_then_fail)
    response = upload(client, PRODUCT_ENDPOINT)
    assert response.status_code == 500
    assert injected == [fault]
    image = scalar("SELECT image FROM products WHERE id=%s", (PRODUCT_ID,))
    assert image and image.startswith("/media/")
    assert (m.MEDIA_PATH / image.split("/media/", 1)[1]).exists()


def test_banner_upload_keeps_media_when_commit_ack_is_lost(pg_upload, monkeypatch):
    client, m, scalar = pg_upload
    import psycopg

    initial = client.get("/api/admin/banners", auth=AUTH).json()
    created = client.post("/api/admin/banners", auth=AUTH,
                          json={"revision": initial["revision"], "title": "Test"})
    assert created.status_code == 200
    doc = created.json()
    banner_id = doc["items"][0]["id"]
    endpoint = f"/api/admin/banners/{banner_id}/image"

    def commit_then_fail(connection):
        connection.commit()
        if not any(m.MEDIA_PATH.glob("*.webp")):
            return
        raise psycopg.OperationalError("simulated lost COMMIT acknowledgement")

    monkeypatch.setattr(d, "_commit", commit_then_fail)
    response = upload(client, endpoint, {"revision": doc["revision"]})
    assert response.status_code == 500
    items = json.loads(scalar("SELECT value FROM config WHERE key=%s", ("storefront_banners_v1",)))
    image = next(item["image"] for item in items if item["id"] == banner_id)
    assert image and image.startswith("/media/")
    assert (m.MEDIA_PATH / image.split("/media/", 1)[1]).exists()


def test_confirmed_rollback_keeps_previous_reference_and_removes_new_file(pg_upload, monkeypatch):
    client, m, scalar = pg_upload
    first = upload(client, PRODUCT_ENDPOINT)
    assert first.status_code == 200
    previous = scalar("SELECT image FROM products WHERE id=%s", (PRODUCT_ID,))
    assert previous.startswith("/media/")
    assert len(media_names(m.MEDIA_PATH)) == 1

    def failing_audit(*args, **kwargs):
        raise RuntimeError("simulated audit failure after the update")

    monkeypatch.setattr(m, "audit", failing_audit)
    second = upload(client, PRODUCT_ENDPOINT)
    assert second.status_code == 500
    assert scalar("SELECT image FROM products WHERE id=%s", (PRODUCT_ID,)) == previous
    assert media_names(m.MEDIA_PATH) == [previous.split("/media/", 1)[1]]


def test_banner_confirmed_rollback_preserves_previous_media(pg_upload, monkeypatch):
    client, m, scalar = pg_upload
    initial = client.get("/api/admin/banners", auth=AUTH).json()
    created = client.post("/api/admin/banners", auth=AUTH,
                          json={"revision": initial["revision"], "title": "Test"})
    assert created.status_code == 200
    doc = created.json()
    banner_id = doc["items"][0]["id"]
    endpoint = f"/api/admin/banners/{banner_id}/image"
    first = upload(client, endpoint, {"revision": doc["revision"]})
    assert first.status_code == 200
    doc = first.json()
    before = scalar("SELECT value FROM config WHERE key=%s", ("storefront_banners_v1",))
    previous_files = media_names(m.MEDIA_PATH)
    assert len(previous_files) == 1
    injected = []
    def failing_audit(*args, **kwargs):
        injected.append(True)
        raise RuntimeError("simulated banner audit failure")
    monkeypatch.setattr(m, "audit", failing_audit)
    second = upload(client, endpoint, {"revision": doc["revision"]})
    assert second.status_code == 500
    assert injected == [True]
    assert scalar("SELECT value FROM config WHERE key=%s", ("storefront_banners_v1",)) == before
    assert media_names(m.MEDIA_PATH) == previous_files
