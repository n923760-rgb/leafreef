"""Synthetic banner lifecycle, concurrency, safe images and PostgreSQL storage."""
from io import BytesIO
from PIL import Image
import pytest

from app import main as m
from test_product_admin_v4 import client, AUTH
from test_postgres_orders import pg_client, sqlite_client


def values(c, **changes):
    doc=c.get('/api/admin/banners',auth=AUTH).json()
    return {'revision':doc['revision'],'title':'عرض الأسبوع','text':'خضار مجهّزة',**changes}


def png():
    out=BytesIO();Image.new('RGB',(400,200),'green').save(out,'PNG');return out.getvalue()


def lifecycle(c):
    original=c.get('/api/admin/data',auth=AUTH).json()
    r=c.post('/api/admin/banners',auth=AUTH,json=values(c,enabled=True));assert r.status_code==200,r.text
    doc=r.json();item=doc['items'][0];bid=item['id']
    assert not item['enabled'] and c.get('/api/catalog').json()['banners']==[]
    assert c.put('/api/admin/banners/'+bid,auth=AUTH,json=values(c,enabled=True)).status_code==400
    r=c.post('/api/admin/banners/'+bid+'/image',params={'revision':doc['revision']},auth=AUTH,files={'image':('a.png',png(),'image/png')})
    assert r.status_code==200,r.text
    img=r.json()['items'][0]['image']
    assert c.get(img).headers['content-type']=='image/webp'
    old=values(c,enabled=True,fit='contain',position='top',sort=3,alt='صورة العرض')
    assert c.put('/api/admin/banners/'+bid,auth=AUTH,json=old).status_code==200
    assert c.put('/api/admin/banners/'+bid,auth=AUTH,json=old).status_code==409
    visible=c.get('/api/catalog').json()['banners'];assert len(visible)==1 and visible[0]['image']==img
    assert visible[0]['fit']=='contain' and visible[0]['position']=='top'
    assert c.put('/api/admin/banners/'+bid,auth=AUTH,json=values(c,enabled=False)).status_code==200
    assert c.get('/api/catalog').json()['banners']==[]
    after=c.get('/api/admin/data',auth=AUTH).json()
    for key in ('orders','products','categories','zones','transfer_accounts'):assert after[key]==original[key]
    for key,val in original['config'].items():assert after['config'][key]==val
    assert after['config'][m.banners.KEY]


def test_banner_lifecycle(client):
    lifecycle(client)


def test_banner_postgres(pg_client):
    lifecycle(pg_client)


def test_validation_and_limit(client):
    assert client.get('/api/admin/banners').status_code==401
    assert client.post('/api/admin/banners',json=values(client)).status_code==401
    assert client.post('/api/admin/banners',auth=AUTH,json=values(client,title='   ')).status_code==400
    for i in range(6):
        assert client.post('/api/admin/banners',auth=AUTH,json=values(client,title=str(i))).status_code==200
    assert client.post('/api/admin/banners',auth=AUTH,json=values(client)).status_code==409
    bid=client.get('/api/admin/banners',auth=AUTH).json()['items'][0]['id']
    assert client.put('/api/admin/banners/'+bid,auth=AUTH,json=values(client,fit='invalid')).status_code==422
    assert client.post('/api/admin/banners',auth=AUTH,headers={'Origin':'https://evil.test'},json=values(client)).status_code==403


@pytest.mark.parametrize('payload,mime,status',[(b'not an image','image/png',415),(b'<svg/>','image/svg+xml',415),(b'x'*(3*1024*1024+1),'image/png',413)])
def test_invalid_upload_keeps_state(client,payload,mime,status):
    doc=client.post('/api/admin/banners',auth=AUTH,json=values(client)).json();bid=doc['items'][0]['id']
    r=client.post('/api/admin/banners/'+bid+'/image',auth=AUTH,params={'revision':doc['revision']},files={'image':('bad',payload,mime)})
    assert r.status_code==status
    assert client.get('/api/admin/banners',auth=AUTH).json()==doc


def test_failed_transaction_removes_new_file(client,monkeypatch):
    doc=client.post('/api/admin/banners',auth=AUTH,json=values(client)).json();bid=doc['items'][0]['id']
    def fail(*args):raise RuntimeError('synthetic failure')
    monkeypatch.setattr(m.banners,'save',fail)
    with pytest.raises(RuntimeError):
        client.post('/api/admin/banners/'+bid+'/image',auth=AUTH,params={'revision':doc['revision']},files={'image':('a.png',png(),'image/png')})
    assert not list(m.MEDIA_PATH.glob('*.webp'))
    assert client.get('/api/admin/banners',auth=AUTH).json()==doc


def test_checkout_throttle_remains_active(client):
    # The test-fixture reset must never disable enforcement within a scenario.
    from fastapi import Request
    for _ in range(120):
        m.throttle(Request({'type':'http','client':('synthetic',1)}))
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as error:
        m.throttle(Request({'type':'http','client':('synthetic',1)}))
    assert error.value.status_code==429


