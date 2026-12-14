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


def test_publication(client):
    url = '/api/admin/appearance'
    doc = client.get(url, auth=AUTH).json()
    doc = client.post(url+'/hero/desktop/image', auth=AUTH,
                      params={'revision':doc['revision']},
                      files={'image':('a.png',png(),'image/png')}).json()
    assert 'hero_images' not in client.get('/api/catalog').json()['storefront']
    response = client.post(url+'/publish', auth=AUTH, params={'revision':doc['revision']})
    assert response.status_code == 200, response.text
    published = response.json()
    assert client.get('/api/catalog').json()['storefront']['hero_images'] == {'desktop':doc['hero']['desktop']}
    assert client.post(url+'/restore',auth=AUTH,params={'revision':doc['revision']}).status_code == 409
    response = client.post(url+'/restore',auth=AUTH,params={'revision':published['revision']})
    assert response.status_code == 200, response.text
    assert client.get('/api/catalog').json()['storefront']['hero_images'] == {}


def test_button_publication(client):
    url='/api/admin/appearance'
    doc=client.get(url,auth=AUTH).json()
    params={'revision':doc['revision']}
    payload={'label':'تسوق الآن','enabled':True}
    assert client.put(url+'/button',params=params,json=payload).status_code==401
    response=client.put(url+'/button',params=params,json=payload,auth=AUTH)
    assert response.status_code==200,response.text
    draft=response.json()
    assert 'hero_button' not in client.get('/api/catalog').json()['storefront']
    assert client.put(url+'/button',params=params,json=payload,auth=AUTH).status_code==409
    response=client.post(url+'/publish',params={'revision':draft['revision']},auth=AUTH)
    assert response.status_code==200,response.text
    assert client.get('/api/catalog').json()['storefront']['hero_button']==payload


def test_journey_image_publication(client):
    url='/api/admin/appearance'
    doc=client.get(url,auth=AUTH).json()
    response=client.post(url+'/hero/journey-1/image',auth=AUTH,params={'revision':doc['revision']},files={'image':('a.png',png(),'image/png')})
    assert response.status_code==200,response.text
    draft=response.json()
    assert 'journey_images' not in client.get('/api/catalog').json()['storefront']
    response=client.post(url+'/publish',auth=AUTH,params={'revision':draft['revision']})
    assert response.status_code==200,response.text
    assert client.get('/api/catalog').json()['storefront']['journey_images']=={'journey-1':draft['hero']['journey-1']}


def test_section_order_publication(client):
    url='/api/admin/appearance'
    doc=client.get(url,auth=AUTH).json()
    params={'revision':doc['revision']}
    order=['storePromo','preparationJourney','storeBanners']
    assert client.put(url+'/sections',auth=AUTH,params=params,json={'order':['storePromo']*3}).status_code==400
    response=client.put(url+'/sections',auth=AUTH,params=params,json={'order':order})
    assert response.status_code==200,response.text
    assert 'sections' not in client.get('/api/catalog').json()['storefront']
    response=client.post(url+'/publish',auth=AUTH,params={'revision':response.json()['revision']})
    assert response.status_code==200,response.text
    assert client.get('/api/catalog').json()['storefront']['sections']==order


def test_section_visibility_publication(client):
    url='/api/admin/appearance'
    doc=client.get(url,auth=AUTH).json()
    payload={'order':['preparationJourney','storeBanners','storePromo'],'hidden':['featuredSection']}
    response=client.put(url+'/sections',auth=AUTH,params={'revision':doc['revision']},json=payload)
    assert response.status_code==200,response.text
    assert 'hidden_sections' not in client.get('/api/catalog').json()['storefront']
    response=client.post(url+'/publish',auth=AUTH,params={'revision':response.json()['revision']})
    assert response.status_code==200,response.text
    assert client.get('/api/catalog').json()['storefront']['hidden_sections']==['featuredSection']


def test_public_snapshot_reads_once(monkeypatch):
    from app import storefront_appearance as appearance
    calls = []
    def read(conn):
        calls.append(conn)
        return {'published': {'desktop': '/media/' + 'a'*32 + '.webp', 'sections': ['storePromo', 'preparationJourney', 'storeBanners'], 'hidden_sections': ['featuredSection']}}
    monkeypatch.setattr(appearance, 'read', read)
    conn = object()
    assert appearance.public_snapshot(conn) == {'hero_images': {'desktop': '/media/' + 'a'*32 + '.webp'}, 'sections': ['storePromo', 'preparationJourney', 'storeBanners'], 'hidden_sections': ['featuredSection']}
    assert calls == [conn]


def test_palette_draft_publish_restore(client):
    url='/api/admin/appearance'
    doc=client.get(url,auth=AUTH).json()
    params={'revision':doc['revision']}
    assert client.put(url+'/palette',params=params,json={'palette':'olive'}).status_code==401
    assert client.put(url+'/palette',auth=AUTH,params=params,json={'palette':'invalid'}).status_code==422
    response=client.put(url+'/palette',auth=AUTH,params=params,json={'palette':'olive'})
    assert response.status_code==200,response.text
    assert 'palette' not in client.get('/api/catalog').json()['storefront']
    assert client.put(url+'/palette',auth=AUTH,params=params,json={'palette':'fresh'}).status_code==409
    response=client.post(url+'/publish',auth=AUTH,params={'revision':response.json()['revision']})
    assert response.status_code==200,response.text
    assert client.get('/api/catalog').json()['storefront']['palette']=='olive'
    response=client.post(url+'/restore',auth=AUTH,params={'revision':response.json()['revision']})
    assert response.status_code==200,response.text
    assert 'palette' not in client.get('/api/catalog').json()['storefront']


