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
    assert original['offers']['banner_enabled'] is False
    assert 'subscription_offers' not in c.get('/api/catalog').json()
    body = {'enabled':True,'headline':'اشتراكات ليف ريف','description':'باقات أسبوعية وشهرية',
            'plans':[PLAN, dict(PLAN,id='hidden',enabled=False)]}
    assert c.put(URL,params={'revision':original['revision']},json=body).status_code == 401
    for invalid in (dict(body,plans=[PLAN,PLAN]),dict(body,plans=[]),
                    dict(body,plans=[dict(PLAN,price_halalas=1.5)]),
                    dict(body,plans=[dict(PLAN,deliveries=8)]),
                    dict(body,plans=[dict(PLAN,price_halalas=0)]),dict(body,banner_enabled='yes')):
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
    assert public['banner_enabled'] is False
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
        'product_id':'BAS-ONI-150', 'variant_id':'family', 'modifier_id':'diced',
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


def flexible_lifecycle(c):
    base = c.get(URL, auth=AUTH).json()
    line = {'product_id':'BAS-ONI-150', 'variant_id':'family', 'modifier_id':'', 'quantity':1}
    second = dict(line, product_id='BAS-TOM-150', variant_id='default')
    product_url = '/api/admin/products/'
    cfg = options(c)
    cfg['variants'][0]['stock'] = None
    assert c.put(product_url + line['product_id'], auth=AUTH, json={'enabled':True, 'options':cfg}).status_code == 200
    assert c.put(product_url + second['product_id'], auth=AUTH,
                 json={'enabled':True, 'price_halalas':550}).status_code == 200

    def save(selection, contents=(), revision=base['revision']):
        plan = dict(PLAN, selection=selection, contents=list(contents))
        return c.put(URL, auth=AUTH, params={'revision':revision}, json={
            **base['offers'], 'enabled':True, 'plans':[plan],
        })

    assert save({'pick_count':3, 'choices':[line, second]}).status_code == 422
    assert save({'pick_count':1, 'choices':[line, line]}).status_code == 422
    assert save({'pick_count':1, 'choices':[line]}, [line]).status_code == 422
    assert save({'pick_count':1, 'choices':[line, dict(second, product_id='missing')]}).status_code == 409
    result = save({'pick_count':1, 'choices':[line, second]})
    assert result.status_code == 200, result.text
    saved = result.json()
    assert c.get(URL, auth=AUTH).json() == saved
    with m.db() as conn:
        for key, value in [('shop_active','1'), ('whatsapp_active','1'), ('whatsapp','966500000000')]:
            conn.execute('UPDATE config SET value=? WHERE key=?', (value,key))

    def selection():
        return c.get('/api/catalog').json()['subscription_offers']['plans'][0]['selection']

    assert selection()['pick_count'] == 1
    assert [item['name'] for item in selection()['choices']] == ['بصل أحمر مقطع', 'طماطم مقطعة']
    assert c.put(product_url + second['product_id'], auth=AUTH, json={'enabled':False}).status_code == 200
    assert [item['name'] for item in selection()['choices']] == ['بصل أحمر مقطع']
    assert c.put(product_url + line['product_id'], auth=AUTH, json={'enabled':False}).status_code == 200
    assert 'subscription_offers' not in c.get('/api/catalog').json()
    assert c.get(URL, auth=AUTH).json() == saved
    with m.db() as conn:
        assert conn.execute('SELECT count(*) FROM orders').fetchone()[0] == 0
        assert conn.execute('SELECT count(*) FROM stock_reservations').fetchone()[0] == 0


