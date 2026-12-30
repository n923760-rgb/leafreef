from app import main as m
from app import subscriptions
from test_checkout import client, AUTH, delivery_slot, enable

BOX_LINE = {'id': 'box-day', 'quantity': 1, 'variant_id': 'default', 'modifier_ids': [], 'expected_unit_halalas': 3900}


def _plan(**overrides):
    plan = {
        'id': 'day', 'name': 'بوكس اليوم', 'description': 'بوكس يومي طازج',
        'cadence': 'daily', 'deliveries': 1, 'price_halalas': 3900,
        'delivery_included': False, 'enabled': True,
        'purchase_type': 'one_time', 'badge': 'جديد', 'image': '',
        'contents': [{'product_id': 'BAS-ONI-150', 'variant_id': 'default',
                      'modifier_id': '', 'quantity': 1}],
    }
    plan.update(overrides)
    return plan


def _order(zone, plan_ref):
    import uuid
    return {'customer': 'اختبار بوكس', 'phone': '0500000000', 'zone_id': zone,
            'address': 'شارع تجريبي قرب المعلم', 'method': 'whatsapp',
            'request_key': uuid.uuid4().hex,
            'items': [dict(BOX_LINE)], **delivery_slot()}


def test_daily_box_cart_quote_and_checkout(client, monkeypatch):
    zone = enable(client, 'whatsapp')
    monkeypatch.setattr(m.subscriptions, 'cart_box', lambda conn, plan_id: _plan() if plan_id == 'day' else None)
    preview = client.post('/api/checkout/quote', json={'zone_id': zone, 'items': [dict(BOX_LINE)]})
    assert preview.status_code == 200, preview.text
    assert preview.json()['subtotal'] == 3900
    assert preview.json()['shipping'] == 1200
    assert preview.json()['total'] == 5100
    response = client.post('/api/checkout', json=_order(zone, None))
    assert response.status_code == 200, response.text
    order = client.get(f"/api/orders/{response.json()['id']}?token={response.json()['token']}").json()
    assert order['items'][0]['name'] == 'بوكس اليوم'
    assert order['items'][0]['is_box'] is True
    assert order['total'] == 5100


def test_daily_box_with_included_delivery_waives_shipping(client, monkeypatch):
    zone = enable(client, 'whatsapp')
    monkeypatch.setattr(m.subscriptions, 'cart_box', lambda conn, plan_id: _plan(delivery_included=True))
    preview = client.post('/api/checkout/quote', json={'zone_id': zone, 'items': [dict(BOX_LINE)]})
    assert preview.status_code == 200, preview.text
    assert preview.json()['shipping'] == 0
    assert preview.json()['total'] == 3900


def test_box_price_change_and_restricted_boxes_are_rejected(client, monkeypatch):
    zone = enable(client, 'whatsapp')
    monkeypatch.setattr(m.subscriptions, 'cart_box', lambda conn, plan_id: _plan())
    changed = dict(BOX_LINE, expected_unit_halalas=1)
    assert client.post('/api/checkout/quote', json={'zone_id': zone, 'items': [changed]}).status_code == 409
    monkeypatch.setattr(m.subscriptions, 'cart_box', lambda conn, plan_id: None)
    assert client.post('/api/checkout/quote', json={'zone_id': zone, 'items': [dict(BOX_LINE)]}).status_code == 409
    assert client.post('/api/checkout', json=_order(zone, None)).status_code == 409


def test_box_city_restriction_is_enforced(client, monkeypatch):
    zone = enable(client, 'whatsapp')
    monkeypatch.setattr(m.subscriptions, 'cart_box', lambda conn, plan_id: _plan(city_ids=['other-city']))
    response = client.post('/api/checkout/quote', json={'zone_id': zone, 'items': [dict(BOX_LINE)]})
    assert response.status_code == 409
    assert 'مدينة' in response.json()['detail']


def test_public_marks_only_fixed_daily_box_as_cart_enabled(monkeypatch):
    offers = subscriptions.Offers(enabled=True, plans=[
        _plan(),
        _plan(id='week', cadence='weekly', name='بوكس الأسبوع'),
    ])
    monkeypatch.setattr(subscriptions, 'read', lambda conn: {'revision': 'r', 'offers': offers.model_dump()})
    product = {'id': 'BAS-ONI-150', 'name': 'بصل', 'weight': 150, 'unit': 'جم',
               'price_halalas': 550, 'price_approved': 1, 'enabled': 1,
               'options_json': '{}'}
    public = subscriptions.public(None, [product], [])
    plans = {plan['id']: plan for plan in public['plans']}
    assert plans['day'].get('cart_enabled') is True
    assert 'cart_enabled' not in plans['week']
