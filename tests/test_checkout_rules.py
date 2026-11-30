"""Parity checks for quote and checkout; only disposable test data."""
import pytest
from app import main as m
from test_checkout import client, AUTH, enable, order
from test_postgres_orders import pg_client, sqlite_client


def eligibility_scenario(client, case, status):
    zone = enable(client, 'whatsapp')
    body = order(zone, 'whatsapp')
    if case == 'zone':
        body['zone_id'] = 'missing'
    elif case == 'product':
        body['items'][0]['id'] = 'missing'
    elif case == 'price':
        body['items'][0]['expected_unit_halalas'] = 1
    else:
        with m.db() as conn:
            conn.execute("UPDATE config SET value='5000' WHERE key='minimum_halalas'")
    preview = client.post('/api/checkout/quote', json={
        'zone_id': body['zone_id'], 'items': body['items'],
    })
    submit = client.post('/api/checkout', json=body)
    assert preview.status_code == submit.status_code == status
    assert preview.json()['detail'] == submit.json()['detail']
    assert client.get('/api/admin/data', auth=AUTH).json()['orders'] == []


def inventory_scenario(client):
    zone = enable(client, 'whatsapp')
    pid = 'BAS-ONI-150'
    response = client.put('/api/admin/products/'+pid, auth=AUTH, json={
        'options': {'revision': 0, 'stock': 3, 'variants': [], 'modifiers': []},
    })
    assert response.status_code == 200, response.text
    body = order(zone, 'whatsapp')
    body['items'][0]['expected_unit_halalas'] = 550
    def stock():
        data = client.get('/api/admin/data', auth=AUTH).json()
        return next(p for p in data['products'] if p['id'] == pid)['options']['stock']
    assert stock() == 3
    preview = client.post('/api/checkout/quote', json={'zone_id': zone, 'items': body['items']})
    assert preview.status_code == 200, preview.text
    assert stock() == 3
    result = client.post('/api/checkout', json=body)
    assert result.status_code == 200, result.text
    assert result.json()['total'] == preview.json()['total']
    assert stock() == 1


@pytest.mark.parametrize('case,status', [
    ('zone', 400), ('product', 409), ('price', 409), ('minimum', 409),
])
def test_quote_and_checkout_share_eligibility_errors(client, case, status):
    eligibility_scenario(client, case, status)


@pytest.mark.parametrize('case,status', [
    ('zone', 400), ('product', 409), ('price', 409), ('minimum', 409),
])
def test_postgres_quote_and_checkout_share_eligibility_errors(pg_client, case, status):
    eligibility_scenario(pg_client, case, status)


def test_quote_does_not_reserve_inventory_and_checkout_uses_same_price(client):
    inventory_scenario(client)


def test_postgres_quote_does_not_reserve_inventory_and_checkout_uses_same_price(pg_client):
    inventory_scenario(pg_client)
