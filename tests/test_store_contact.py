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


def test_storefront_copy_is_admin_editable_but_legacy_settings_do_not_wipe_it(client):
    basic = dict(shop_active=False, whatsapp_active=False,
                 bank_active=False, moyasar_active=False, minimum_halalas=0)
    defaults = client.get('/api/catalog').json()['storefront']
    assert defaults['headline'] == 'خضار مقطّعة، جاهزة للطبخ'
    assert defaults['subtitle'] == 'وفّر وقت التقطيع. اختر خضارك ومكساتك للطبخ.'
    assert not defaults['promo_enabled']

    content = {
        **basic,
        'storefront_headline': '  ليف ريف اليوم  ',
        'storefront_subtitle': ' خضار وفواكه مجهزة ',
        'storefront_footnote': ' احفظ العبوات مبردة ',
        'storefront_promo_title': ' خصم <script>اختبار</script> ',
        'storefront_promo_text': ' عرض هذا الأسبوع ',
        'storefront_promo_enabled': True,
    }
    assert client.put('/api/admin/config', json=content).status_code == 401
    resp = client.put('/api/admin/config', auth=AUTH, json=content)
    assert resp.status_code == 200, resp.text

    visible = client.get('/api/catalog').json()['storefront']
    assert visible == {
        'headline': 'ليف ريف اليوم',
        'subtitle': 'خضار وفواكه مجهزة',
        'footnote': 'احفظ العبوات مبردة',
        'promo_title': 'خصم <script>اختبار</script>',
        'promo_text': 'عرض هذا الأسبوع',
        'promo_enabled': True,
        'about': '', 'featured_ids': [], 'delivery_policy': '', 'returns_policy': '',
    }

    assert client.put('/api/admin/config', auth=AUTH, json=basic).status_code == 200
    assert client.get('/api/catalog').json()['storefront'] == visible

    disable = {**basic, 'storefront_promo_enabled': False}
    assert client.put('/api/admin/config', auth=AUTH, json=disable).status_code == 200
    assert client.get('/api/catalog').json()['storefront']['promo_enabled'] is False

    hidden_empty = {**basic, 'storefront_promo_title': ' ', 'storefront_promo_enabled': True}
    assert client.put('/api/admin/config', auth=AUTH, json=hidden_empty).status_code == 200
    assert client.get('/api/catalog').json()['storefront']['promo_enabled'] is False

    for field, size in [
        ('storefront_headline', 81),
        ('storefront_subtitle', 101),
        ('storefront_footnote', 161),
        ('storefront_promo_title', 91),
        ('storefront_promo_text', 221),
    ]:
        assert client.put('/api/admin/config', auth=AUTH,
                          json={**basic, field: 'x' * size}).status_code == 422

    admin = client.get('/api/admin/data', auth=AUTH).json()
    assert admin['config']['storefront_headline'] == 'ليف ريف اليوم'
    assert admin['config']['storefront_promo_enabled'] == '1'
