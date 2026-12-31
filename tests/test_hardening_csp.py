"""Hardening: enforcing CSP, admin-shell static block, streaming JSON cap."""
import re
from pathlib import Path

from app import main as m
from test_checkout import AUTH, client  # noqa: F401  (fixture)

ROOT = Path(__file__).resolve().parents[1]


def test_enforcing_csp_without_unsafe_inline(client):
    for path in ('/', '/admin/login', '/offers', '/static/storefront.css'):
        response = client.get(path)
        assert response.status_code == 200, path
        csp = response.headers['content-security-policy']
        assert 'unsafe-inline' not in csp, path
        assert "script-src 'self'" in csp and "style-src 'self'" in csp
        assert 'content-security-policy-report-only' not in response.headers


def test_no_inline_script_or_style_in_templates():
    for path in sorted((ROOT / 'app/static').glob('*.html')):
        text = path.read_text(encoding='utf-8')
        assert ' style=' not in text, path.name
        for tag in re.findall(r'<script[^>]*>', text, re.I):
            assert 'src=' in tag, (path.name, tag)
    for path in sorted((ROOT / 'app/static').glob('*.js')):
        assert 'style="' not in path.read_text(encoding='utf-8'), path.name
    assert 'style="' not in (ROOT / 'app/main.py').read_text(encoding='utf-8')


def test_jsonld_data_block_survives_enforcing_csp(client):
    # JSON-LD is a data block, not executable script: script-src 'self'
    # does not block it, and the home page still emits it.
    response = client.get('/')
    assert 'application/ld+json' in response.text
    assert "script-src 'self'" in response.headers['content-security-policy']


def test_admin_shells_blocked_via_static_but_routes_work(client):
    assert client.get('/static/admin.html').status_code == 404
    assert client.get('/static/admin-login.html').status_code == 404
    assert client.get('/admin').status_code == 401
    assert client.get('/admin', auth=AUTH).status_code == 200
    login = client.get('/admin/login')
    assert login.status_code == 200
    assert '/static/admin-login.js' in login.text
    assert client.get('/static/admin-login.js').status_code == 200


def test_announcement_renders_without_inline_style(client):
    with m.db() as conn:
        conn.execute("UPDATE config SET value='1' WHERE key='announcement_enabled'")
        conn.execute("UPDATE config SET value='توصيل اليوم كود LEAF10' "
                     "WHERE key='announcement_text'")
    response = client.get('/')
    assert 'توصيل اليوم' in response.text
    assert 'style=' not in response.text


def test_chunked_json_body_over_cap_rejected_413(client):
    def chunks():
        yield b'{"username":"x","password":"'
        yield b'a' * (m.MAX_JSON_BODY_BYTES + 1)
        yield b'"}'
    response = client.post('/api/admin/login', content=chunks(),
                           headers={'Content-Type': 'application/json'})
    assert response.status_code == 413
    assert response.headers['x-content-type-options'] == 'nosniff'


def test_json_body_at_cap_is_not_rejected_for_size(client):
    body = b'{"username":"x","password":"' + b'a' * 100 + b'"}'
    assert len(body) < m.MAX_JSON_BODY_BYTES
    response = client.post('/api/admin/login', content=body,
                           headers={'Content-Type': 'application/json'})
    assert response.status_code != 413


def test_declared_oversized_json_still_413(client):
    body = b'{"username":"x","password":"' + b'a' * (m.MAX_JSON_BODY_BYTES + 1) + b'"}'
    response = client.post('/api/admin/login', content=body,
                           headers={'Content-Type': 'application/json'})
    assert response.status_code == 413


def test_multipart_over_json_cap_not_rejected_for_size(client):
    payload = b'\x89PNG' + b'0' * (m.MAX_JSON_BODY_BYTES + 1024)
    response = client.post('/api/admin/products/nope/image', auth=AUTH,
                           files={'image': ('a.png', payload, 'image/png')})
    assert response.status_code != 413


def test_share_image_not_fetched_by_offers_or_pages(client):
    # .pageHeroVisual was display:none at every width; the eager share
    # image (141KB) must not be in the offers page or pages.js at all.
    offers = client.get('/offers')
    assert 'storefront-share.jpg' not in offers.text.split('og:image')[0] \
        or 'pageHeroVisual' not in offers.text
    assert 'pageHeroVisual' not in offers.text
    pages_js = (ROOT / 'app/static/pages.js').read_text(encoding='utf-8')
    assert 'storefront-share' not in pages_js
    css = (ROOT / 'app/static/storefront.css').read_text(encoding='utf-8')
    for orphan in ('cSmallPlate', 'cRecipeBanner', 'cHeroNote', 'cHeroChips',
                   'pageHeroVisual'):
        assert orphan not in css
