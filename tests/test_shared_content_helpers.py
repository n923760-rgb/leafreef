"""Regression checks for shared config documents and bounded image uploads."""
import asyncio
from io import BytesIO
import hashlib

from PIL import Image
from starlette.datastructures import Headers
from fastapi import UploadFile, HTTPException
import pytest

from app import config_documents, coupons, banners, media_upload
from test_checkout import client
from test_postgres_orders import pg_client, sqlite_client


def test_shared_config_reader_preserves_key_scoping_and_revision(client):
    from app import main as m
    with m.db() as conn:
        first = config_documents.read(conn, coupons.KEY)
        second = config_documents.read(conn, banners.KEY)
        assert first == coupons.read(conn)
        assert second == banners.read(conn)
        assert first['items'] == second['items'] == []
        assert first['revision'] == hashlib.sha256(b'[]').hexdigest()
    # No reads changed any config or accidentally made coupon and banner keys equal.
    assert coupons.KEY != banners.KEY


@pytest.mark.parametrize('max_side', [1200, 1600])
def test_shared_upload_preserves_product_and_banner_resolution(tmp_path, max_side):
    data = BytesIO()
    Image.new('RGBA', (1800, 400), (255, 0, 0, 0)).save(data, format='PNG')
    upload = UploadFile(file=BytesIO(data.getvalue()), headers=Headers({'content-type': 'image/png'}))
    url, path = asyncio.run(media_upload.save_webp(upload, tmp_path, 3*1024*1024, max_side=max_side))
    assert url == '/media/' + path.name
    assert path.parent == tmp_path and path.suffix == '.webp'
    with Image.open(path) as result:
        assert result.width == max_side
        assert result.height < max_side
        assert result.mode == 'RGB'
        assert all(color >= 245 for color in result.getpixel((0, 0)))


def test_shared_upload_rejects_unknown_format_without_files(tmp_path):
    upload = UploadFile(file=BytesIO(b'<svg/>'), headers=Headers({'content-type':'image/svg+xml'}))
    with pytest.raises(HTTPException) as exc:
        asyncio.run(media_upload.save_webp(upload, tmp_path, 3*1024*1024, max_side=1200))
    assert exc.value.status_code == 415
    assert not list(tmp_path.glob('*.webp'))


def shared_config_write_scenario():
    from app import main as m
    key = 'qa_document'
    other = 'qa_document_other'
    items = [{'name': 'خضار 🌿', 'enabled': True}]
    raw = '[{"name":"خضار 🌿","enabled":true}]'
    with m.db() as conn:
        config_documents.write_items(conn, key, items)
        config_documents.write_items(conn, other, [])
        assert conn.execute('SELECT value FROM config WHERE key=?', (key,)).fetchone()['value'] == raw
        assert config_documents.read(conn, key) == {
            'revision': hashlib.sha256(raw.encode()).hexdigest(), 'items': items,
        }
    with pytest.raises(RuntimeError, match='rollback probe'):
        with m.db() as conn:
            config_documents.write_items(conn, key, [{'name': 'changed'}])
            raise RuntimeError('rollback probe')
    with m.db() as conn:
        assert config_documents.read(conn, key)['items'] == items
        assert config_documents.read(conn, other)['items'] == []


def test_shared_config_write_format_and_rollback(client):
    shared_config_write_scenario()


def test_shared_config_write_postgres(pg_client):
    shared_config_write_scenario()
