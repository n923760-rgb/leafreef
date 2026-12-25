from contextlib import asynccontextmanager
from io import BytesIO

from PIL import Image

from app import main as m
from test_product_admin_v4 import client, AUTH


def _png():
    data = BytesIO()
    Image.new('RGB', (400, 240), 'green').save(data, 'PNG')
    return data.getvalue()


def test_box_image_upload_endpoint_wires_to_staged_webp(client, monkeypatch):
    seen = {}

    @asynccontextmanager
    async def fake_staged_webp(image, directory, max_bytes, max_side):
        seen.update(max_bytes=max_bytes, max_side=max_side)
        yield '/media/box-test.webp', None

    monkeypatch.setattr(m.media_upload, 'staged_webp', fake_staged_webp)
    response = client.post('/api/admin/subscription-offers/image', auth=AUTH,
                           files={'image': ('box.png', _png(), 'image/png')})
    assert response.status_code == 200, response.text
    assert response.json() == {'image': '/media/box-test.webp'}
    assert seen['max_side'] == 1200


def test_box_image_upload_requires_admin(client):
    response = client.post('/api/admin/subscription-offers/image',
                           files={'image': ('box.png', _png(), 'image/png')})
    assert response.status_code == 401
