"""Subscription offers are informational and must not affect checkout."""
from test_postgres_orders import pg_client, sqlite_client, AUTH
from test_product_options import explicit_config, options
from app import main as m


URL = '/api/admin/subscription-offers'
PLAN = {'id':'weekly-box','name':'باقة الأسبوع','description':'خضار مجهزة حسب الباقة',
        'cadence':'weekly','deliveries':2,'price_halalas':10000,
        'delivery_included':False,'enabled':True}


def lifecycle(c):
    assert c.get(URL).status_code == 401
    original = c.get(URL, auth=AUTH).json()
    assert original['offers']['enabled'] is False
    assert 'subscription_offers' not in c.get('/api/catalog').json()
    body = {'enabled':True,'headline':'اشتراكات ليف ريف','description':'باقات أسبوعية وشهرية',
            'plans':[PLAN, dict(PLAN,id='hidden',enabled=False)]}
    assert c.put(URL,params={'revision':original['revision']},json=body).status_code == 401
    for invalid in (dict(body,plans=[PLAN,PLAN]),dict(body,plans=[]),
                    dict(body,plans=[dict(PLAN,price_halalas=1.5)]),
                    dict(body,plans=[dict(PLAN,deliveries=8)]),
                    dict(body,plans=[dict(PLAN,price_halalas=0)])):
        assert c.put(URL,auth=AUTH,params={'revision':original['revision']},json=invalid).status_code == 422
    with m.db() as conn:
        count = conn.execute('SELECT count(*) FROM orders').fetchone()[0]
        conn.execute("UPDATE config SET value=? WHERE key=?", ('0','shop_active'))
    response=c.put(URL,auth=AUTH,params={'revision':original['revision']},json=body)
    assert response.status_code == 200, response.text
    saved=response.json()
    assert c.put(URL,auth=AUTH,params={'revision':original['revision']},json=body).status_code == 409
    assert 'subscription_offers' not in c.get('/api/catalog').json()
    with m.db() as conn:
        for key,value in [('shop_active','1'),('whatsapp_active','1'),('whatsapp','966500000000')]:
            conn.execute('UPDATE config SET value=? WHERE key=?',(value,key))
    public=c.get('/api/catalog').json()['subscription_offers']
    assert public['mode']=='inquiry' and public['plans']==[PLAN]
    assert c.get(URL+'/choices').status_code==401
    assert c.put('/api/admin/products/BAS-ONI-150',auth=AUTH,json={'enabled':True,'price_halalas':550}).status_code==200
    explicit_config(c)
    product_url = '/api/admin/products/BAS-ONI-150'
    configured = options(c)
    configured['variants'][0]['stock'] = 0
    assert c.put(product_url, auth=AUTH, json={'options': configured}).status_code == 200
    configured = options(c)
    choices = c.get(URL+'/choices', auth=AUTH).json()
    assert {(x['variant_id'], x['modifier_id']) for x in choices if x['product_id']=='BAS-ONI-150'} == {
        ('family', ''), ('family', 'diced'),
    }
    line = {'product_id':'BAS-ONI-150','variant_id':'family','modifier_id':'diced','quantity':2}
    for invalid in (dict(line, product_id='missing'), dict(line, variant_id='default'),
                    dict(line, variant_id='unknown'), dict(line, modifier_id='unknown')):
        response=c.put(URL,auth=AUTH,params={'revision':saved['revision']},json=dict(body,plans=[dict(PLAN,contents=[invalid])]))
        assert response.status_code==409,response.text
    assert c.put(URL,auth=AUTH,params={'revision':saved['revision']},json=dict(body,plans=[dict(PLAN,contents=[line,line])])).status_code==422
    response=c.put(URL,auth=AUTH,params={'revision':saved['revision']},json=dict(body,plans=[dict(PLAN,contents=[line])]))
    assert response.status_code==200,response.text
    saved=response.json()
    visible=c.get('/api/catalog').json()['subscription_offers']['plans'][0]
    assert visible['price_halalas']==PLAN['price_halalas']
    assert visible['contents'] == [{
        'name':'بصل أحمر مقطع', 'variant_name':'عبوة عائلية', 'weight':750,
        'unit':'جم', 'quantity':2, 'modifiers':['مكعبات'],
    }]
    assert options(c) == configured
    configured['modifiers'][0]['enabled'] = False
    assert c.put(product_url, auth=AUTH, json={'options': configured}).status_code == 200
    assert 'subscription_offers' not in c.get('/api/catalog').json()
    assert c.get(URL,auth=AUTH).json()==saved
    with m.db() as conn:
        assert conn.execute('SELECT count(*) FROM orders').fetchone()[0] == count
        assert conn.execute('SELECT count(*) FROM stock_reservations').fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM audit_log WHERE action=?",('subscription_offers_updated',)).fetchone()[0] == 2
        conn.execute('UPDATE config SET value=? WHERE key=?',('0','whatsapp_active'))
    assert 'subscription_offers' not in c.get('/api/catalog').json()
    assert c.put(URL,auth=AUTH,params={'revision':saved['revision']},json=dict(body,enabled=False)).status_code==200


def test_subscription_offers_sqlite(sqlite_client):
    lifecycle(sqlite_client)


def test_subscription_offers_postgres(pg_client):
    lifecycle(pg_client)