def rotation_lifecycle(c):
    current = c.get(URL, auth=AUTH).json()
    onion = {'product_id':'BAS-ONI-150', 'variant_id':'family', 'quantity':3}
    tomato = {'product_id':'BAS-TOM-150', 'variant_id':'default', 'quantity':1}

    def save(menus, contents=()):
        return c.put(URL, auth=AUTH, params={'revision':current['revision']}, json={
            **current['offers'], 'plans':[dict(PLAN, delivery_menus=menus, contents=list(contents))],
        })

    assert save([[onion]]).status_code == 422
    assert save([[onion], []]).status_code == 422
    assert save([[onion, onion], [tomato]]).status_code == 422
    assert save([[onion], [tomato]], [onion]).status_code == 422
    assert save([[onion], [tomato]]).status_code == 409
    for product in (onion, tomato):
        assert c.put('/api/admin/products/' + product['product_id'], auth=AUTH,
                     json={'enabled':True}).status_code == 200
    saved = save([[onion], [tomato, dict(onion, quantity=2)]])
    assert saved.status_code == 200, saved.text
    assert c.get(URL, auth=AUTH).json() == saved.json()
    plan = c.get('/api/catalog').json()['subscription_offers']['plans'][0]
    assert plan['price_halalas'] == PLAN['price_halalas']
    assert [[(item['name'], item['quantity']) for item in menu] for menu in plan['delivery_menus']] == [
        [('بصل أحمر مقطع', 3)], [('طماطم مقطعة', 1), ('بصل أحمر مقطع', 2)],
    ]
    assert c.put('/api/admin/products/' + tomato['product_id'], auth=AUTH,
                 json={'enabled':False}).status_code == 200
    assert 'subscription_offers' not in c.get('/api/catalog').json()
    assert c.get(URL, auth=AUTH).json() == saved.json()


def coverage_lifecycle(c):
    assert c.get(URL+'/cities').status_code == 401
    city_url = '/api/admin/cities'
    city = {'city':'مدينة تغطية الاشتراك', 'fee_halalas':1000, 'enabled':True}
    created = c.post(city_url, auth=AUTH, json=city)
    assert created.status_code == 200, created.text
    city_id = created.json()['id']
    other = c.post(city_url, auth=AUTH, json=dict(city, city='مدينة للاختبار العام'))
    assert other.status_code == 200, other.text
    assert any(row['id'] == city_id for row in c.get(URL+'/cities', auth=AUTH).json())
    base = c.get(URL, auth=AUTH).json()

    def save(ids):
        return c.put(URL, auth=AUTH, params={'revision':base['revision']}, json={
            **base['offers'], 'plans':[dict(PLAN, city_ids=ids), dict(PLAN, id='all-cities'),
                                        dict(PLAN, id='monthly-box', cadence='monthly', deliveries=4, city_ids=ids)],
        })

    assert save([city_id,city_id]).status_code == 422
    assert save(['unknown-city']).status_code == 409
    result = save([city_id])
    assert result.status_code == 200, result.text

    def public_plans():
        return {plan['id']:plan for plan in c.get('/api/catalog').json()['subscription_offers']['plans']}

    plans = public_plans()
    assert plans[PLAN['id']]['city_ids'] == [city_id]
    assert 'city_ids' not in plans['all-cities']
    assert plans['monthly-box']['cadence']=='monthly'
    review=c.get('/api/admin/data',auth=AUTH).json()['launch_review']['subscription_review']
    assert review['weekly_offers']==2 and review['monthly_offers']==1
    assert review['inquiry_visible']
    assert review['active_cities']>=2
    assert c.put(city_url+'/'+city_id, auth=AUTH, json=dict(city, enabled=False)).status_code == 200
    assert set(public_plans()) == {'all-cities'}
    review=c.get('/api/admin/data',auth=AUTH).json()['launch_review']['subscription_review']
    assert review['weekly_offers']==1 and review['monthly_offers']==0
    with m.db() as conn:
        conn.execute("UPDATE zones SET enabled=0 WHERE district=''" )
    assert not c.get('/api/admin/data',auth=AUTH).json()['launch_review']['subscription_review']['inquiry_visible']
    assert c.get(URL, auth=AUTH).json() == result.json()
    assert c.put(city_url+'/'+city_id, auth=AUTH, json=city).status_code == 200
    assert public_plans()[PLAN['id']]['city_ids'] == [city_id]


def test_subscription_offers_sqlite(sqlite_client):
    lifecycle(sqlite_client)
    flexible_lifecycle(sqlite_client)
    rotation_lifecycle(sqlite_client)
    coverage_lifecycle(sqlite_client)


def test_subscription_offers_postgres(pg_client):
    lifecycle(pg_client)
    flexible_lifecycle(pg_client)
    rotation_lifecycle(pg_client)
    coverage_lifecycle(pg_client)
