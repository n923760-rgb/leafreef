import json

from test_checkout import AUTH, client, enable, order  # noqa: F401


PID = 'BAS-ONI-150'


def configured(client):
    value = {'revision': 0, 'stock': 3,
             'variants': [{'id': 'large', 'name': 'عبوة كبيرة', 'weight': 500,
                           'price_halalas': 1200, 'stock': 2, 'enabled': True}],
             'modifiers': []}
    response = client.put('/api/admin/products/' + PID, auth=AUTH, json={'options': value})
    assert response.status_code == 200, response.text
    return value


def product(client):
    return next(p for p in client.get('/api/admin/data', auth=AUTH).json()['products']
                if p['id'] == PID)


def test_receipt_and_waste_update_stock_and_leave_snapshots_unchanged(client):
    configured(client)
    zone = enable(client)
    placed = client.post('/api/checkout', json=order(zone, quantity=1))
    assert placed.status_code == 200, placed.text
    before = client.get('/api/admin/data', auth=AUTH).json()['orders'][0]
    receipt = client.post('/api/admin/products/' + PID + '/stock-adjustment',
                          auth=AUTH, json={'operation_id': 'inv-receipt-20261213a', 'variant_id': 'default', 'delta': 2,
                                           'reason': 'receipt', 'note': 'دفعة اختبار'})
    assert receipt.status_code == 200, receipt.text
    assert receipt.json()['stock'] == 4
    assert product(client)['options']['stock'] == 4
    after = client.get('/api/admin/data', auth=AUTH).json()['orders'][0]
    assert after['items_json'] == before['items_json']
    assert after['total'] == before['total']
    audit = client.get('/api/admin/data', auth=AUTH).json()['audit'][0]
    assert audit['action'] == 'inventory_adjusted'
    assert audit['target'] == PID
    assert json.loads(audit['after_json'])['stock'] == 4


def test_variant_waste_is_bounded_and_untracked_stock_is_refused(client):
    configured(client)
    waste = client.post('/api/admin/products/' + PID + '/stock-adjustment',
                        auth=AUTH, json={'operation_id': 'inv-waste-20261213a', 'variant_id': 'large', 'delta': -1,
                                         'reason': 'waste', 'note': 'تلف'})
    assert waste.status_code == 200, waste.text
    assert product(client)['options']['variants'][0]['stock'] == 1
    too_much = client.post('/api/admin/products/' + PID + '/stock-adjustment',
                           auth=AUTH, json={'operation_id': 'inv-waste-20261213b', 'variant_id': 'large', 'delta': -2,
                                            'reason': 'waste'})
    assert too_much.status_code == 409
    assert product(client)['options']['variants'][0]['stock'] == 1


def test_untracked_and_zero_adjustments_are_rejected(client):
    response = client.put('/api/admin/products/' + PID, auth=AUTH,
                          json={'options': {'revision': 0, 'stock': None,
                                            'variants': [], 'modifiers': []}})
    assert response.status_code == 200, response.text
    untracked = client.post('/api/admin/products/' + PID + '/stock-adjustment',
                            auth=AUTH, json={'operation_id': 'inv-untracked-20261213a', 'delta': 1, 'reason': 'receipt'})
    assert untracked.status_code == 409
    zero = client.post('/api/admin/products/' + PID + '/stock-adjustment',
                       auth=AUTH, json={'operation_id': 'inv-zero-20261213a', 'delta': 0, 'reason': 'correction'})
    assert zero.status_code == 422


def test_adjustment_is_idempotent_and_rejects_upper_overflow(client):
    configured(client)
    body = {'operation_id': 'inv-replay-20261213a', 'variant_id': 'default',
            'delta': 1, 'reason': 'receipt'}
    first = client.post('/api/admin/products/' + PID + '/stock-adjustment', auth=AUTH, json=body)
    assert first.status_code == 200, first.text
    second = client.post('/api/admin/products/' + PID + '/stock-adjustment', auth=AUTH, json=body)
    assert second.status_code == 200, second.text
    assert second.json()['stock'] == first.json()['stock']
    assert second.json().get('replayed') is True
    assert product(client)['options']['stock'] == 4
    overflow = client.post('/api/admin/products/' + PID + '/stock-adjustment', auth=AUTH,
                           json={'operation_id': 'inv-overflow-20261213a', 'delta': 999999,
                                 'reason': 'receipt'})
    assert overflow.status_code == 409
    assert product(client)['options']['stock'] == 4


def test_idempotency_survives_many_later_movements(client):
    configured(client)
    body = {'operation_id': 'inv-durable-20261213a', 'variant_id': 'default',
            'delta': 1, 'reason': 'receipt'}
    assert client.post('/api/admin/products/' + PID + '/stock-adjustment', auth=AUTH, json=body).status_code == 200
    for index in range(101):
        later = {'operation_id': 'inv-later-%03d-20261213' % index, 'delta': 1, 'reason': 'receipt'}
        assert client.post('/api/admin/products/' + PID + '/stock-adjustment', auth=AUTH, json=later).status_code == 200
    snapshot = product(client)['options']['stock']
    replay = client.post('/api/admin/products/' + PID + '/stock-adjustment', auth=AUTH, json=body)
    assert replay.status_code == 200, replay.text
    assert replay.json().get('replayed') is True
    assert product(client)['options']['stock'] == snapshot
