#!/usr/bin/env python3
"""Behavioral upload tests (LEAFREEF-SECURITY-005-R2).

Requires fastapi + PIL, so it is skipped (NOT_RUN) where they are absent. Each
case is a local, synthetic input: no network, no live service, no real customer
data.
"""
import asyncio
import os
import sys
from io import BytesIO
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("PIL")

from fastapi import HTTPException, UploadFile  # noqa: E402
from starlette.datastructures import Headers  # noqa: E402
from PIL import Image  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import media_paths, media_upload  # noqa: E402

LIMIT = 3 * 1024 * 1024


def upload(payload, content_type):
    return UploadFile(file=BytesIO(payload), headers=Headers({"content-type": content_type}))


def png(width=64, height=64):
    buffer = BytesIO()
    Image.new("RGB", (width, height), "green").save(buffer, "PNG")
    return buffer.getvalue()


def save(payload, directory, content_type="image/png"):
    return asyncio.run(media_upload.save_webp(upload(payload, content_type), directory, LIMIT, max_side=1200))


def test_disallowed_content_type_is_415_and_writes_nothing(tmp_path):
    with pytest.raises(HTTPException) as error:
        save(b"<svg/>", tmp_path, "image/svg+xml")
    assert error.value.status_code == 415
    assert not list(tmp_path.iterdir())


def test_oversize_payload_is_413(tmp_path):
    with pytest.raises(HTTPException) as error:
        save(b"\x89PNG" + b"0" * LIMIT, tmp_path)
    assert error.value.status_code == 413


def test_corrupt_image_with_allowed_type_is_415(tmp_path):
    with pytest.raises(HTTPException) as error:
        save(b"not really a png", tmp_path)
    assert error.value.status_code == 415
    assert not list(tmp_path.glob("*.webp"))


def gif(width=24, height=24):
    buffer = BytesIO()
    Image.new("RGB", (width, height), "red").save(buffer, "GIF")
    return buffer.getvalue()


def jpeg(width=16, height=16):
    buffer = BytesIO()
    Image.new("RGB", (width, height), "green").save(buffer, "JPEG")
    return buffer.getvalue()


def webp(width=16, height=16):
    buffer = BytesIO()
    Image.new("RGB", (width, height), "green").save(buffer, "WEBP")
    return buffer.getvalue()


# Every decoded format sample can be claimed under any of the three MIMEs, so
# the one-to-one contract is exercised across the full 3×3 matrix.
FORMAT_SAMPLES = {"JPEG": jpeg, "PNG": png, "WEBP": webp, "GIF": gif}


def test_decoded_format_outside_allowlist_is_415(tmp_path):
    # A GIF (or any decoded format other than JPEG/PNG/WebP) must be refused
    # even when the client sends a deceptively matching content type.
    for declared in ("image/jpeg", "image/png", "image/webp"):
        with pytest.raises(HTTPException) as error:
            save(gif(), tmp_path, declared)
        assert error.value.status_code == 415
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("mime,fmt", [
    ("image/jpeg", "JPEG"),
    ("image/png", "PNG"),
    ("image/webp", "WEBP"),
])
def test_declared_mime_matching_decoded_format_is_accepted(tmp_path, mime, fmt):
    url, path = save(FORMAT_SAMPLES[fmt](), tmp_path, mime)
    assert url == "/media/" + path.name
    assert path.parent == tmp_path and path.suffix == ".webp"


@pytest.mark.parametrize("mime,fmt", [
    ("image/jpeg", "PNG"),
    ("image/jpeg", "WEBP"),
    ("image/png", "JPEG"),
    ("image/png", "WEBP"),
    ("image/webp", "JPEG"),
    ("image/webp", "PNG"),
])
def test_declared_mime_mismatching_decoded_format_is_415_without_files(tmp_path, mime, fmt):
    # A cross-mismatch between two allowed formats (or a wrong claim) is refused
    # 415 before any file is published or any DB row is touched.
    with pytest.raises(HTTPException) as error:
        save(FORMAT_SAMPLES[fmt](), tmp_path, mime)
    assert error.value.status_code == 415
    assert not list(tmp_path.iterdir())


def test_excessive_dimensions_are_413(tmp_path):
    with pytest.raises(HTTPException) as error:
        save(png(3000, 3000), tmp_path)
    assert error.value.status_code == 413


def test_successful_save_is_webp_under_the_root_without_temp_files(tmp_path):
    url, path = save(png(), tmp_path)
    assert url == "/media/" + path.name
    assert path.parent == tmp_path and path.suffix == ".webp"
    with Image.open(path) as result:
        assert result.format == "WEBP" and result.mode == "RGB"
    assert not [entry for entry in tmp_path.iterdir() if entry.name.startswith(".tmp-")]


def test_symlinked_media_root_is_refused_with_500(tmp_path):
    real = tmp_path / "media"
    real.mkdir()
    link = tmp_path / "media-link"
    link.symlink_to(real, target_is_directory=True)
    with pytest.raises(HTTPException) as error:
        save(png(), link)
    assert error.value.status_code == 500
    assert not list(real.iterdir())


