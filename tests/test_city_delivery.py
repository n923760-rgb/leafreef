import hashlib
import json
import pytest
from app import main as m
from test_checkout import AUTH, client, enable, order


def add_city(client,name='أبها',fee=1000):
    response=client.post('/api/admin/cities',auth=AUTH,json={'city':name,'fee_halalas':fee,'enabled':True})
    assert response.status_code==200,response.text
    return response.json()['id']


def test_city_management_is_authenticated_unique_and_separate_from_legacy_districts(client):
    assert client.post('/api/admin/cities',json={'city':'أبها','fee_halalas':1000}).status_code==401
    # A district for an unregistered city is rejected (no more fixed
    # three-city list, but registration is required first).
    legacy=client.post('/api/admin/zones',auth=AUTH,json={'city':'أبها','district':'المنسك','fee_halalas':1200,'enabled':True})
    assert legacy.status_code==400
    zid=add_city(client,'  مدينة   جديدة  ')
    assert client.get('/api/catalog').json()['cities'][0]['city']=='مدينة جديدة'
    assert client.post('/api/admin/cities',auth=AUTH,json={'city':'مدينة جديدة','fee_halalas':1500}).status_code==409
    # Any registered, enabled city accepts districts, with normalized
    # duplicate detection; a city row cannot be edited as a district.
    district=client.post('/api/admin/zones',auth=AUTH,json={'city':' مدينة  جديدة ','district':'حي النور','fee_halalas':1200,'enabled':True})
    assert district.status_code==200,district.text
    assert client.post('/api/admin/zones',auth=AUTH,json={'city':'مدينة جديدة','district':' حي  النور ','fee_halalas':900,'enabled':True}).status_code==409
    assert client.put('/api/admin/zones/'+zid,auth=AUTH,json={'city':'مدينة جديدة','district':'حي آخر','fee_halalas':900,'enabled':True}).status_code==404
    assert client.put('/api/admin/cities/'+district.json()['id'],auth=AUTH,json={'city':'أبها','fee_halalas':1000}).status_code==404
    assert client.put('/api/admin/cities/'+zid,auth=AUTH,json={'city':'مدينة جديدة','fee_halalas':1500,'enabled':False}).status_code==200
    assert client.get('/api/catalog').json()['cities']==[]
    assert len(client.get('/api/admin/data',auth=AUTH).json()['cities'])==1
    # Disabled city no longer accepts new districts.
    assert client.post('/api/admin/zones',auth=AUTH,json={'city':'مدينة جديدة','district':'حي ثانٍ','fee_halalas':900,'enabled':True}).status_code==400


def test_city_checkout_fees_and_name_are_saved_and_location_is_private(client):
    enable(client);zid=client.get('/api/catalog').json()['cities'][0]['id']
    payload={**order(zid,'whatsapp'),'request_key':'a'*32,'location_url':'https://maps.app.goo.gl/example','notes':'قرب الباب'}
    response=client.post('/api/checkout',json=payload)
    assert response.status_code==200,response.text
    saved=response.json();assert saved['total']==2100
    assert client.put('/api/admin/cities/'+zid,auth=AUTH,json={'city':'أبها الجديدة','fee_halalas':2000,'enabled':True}).status_code==200
    admin=client.get('/api/admin/data',auth=AUTH).json()['orders'][0]
    assert admin['shipping']==1000 and admin['total']==2100 and admin['city']=='أبها'
    assert 'https://maps.app.goo.gl/example' in admin['notes']
    assert client.post('/api/checkout',json=payload).json()['id']==saved['id']
    tracked=client.get('/api/orders/'+saved['id'],params={'token':saved['token']}).json()
    assert tracked['shipping']==1000 and 'example' not in tracked['whatsapp_url']
    assert 'location_url' not in tracked
    assert client.put('/api/admin/cities/'+zid,auth=AUTH,json={'city':'أبها','fee_halalas':2000,'enabled':False}).status_code==200
    assert client.post('/api/checkout',json={**payload,'request_key':'b'*32}).status_code==400


@pytest.mark.parametrize('url',['https://evil.example/maps','javascript:alert(1)','https://google.com/search?q=x','https://user:pass@maps.google.com/maps','http://maps.apple.com/'])
def test_location_rejects_unapproved_links(client,url):
    assert client.post('/api/checkout',json={**order('missing'),'location_url':url}).status_code==422


def test_retry_without_location_keeps_pre_update_fingerprint(client):
    zone=enable(client);payload={**order(zone),'request_key':'c'*32}
    saved=client.post('/api/checkout',json=payload).json()
    old=m.Checkout(**payload).model_dump(exclude={'request_key','location_url','coupon_code','expected_total_halalas'})
    for _i in old['items']: _i.pop('box_choices', None)  # pre-box-choices payload
    expected=hashlib.sha256(json.dumps(old,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    with m.db() as conn:
        assert conn.execute('SELECT fingerprint FROM checkout_requests WHERE request_key=?',('c'*32,)).fetchone()['fingerprint']==expected
    assert client.post('/api/checkout',json={**payload,'location_url':''}).json()['id']==saved['id']