def test_reading_size_draft_publish_restore(client):
    url='/api/admin/appearance'
    doc=client.get(url,auth=AUTH).json()
    params={'revision':doc['revision']}
    assert client.put(url+'/reading',params=params,json={'reading_size':'large'}).status_code==401
    assert client.put(url+'/reading',auth=AUTH,params=params,json={'reading_size':'invalid'}).status_code==422
    response=client.put(url+'/reading',auth=AUTH,params=params,json={'reading_size':'large'})
    assert response.status_code==200,response.text
    assert 'reading_size' not in client.get('/api/catalog').json()['storefront']
    assert client.put(url+'/reading',auth=AUTH,params=params,json={'reading_size':'standard'}).status_code==409
    response=client.post(url+'/publish',auth=AUTH,params={'revision':response.json()['revision']})
    assert response.status_code==200,response.text
    assert client.get('/api/catalog').json()['storefront']['reading_size']=='large'
    response=client.post(url+'/restore',auth=AUTH,params={'revision':response.json()['revision']})
    assert response.status_code==200,response.text
    assert 'reading_size' not in client.get('/api/catalog').json()['storefront']


def test_order_only_edit_preserves_hidden_sections_and_explicit_empty_clears(client):
    url='/api/admin/appearance'
    doc=client.get(url,auth=AUTH).json()
    order=['preparationJourney','storeBanners','storePromo']
    for payload in ({'order':order,'hidden':['featuredSection']}, {'order':list(reversed(order))}, {'order':order,'hidden':[]}):
        response=client.put(url+'/sections',auth=AUTH,params={'revision':doc['revision']},json=payload)
        assert response.status_code==200,response.text
        doc=response.json()
        assert doc['hero']['hidden_sections']==payload.get('hidden',['featuredSection'])


def test_public_snapshot_filters_malformed_stored_configuration(monkeypatch):
    from app import storefront_appearance as appearance
    monkeypatch.setattr(appearance,'read',lambda conn:{'published':{
        'desktop':'https://unexpected.example/image.webp',
        'mobile':'/media/'+'a'*32+'.webp',
        'button':{'label':'تسوق','enabled':'yes'},
        'sections':['storePromo',{},'storeBanners'],
        'hidden_sections':['featuredSection','unknown','featuredSection',{}],
        'palette':'unknown','reading_size':'unknown'}})
    assert appearance.public_snapshot(object())=={
        'hero_images':{'mobile':'/media/'+'a'*32+'.webp'},
        'hidden_sections':['featuredSection']}


def test_proof_publication_is_admin_managed(client):
    url='/api/admin/appearance'
    doc=client.get(url,auth=AUTH).json()
    params={'revision':doc['revision']}
    payload={'first':'توصيل أبها وخميس مشيط','second':'تجهيز حسب اختيارك'}
    assert client.put(url+'/proof',params=params,json=payload).status_code==401
    response=client.put(url+'/proof',params=params,json=payload,auth=AUTH)
    assert response.status_code==200,response.text
    draft=response.json()
    assert draft['hero']['proof']==payload
    assert 'proof' not in client.get('/api/catalog').json()['storefront']
    response=client.post(url+'/publish',params={'revision':draft['revision']},auth=AUTH)
    assert response.status_code==200,response.text
    assert client.get('/api/catalog').json()['storefront']['proof']==[payload['first'],payload['second']]
    cleared=client.put(url+'/proof',params={'revision':response.json()['revision']},json={'first':'','second':''},auth=AUTH)
    assert cleared.status_code==200,cleared.text
    response=client.post(url+'/publish',params={'revision':cleared.json()['revision']},auth=AUTH)
    assert response.status_code==200,response.text
    assert 'proof' not in client.get('/api/catalog').json()['storefront']


def test_owner_copy_publication_and_clear(client):
    url='/api/admin/appearance'
    doc=client.get(url,auth=AUTH).json()
    payload={'eyebrow':'حصاد هذا الأسبوع','headline':'خضار مقطّعة، جاهزة لطبخك',
             'subtitle':'اختر العبوة والتجهيز، ونحن نجهّزها.','tagline':'الطزاجة في كل تفصيلة','category_style':'text','footnote':'الصور توضيحية'}
    assert client.put(url+'/copy',params={'revision':doc['revision']},json=payload).status_code==401
    response=client.put(url+'/copy',params={'revision':doc['revision']},json=payload,auth=AUTH)
    assert response.status_code==200,response.text
    draft=response.json()
    assert draft['hero']['copy']==payload
    assert 'copy' not in client.get('/api/catalog').json()['storefront']
    response=client.post(url+'/publish',params={'revision':draft['revision']},auth=AUTH)
    assert response.status_code==200,response.text
    assert client.get('/api/catalog').json()['storefront']['copy']==payload
    cleared=client.put(url+'/copy',params={'revision':response.json()['revision']},
                       json={'eyebrow':'','headline':'','subtitle':'','tagline':'','category_style':'','footnote':''},auth=AUTH)
    assert cleared.status_code==200,cleared.text
    response=client.post(url+'/publish',params={'revision':cleared.json()['revision']},auth=AUTH)
    assert response.status_code==200,response.text
    assert 'copy' not in client.get('/api/catalog').json()['storefront']