def test_storage_failure_is_500_and_leaves_no_partial_file(tmp_path, monkeypatch):
    def failing_write(directory, dir_fd, filename, writer, *, replace):
        raise OSError("simulated storage failure")

    monkeypatch.setattr(media_paths, "_publish", failing_write)
    with pytest.raises(HTTPException) as error:
        save(png(), tmp_path)
    assert error.value.status_code == 500
    assert not list(tmp_path.glob("*.webp"))


def test_saved_file_is_readable_through_the_serving_guard(tmp_path):
    url, path = save(png(), tmp_path)
    assert media_paths.read_media_bytes(tmp_path, path.name, max_bytes=LIMIT) == path.read_bytes()
    os.replace(path, path.with_suffix(".moved"))
    with pytest.raises(media_paths.MediaPathError):
        media_paths.read_media_bytes(tmp_path, path.name, max_bytes=LIMIT)


def test_storage_preparation_failure_is_500(tmp_path, monkeypatch):
    def failing_open(directory, *, create=False):
        raise PermissionError("simulated media directory preparation failure")

    monkeypatch.setattr(media_paths, "open_media_dir", failing_open)
    with pytest.raises(HTTPException) as error:
        save(png(), tmp_path)
    assert error.value.status_code == 500
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("resource", ["product", "banner"])
@pytest.mark.parametrize("failure", ["sql", "audit", "commit"])
def test_transaction_failure_preserves_previous_media_and_database(tmp_path, monkeypatch, resource, failure):
    import sqlite3

    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient
    from app import main as m

    monkeypatch.setattr(m, "DB_BACKEND", "sqlite")
    monkeypatch.setattr(m, "DATABASE_URL", "")
    monkeypatch.setattr(m, "DB_PATH", tmp_path / "test.db")
    monkeypatch.setattr(m, "MEDIA_PATH", tmp_path / "media")
    monkeypatch.setattr(m, "ADMIN_PASS", "synthetic-media-transaction-password")
    monkeypatch.setattr(m, "PAYMENT_KEY", "")
    monkeypatch.setattr(m, "PUBLIC_URL", "")
    auth = (m.ADMIN_USER, m.ADMIN_PASS)
    with TestClient(m.app, base_url="http://media.test", headers={"Origin": "http://media.test"}) as client:
        if resource == "product":
            pid = "BAS-ONI-150"
            endpoint = f"/api/admin/products/{pid}/image"
            params = {}

            def state():
                return next(p for p in client.get("/api/admin/data", auth=auth).json()["products"] if p["id"] == pid)

            trigger = ("CREATE TRIGGER fail_image BEFORE UPDATE OF image ON products "
                       "BEGIN SELECT RAISE(ABORT, 'synthetic SQL failure'); END")
        else:
            endpoint = "/api/admin/banners"
            initial = client.get(endpoint, auth=auth).json()
            created = client.post(endpoint, auth=auth, json={"revision": initial["revision"], "title": "Test"})
            assert created.status_code == 200
            doc = created.json()
            params = {"revision": doc["revision"]}
            endpoint += f"/{doc['items'][0]['id']}/image"

            def state():
                return client.get("/api/admin/banners", auth=auth).json()

            trigger = ("CREATE TRIGGER fail_image BEFORE UPDATE OF value ON config "
                       "WHEN NEW.key = 'storefront_banners_v1' "
                       "BEGIN SELECT RAISE(ABORT, 'synthetic SQL failure'); END")

        def upload_image():
            return client.post(endpoint, params=params, auth=auth,
                               files={"image": ("test.png", png(), "image/png")})

        previous = upload_image()
        assert previous.status_code == 200
        snapshot = state()
        previous_files = {item.name: item.read_bytes() for item in m.MEDIA_PATH.iterdir()}
        assert len(previous_files) == 1
        if resource == "banner":
            params["revision"] = snapshot["revision"]
        with m.db() as conn:
            audit_count = conn.execute("SELECT count(*) FROM audit_log").fetchone()[0]
        original_audit = m.audit
        if failure == "sql":
            with m.db() as conn:
                conn.execute(trigger)
            expected = sqlite3.IntegrityError
        elif failure == "audit":
            def failing_audit(*args):
                original_audit(*args)
                assert len(list(m.MEDIA_PATH.iterdir())) == 2
                raise RuntimeError("synthetic audit failure")

            monkeypatch.setattr(m, "audit", failing_audit)
            expected = RuntimeError
        else:
            with m.db() as conn:
                conn.execute("CREATE TABLE test_parent(id integer PRIMARY KEY)")
                conn.execute("CREATE TABLE test_child(parent_id integer REFERENCES test_parent(id) "
                             "DEFERRABLE INITIALLY DEFERRED)")

            def fail_at_commit(conn, *args):
                original_audit(conn, *args)
                assert len(list(m.MEDIA_PATH.iterdir())) == 2
                conn.execute("INSERT INTO test_child VALUES (1)")

            monkeypatch.setattr(m, "audit", fail_at_commit)
            expected = sqlite3.IntegrityError
        with pytest.raises(expected):
            upload_image()
        assert state() == snapshot
        assert {item.name: item.read_bytes() for item in m.MEDIA_PATH.iterdir()} == previous_files
        with m.db() as conn:
            assert conn.execute("SELECT count(*) FROM audit_log").fetchone()[0] == audit_count
