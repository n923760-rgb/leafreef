"""UI-completion package: legal pages, my-orders, customized boxes, admin lazy."""
import uuid
from pathlib import Path

from app import main as m
from test_checkout import client, AUTH, delivery_slot, enable  # noqa: F401

STATIC = Path('app/static')


def _cfg(client, **extra):
    cfg = {'shop_active': True, 'whatsapp': '966500000000', 'whatsapp_active': True,
           'bank_active': False, 'moyasar_active': False, 'minimum_halalas': 0, **extra}
    return client.put('/api/admin/config', auth=AUTH, json=cfg)


def test_privacy_terms_pages_catalog_and_sitemap(client):
    enable(client, 'whatsapp')
    for path in ('/privacy', '/terms', '/my-orders'):
        res = client.get(path)
        assert res.status_code == 200, path
    assert 'noindex' in client.get('/my-orders').text
    catalog = client.get('/api/catalog').json()
    # enable() saves approved policies: the launch gate now requires
    # privacy/terms alongside delivery/returns before opening.
    assert catalog['storefront']['privacy_policy'] == 'خصوصية بيانات العميل محفوظة'
    assert catalog['storefront']['terms'] == 'شروط الشراء المعتمدة'
    assert _cfg(client, storefront_privacy_policy='نص خصوصية معتمد للاختبار',
                storefront_terms='نص شروط معتمد للاختبار').status_code == 200
    catalog = client.get('/api/catalog').json()
    assert catalog['storefront']['privacy_policy'] == 'نص خصوصية معتمد للاختبار'
    assert catalog['storefront']['terms'] == 'نص شروط معتمد للاختبار'
    sitemap = client.get('/sitemap.xml')
    assert sitemap.status_code == 200
    assert '/privacy' in sitemap.text and '/terms' in sitemap.text
    # Length limits enforced server-side.
    assert _cfg(client, storefront_privacy_policy='x' * 4001).status_code == 422
    assert _cfg(client, storefront_terms='x' * 4001).status_code == 422


def test_no_cash_promise_and_neutral_placeholder_copy():
    shop = (STATIC / 'shop.js').read_text()
    assert 'كاش' not in shop
    pages = (STATIC / 'pages.js').read_text()
    assert 'بانتظار اعتماد صاحب المتجر' in pages
    assert 'ضمن ٢٤ ساعة' not in pages  # no invented returns window
    for name in ('index.html', 'page.html', 'boxes.html', 'category.html',
                 'product.html', 'search.html', 'offers.html', 'my-orders.html'):
        html = (STATIC / name).read_text()
        assert '/privacy' in html and '/terms' in html and '/my-orders' in html, name


def _selection_plan(**overrides):
    plan = {
        'id': 'custom', 'name': 'بوكس مخصص', 'description': 'اختر مكوناتك',
        'cadence': 'daily', 'deliveries': 1, 'price_halalas': 4900,
        'delivery_included': False, 'enabled': True, 'purchase_type': 'one_time',
        'contents': [{'product_id': 'BAS-ONI-150', 'variant_id': 'default',
                      'modifier_id': '', 'quantity': 1}],
        'selection': {'pick_count': 2, 'choices': [
            {'product_id': 'BAS-TOM-150', 'variant_id': 'default', 'modifier_id': '', 'quantity': 1},
            {'product_id': 'BAS-GAR-050', 'variant_id': 'default', 'modifier_id': '', 'quantity': 1},
            {'product_id': 'BAS-CHI-050', 'variant_id': 'default', 'modifier_id': '', 'quantity': 1},
        ]},
    }
    plan.update(overrides)
    return plan


def _enable_choice_products(client):
    for pid in ('BAS-TOM-150', 'BAS-GAR-050', 'BAS-CHI-050'):
        assert client.put(f'/api/admin/products/{pid}', auth=AUTH,
                          json={'enabled': True, 'price_halalas': 400}).status_code == 200


def _box_line(choices, qty=1):
    return {'id': 'box-custom', 'quantity': qty, 'variant_id': 'default',
            'modifier_ids': [], 'expected_unit_halalas': 4900,
            'box_choices': [{'product_id': pid} for pid in choices]}


