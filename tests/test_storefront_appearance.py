"""Independent hero media remains private until a publication flow exists."""
from test_product_admin_v4 import client, AUTH
from test_postgres_orders import pg_client, sqlite_client
from test_banners import png


def lifecycle(c):
    url = '/api/admin/appearance'
    assert c.get(url).status_code == 401
    doc = c.get(url, auth=AUTH).json()
    assert doc['hero'] == {'desktop': '', 'mobile': ''}
    catalog = c.get('/api/catalog').json()
    def upload(slot, revision, auth=AUTH, data=None):
        return c.post(url + '/hero/' + slot + '/image',
                      params={'revision': revision}, auth=auth,
                      files={'image': ('a.png', png() if data is None else data, 'image/png')})
    assert upload('desktop', doc['revision'], auth=None).status_code == 401
    assert upload('invalid', doc['revision']).status_code == 422
    assert upload('desktop', doc['revision'], data=b'invalid').status_code == 415
    response = upload('desktop', doc['revision'])
    assert response.status_code == 200, response.text
    first = response.json()
    assert first['hero']['mobile'] == ''
    assert c.get(first['hero']['desktop']).headers['content-type'] == 'image/webp'
    assert upload('mobile', doc['revision']).status_code == 409
    response = upload('mobile', first['revision'])
    assert response.status_code == 200, response.text
    final = response.json()
    assert final['hero']['desktop'] == first['hero']['desktop']
    assert final['hero']['mobile'] != final['hero']['desktop']
    assert c.get(url, auth=AUTH).json() == final
    assert c.get('/api/catalog').json() == catalog


def test_appearance_sqlite(client):
    lifecycle(client)


def test_appearance_postgres(pg_client):
    lifecycle(pg_client)
