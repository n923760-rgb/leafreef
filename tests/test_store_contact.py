from urllib.parse import urlsplit, parse_qs
from app import main as m
from test_checkout import AUTH, client, enable, order


def test_contact_survives_session_and_excludes_private_data(client, monkeypatch):
    zone=enable(client)
    monkeypatch.setattr(m,'PAYMENT_KEY','')
    created=client.post('/api/checkout',json=order(zone,'whatsapp'))
    assert created.status_code==200
    saved=created.json()
    assert saved['payment_status']=='awaiting_confirmation' and not saved['payment_url']
    assert client.get('/api/orders/'+saved['id'],params={'token':'wrong'}).status_code==404
    data=client.get('/api/orders/'+saved['id'],params={'token':saved['token']}).json()
    url=data['whatsapp_url'];message=parse_qs(urlsplit(url).query)['text'][0]
    assert urlsplit(url).netloc=='wa.me' and saved['id'] in message
    assert saved['token'] not in url and '0500000000' not in message and 'شارع' not in message
    assert data['status']=='awaiting_confirmation'
    with m.db() as conn: conn.execute("UPDATE config SET value='0' WHERE key='whatsapp_active'")
    assert client.get('/api/orders/'+saved['id'],params={'token':saved['token']}).json()['whatsapp_url'] is None


def test_announcement_permissions_limit_and_old_clients(client):
    enable(client)
    payload={'shop_active':False,'whatsapp_active':True,'bank_active':False,'moyasar_active':False,'minimum_halalas':0,'whatsapp':'966500000000'}
    assert client.get('/api/catalog').json()['announcement']==''
    announced={**payload,'announcement_text':'  إعلان 🌿 <script>alert(1)</script>  ','announcement_enabled':True}
    assert client.put('/api/admin/config',json=announced).status_code==401
    assert client.put('/api/admin/config',auth=AUTH,json=announced).status_code==200
    assert client.get('/api/catalog').json()['announcement']=='إعلان 🌿 <script>alert(1)</script>'
    assert client.put('/api/admin/config',auth=AUTH,json=payload).status_code==200
    assert client.get('/api/catalog').json()['announcement'].startswith('إعلان')
    assert client.put('/api/admin/config',auth=AUTH,json={**announced,'announcement_text':'x'*181}).status_code==422
    assert client.put('/api/admin/config',auth=AUTH,json={**announced,'announcement_enabled':False}).status_code==200
    assert client.get('/api/catalog').json()['announcement']==''
    assert client.put('/api/admin/config',auth=AUTH,json={**announced,'announcement_text':'   '}).status_code==200
    assert client.get('/api/catalog').json()['announcement']==''