def test_customized_box_validation_quote_checkout_snapshot(client, monkeypatch):
    zone = enable(client, 'whatsapp')
    _enable_choice_products(client)
    monkeypatch.setattr(m.subscriptions, 'cart_box',
                        lambda conn, plan_id: _selection_plan() if plan_id == 'custom' else None)
    quote = lambda line: client.post('/api/checkout/quote', json={'zone_id': zone, 'items': [line]})
    # Too few / too many / duplicate / unavailable choices are all rejected.
    assert quote(_box_line(['BAS-TOM-150'])).status_code == 400
    assert quote(_box_line(['BAS-TOM-150', 'BAS-GAR-050', 'BAS-CHI-050'])).status_code == 400
    assert quote(_box_line(['BAS-TOM-150', 'BAS-TOM-150'])).status_code == 400
    assert quote(_box_line(['BAS-TOM-150', 'BAS-ONI-150'])).status_code == 409
    # Valid selection: price is the box price, unchanged by choices.
    ok = quote(_box_line(['BAS-TOM-150', 'BAS-GAR-050']))
    assert ok.status_code == 200, ok.text
    assert ok.json()['subtotal'] == 4900
    body = {'customer': 'اختبار بوكس', 'phone': '0500000000', 'zone_id': zone,
            'address': 'شارع تجريبي', 'method': 'whatsapp',
            'request_key': uuid.uuid4().hex,
            'items': [_box_line(['BAS-TOM-150', 'BAS-GAR-050'])], **delivery_slot()}
    res = client.post('/api/checkout', json=body)
    assert res.status_code == 200, res.text
    order = client.get(f"/api/orders/{res.json()['id']}?token={res.json()['token']}").json()
    line = order['items'][0]
    assert line['is_box'] is True and line['unit_halalas'] == 4900
    assert [c['product_id'] for c in line['box_choices']] == ['BAS-TOM-150', 'BAS-GAR-050']
    assert all(c['name'] for c in line['box_choices'])
    assert [c['product_id'] for c in line['box_contents']] == ['BAS-ONI-150']
    # Admin payload carries the same snapshot.
    admin = client.get('/api/admin/data', auth=AUTH).json()
    assert 'BAS-TOM-150' in admin['orders'][0]['items_json']


def test_customized_box_reserves_and_releases_chosen_stock(client, monkeypatch):
    zone = enable(client, 'whatsapp')
    _enable_choice_products(client)
    # Track stock on a chosen component only.
    assert client.put('/api/admin/products/BAS-TOM-150', auth=AUTH, json={
        'options': {'revision': 0, 'stock': 3, 'variants': [], 'modifiers': []}}).status_code == 200
    monkeypatch.setattr(m.subscriptions, 'cart_box',
                        lambda conn, plan_id: _selection_plan() if plan_id == 'custom' else None)

    def stock():
        products = client.get('/api/admin/data', auth=AUTH).json()['products']
        return next(p for p in products if p['id'] == 'BAS-TOM-150')['options']['stock']

    # 4 boxes need 4 of the chosen component: quote refuses oversell.
    over = client.post('/api/checkout/quote',
                       json={'zone_id': zone, 'items': [_box_line(['BAS-TOM-150', 'BAS-GAR-050'], qty=4)]})
    assert over.status_code == 409
    body = {'customer': 'اختبار مخزون', 'phone': '0500000000', 'zone_id': zone,
            'address': 'شارع تجريبي', 'method': 'whatsapp',
            'request_key': uuid.uuid4().hex,
            'items': [_box_line(['BAS-TOM-150', 'BAS-GAR-050'], qty=2)], **delivery_slot()}
    res = client.post('/api/checkout', json=body)
    assert res.status_code == 200, res.text
    assert stock() == 1  # 2 chosen components reserved
    oid = res.json()['id']
    assert client.put(f'/api/admin/orders/{oid}', auth=AUTH,
                      json={'fulfilment': 'canceled'}).status_code == 200
    assert stock() == 3  # released on cancellation


def test_plain_box_rejects_choices_and_product_rejects_box_choices(client, monkeypatch):
    zone = enable(client, 'whatsapp')
    plain = _selection_plan()
    del plain['selection']
    monkeypatch.setattr(m.subscriptions, 'cart_box', lambda conn, plan_id: plain)
    line = _box_line(['BAS-TOM-150'])
    assert client.post('/api/checkout/quote',
                       json={'zone_id': zone, 'items': [line]}).status_code == 400
    product_line = {'id': 'BAS-ONI-150', 'quantity': 1,
                    'box_choices': [{'product_id': 'BAS-TOM-150'}]}
    assert client.post('/api/checkout/quote',
                       json={'zone_id': zone, 'items': [product_line]}).status_code == 400


def test_admin_lazy_scripts_and_noscript():
    html = (STATIC / 'admin.html').read_text()
    assert '<noscript>' in html
    for heavy in ('subscription-offers-admin', 'subscription-contracts-admin',
                  'appearance', 'banners', 'coupons', 'notifications'):
        assert f'/static/{heavy}.js' not in html, heavy
    assert '/static/admin-lazy.js' in html
    lazy = (STATIC / 'admin-lazy.js').read_text()
    for heavy in ('subscription-offers-admin', 'appearance', 'banners'):
        assert heavy in lazy
    css = (STATIC / 'design-system.css').read_text()
    assert 'body.adminPage textarea { font-size: 16px;' in css
    assert '.heroArtwork' not in css  # confirmed orphan rules removed
