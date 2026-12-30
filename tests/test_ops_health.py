"""Ops hardening: deep health probe and JSON body-size cap (PR5)."""
import os

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault('ADMIN_PASSWORD', 'TEST_STRONG_PASSWORD_32_CHARACTERS')
os.environ.setdefault('PUBLIC_URL', 'https://store.example.test')
from app import main as m


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(m, 'DB_PATH', tmp_path / 'leafreef.db')
    monkeypatch.setattr(m, 'MEDIA_PATH', tmp_path / 'media')
    monkeypatch.setattr(m, 'ADMIN_PASS', 'TEST_STRONG_PASSWORD_32_CHARACTERS')
    monkeypatch.setattr(m, 'PUBLIC_URL', 'https://store.example.test')
    monkeypatch.setattr(m, 'ALLOW_CHECKOUT', False)
    monkeypatch.setattr(m, 'ALLOW_LIVE_PAYMENTS', False)
    with TestClient(m.app, headers={'Origin': 'http://testserver'}) as c:
        yield c


def test_shallow_health_stays_cheap_and_compatible(client):
    res = client.get('/api/health')
    assert res.status_code == 200
    assert res.json() == {'ok': True, 'service': 'leafreef'}


def test_deep_health_touches_database(client):
    res = client.get('/api/health/deep')
    assert res.status_code == 200
    assert res.json() == {'ok': True, 'service': 'leafreef', 'database': 'ok'}
    # Private API surface: never cacheable, never indexable.
    assert res.headers['cache-control'] == 'no-store'
    assert res.headers['x-robots-tag'] == 'noindex'


def test_deep_health_failure_is_503_without_sensitive_detail(client, monkeypatch):
    def broken_db():
        raise RuntimeError('postgresql://user:secret@db.internal:5432/leafreef schema=leafreef_prod')
    monkeypatch.setattr(m, 'db', broken_db)
    res = client.get('/api/health/deep')
    assert res.status_code == 503
    assert res.json() == {'ok': False, 'service': 'leafreef', 'database': 'unavailable'}
    for leak in ('secret', 'db.internal', 'leafreef_prod', 'postgresql'):
        assert leak not in res.text
    # Liveness must not flap with the database.
    assert client.get('/api/health').status_code == 200


def test_deep_health_missing_config_row_is_unavailable(client, monkeypatch):
    from contextlib import contextmanager

    class EmptyConn:
        def execute(self, *_args):
            class Cursor:
                def fetchone(self):
                    return None
            return Cursor()

    @contextmanager
    def empty_db():
        yield EmptyConn()

    monkeypatch.setattr(m, 'db', empty_db)
    res = client.get('/api/health/deep')
    assert res.status_code == 503
    assert res.json()['database'] == 'unavailable'


def test_oversized_json_body_rejected_before_routing(client):
    payload = b'{"notes":"' + b'x' * (m.MAX_JSON_BODY_BYTES + 1) + b'"}'
    res = client.post('/api/checkout', content=payload,
                      headers={'Content-Type': 'application/json'})
    assert res.status_code == 413


def test_normal_json_body_not_rejected_by_size_cap(client):
    # Checkout is gated closed in this fixture; any non-413 proves the cap
    # did not interfere with a legitimate small JSON body.
    res = client.post('/api/checkout', json={'customer': 'اختبار'})
    assert res.status_code != 413


def test_multipart_upload_not_subject_to_json_cap(client):
    # Multipart has its own 3 MiB upload cap; the JSON cap must not apply.
    res = client.post('/api/checkout', files={'f': ('a.txt', b'x' * (m.MAX_JSON_BODY_BYTES + 1))})
    assert res.status_code != 413