def test_hidden_banner_survives_offline_archive(client,tmp_path):
    from scripts.data_archive import backup, restore
    import sqlite3
    import json
    doc=client.post('/api/admin/banners',auth=AUTH,json=values(client)).json();bid=doc['items'][0]['id']
    doc=client.post('/api/admin/banners/'+bid+'/image',auth=AUTH,params={'revision':doc['revision']},files={'image':('a.png',png(),'image/png')}).json()
    path=doc['items'][0]['image'].removeprefix('/')
    archive=tmp_path/'backup.zip';destination=tmp_path/'restored'
    backup(m.DB_PATH,m.MEDIA_PATH,archive)
    restore(archive,destination)
    assert (destination/path).read_bytes()==(m.MEDIA_PATH/path.split('/')[-1]).read_bytes()
    with sqlite3.connect(destination/'leafreef.db') as conn:
        saved=json.loads(conn.execute('SELECT value FROM config WHERE key=?',(m.banners.KEY,)).fetchone()[0])
    assert saved==[{key: value for key, value in item.items() if key != 'visibility_state'}
                   for item in doc['items']] and not saved[0]['enabled']


def test_schedule_boundaries_and_legacy_updates(client, monkeypatch):
    start, end = '2027-01-09T09:00', '2027-01-09T10:00'
    doc = client.post('/api/admin/banners', auth=AUTH, json=values(client)).json()
    bid = doc['items'][0]['id']
    path = '/api/admin/banners/' + bid
    client.post(path + '/image', params={'revision': doc['revision']}, auth=AUTH,
                files={'image': ('banner.png', png(), 'image/png')}).raise_for_status()
    client.put(path, auth=AUTH, json=values(client, enabled=True, starts_at=start, ends_at=end)).raise_for_status()

    legacy = client.put(path, auth=AUTH, json=values(client, enabled=True))
    legacy.raise_for_status()
    assert legacy.json()['items'][0]['starts_at'] == start
    assert legacy.json()['items'][0]['ends_at'] == end
    for now, state in [('2027-01-09T08:59', 'scheduled'), (start, 'visible'),
                       ('2027-01-09T09:59', 'visible'), (end, 'ended')]:
        monkeypatch.setattr(m.banners, 'current_riyadh_minute', lambda: now)
        response = client.get('/api/catalog')
        assert response.headers['cache-control'] == 'no-store'
        published = response.json()['banners']
        assert bool(published) is (state == 'visible')
        assert all('visibility_state' not in item for item in published)
        admin = client.get('/api/admin/banners', auth=AUTH).json()
        assert admin['items'][0]['visibility_state'] == state
        assert admin['revision'] == legacy.json()['revision']

    assert client.put(path, auth=AUTH, json=values(client, starts_at=end)).status_code == 400
    assert client.put(path, auth=AUTH, json=values(client, starts_at='2027-02-30T09:00')).status_code == 422
    client.put(path, auth=AUTH, json=values(client, enabled=True, starts_at=None, ends_at=None)).raise_for_status()
    assert len(client.get('/api/catalog').json()['banners']) == 1


def test_action_label_is_optional_and_preserved_for_legacy_editors(client):
    doc = client.post('/api/admin/banners', auth=AUTH, json=values(client)).json()
    path = '/api/admin/banners/' + doc['items'][0]['id']
    client.post(path + '/image', params={'revision': doc['revision']}, auth=AUTH,
                files={'image': ('banner.png', png(), 'image/png')}).raise_for_status()
    client.put(path, auth=AUTH, json=values(client, enabled=True, action_label='  تسوّق الآن  ')).raise_for_status()
    client.put(path, auth=AUTH, json=values(client, enabled=True)).raise_for_status()
    assert client.get('/api/catalog').json()['banners'][0]['action_label'] == 'تسوّق الآن'
    assert client.put(path, auth=AUTH, json=values(client, action_label='x' * 41)).status_code == 422
    client.put(path, auth=AUTH, json=values(client, enabled=True, action_label=None)).raise_for_status()
    assert client.get('/api/catalog').json()['banners'][0]['action_label'] is None


def test_banner_category_can_be_changed_or_cleared(client):
    doc = client.post('/api/admin/banners', auth=AUTH,
                      json=values(client, action_category_id='basics')).json()
    path = '/api/admin/banners/' + doc['items'][0]['id']
    assert client.put(path, auth=AUTH, json=values(client)).json()['items'][0]['action_category_id'] == 'basics'
    assert client.put(path, auth=AUTH, json=values(client, action_category_id='missing')).status_code == 400
    assert client.put(path, auth=AUTH,
                      json=values(client, action_category_id=None)).json()['items'][0]['action_category_id'] is None


