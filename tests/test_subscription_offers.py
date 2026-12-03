"""Subscription offers are informational and must not affect checkout."""
from test_postgres_orders import pg_client, sqlite_client, AUTH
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
    with m.db() as conn:
        assert conn.execute('SELECT count(*) FROM orders').fetchone()[0] == count
        assert conn.execute("SELECT count(*) FROM audit_log WHERE action=?",('subscription_offers_updated',)).fetchone()[0] == 1
        conn.execute('UPDATE config SET value=? WHERE key=?',('0','whatsapp_active'))
    assert 'subscription_offers' not in c.get('/api/catalog').json()
    assert c.put(URL,auth=AUTH,params={'revision':saved['revision']},json=dict(body,enabled=False)).status_code==200


def test_subscription_offers_sqlite(sqlite_client):
    lifecycle(sqlite_client)


def test_subscription_offers_postgres(pg_client):
    lifecycle(pg_client)