def test_banner_duplicate_reuses_image_and_settings_without_schedule_or_publication(client):
    doc = client.post('/api/admin/banners', auth=AUTH, json=values(client)).json()
    path = '/api/admin/banners/' + doc['items'][0]['id']
    client.post(path + '/image', params={'revision': doc['revision']}, auth=AUTH,
                files={'image': ('banner.png', png(), 'image/png')}).raise_for_status()
    saved = client.put(path, auth=AUTH, json=values(
        client, title='ع' * 90, enabled=True, starts_at='2000-01-01T09:00',
        ends_at='2099-01-01T09:00', action_label='تسوّق', action_category_id='basics',
        sort=7, position='top', fit='contain')).json()
    params = {'revision': saved['revision']}
    duplicate_path = path + '/duplicate'
    assert client.post(duplicate_path, params=params).status_code == 401
    response = client.post(duplicate_path, params=params, auth=AUTH)
    response.raise_for_status()
    original, draft = response.json()['items']
    assert original == saved['items'][0]
    assert draft['id'] != original['id']
    assert len(draft['title']) == 90 and draft['title'].endswith(' (نسخة)')
    for field in ('image', 'text', 'alt', 'fit', 'position', 'sort', 'action_label', 'action_category_id'):
        assert draft[field] == original[field]
    assert draft['enabled'] is False and draft['visibility_state'] == 'hidden'
    assert 'starts_at' not in draft and 'ends_at' not in draft
    assert [item['id'] for item in client.get('/api/catalog').json()['banners']] == [original['id']]
    assert client.post(duplicate_path, params=params, auth=AUTH).status_code == 409
    for index in range(4):
        client.post('/api/admin/banners', json=values(client, title=str(index)), auth=AUTH).raise_for_status()
    latest = client.get('/api/admin/banners', auth=AUTH).json()['revision']
    assert client.post(duplicate_path, params={'revision': latest}, auth=AUTH).status_code == 409


def test_quick_visibility_preserves_the_saved_banner(client):
    doc = client.post('/api/admin/banners', auth=AUTH, json=values(client)).json()
    path = '/api/admin/banners/' + doc['items'][0]['id']
    visibility = path + '/visibility'
    payload = {'enabled': True, 'revision': doc['revision']}
    assert client.patch(visibility, json=payload).status_code == 401
    assert client.patch(visibility, auth=AUTH, json=payload).status_code == 400
    client.post(path + '/image', params={'revision': doc['revision']}, auth=AUTH,
                files={'image': ('banner.png', png(), 'image/png')}).raise_for_status()
    saved = client.put(path, auth=AUTH, json=values(client, enabled=True, ends_at='2099-01-01T09:00',
                                                   action_label='تسوّق', action_category_id='basics')).json()
    payload = {'enabled': False, 'revision': saved['revision']}
    hidden = client.patch(visibility, auth=AUTH, json=payload)
    hidden.raise_for_status()
    assert hidden.json()['items'][0] == {**saved['items'][0], 'enabled': False, 'visibility_state': 'hidden'}
    assert client.patch(visibility, auth=AUTH, json=payload).status_code == 409
    assert client.get('/api/catalog').json()['banners'] == []
    payload.update(enabled=True, revision=hidden.json()['revision'])
    assert client.patch(visibility, auth=AUTH, json=payload).json()['items'] == saved['items']
    assert len(client.get('/api/catalog').json()['banners']) == 1


def test_archive_frees_a_slot_and_restore_is_hidden(client, tmp_path):
    from scripts.data_archive import backup, restore

    doc = client.post('/api/admin/banners', auth=AUTH, json=values(client)).json()
    bid = doc['items'][0]['id']
    path = '/api/admin/banners/' + bid
    client.post(path + '/image', params={'revision': doc['revision']}, auth=AUTH,
                files={'image': ('banner.png', png(), 'image/png')}).raise_for_status()
    saved = client.put(path, auth=AUTH, json=values(client, enabled=True, ends_at='2099-01-01T09:00')).json()
    for index in range(5):
        client.post('/api/admin/banners', auth=AUTH, json=values(client, title=str(index))).raise_for_status()

    def archive_request(item_path, archived):
        current = client.get('/api/admin/banners', auth=AUTH).json()
        return client.patch(item_path+'/archive', auth=AUTH,
                            json={'revision': current['revision'], 'archived': archived})

    archived = archive_request(path, True)
    archived.raise_for_status()
    draft = archived.json()['items'][0]
    assert draft == {**saved['items'][0], 'archived': True, 'enabled': False, 'visibility_state': 'archived'}
    assert archived.json()['can_add'] is True
    assert client.get('/api/catalog').json()['banners'] == []
    assert client.put(path, auth=AUTH, json=values(client, enabled=True)).status_code == 409
    assert client.patch(path+'/visibility', auth=AUTH,
                        json={'revision': archived.json()['revision'], 'enabled': True}).status_code == 409

    new = client.post('/api/admin/banners', auth=AUTH, json=values(client, title='جديد')).json()
    assert len(new['items']) == 7 and new['can_add'] is False
    assert archive_request(path, False).status_code == 409
    archive = tmp_path/'archive.zip'
    destination = tmp_path/'restored'
    backup(m.DB_PATH, m.MEDIA_PATH, archive)
    restore(archive, destination)
    assert (destination/draft['image'].removeprefix('/')).is_file()

    archive_request('/api/admin/banners/'+new['items'][-1]['id'], True).raise_for_status()
    restored = archive_request(path, False)
    restored.raise_for_status()
    item = restored.json()['items'][0]
    assert item == {**draft, 'archived': False, 'visibility_state': 'hidden'}
    assert client.get('/api/catalog').json()['banners'] == []
