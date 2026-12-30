import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import time
from io import BytesIO
import httpx
from PIL import Image
import pytest
from scripts.check_preview import check_preview, validate_url


@pytest.mark.parametrize('url',['http://example.com','https://user:secret@example.com','https://example.com/path','https://example.com?key=x','https://example.com:bad','file:///tmp/db'])
def test_checker_rejects_unsafe_origins(url):
    with pytest.raises(ValueError):
        validate_url(url)


def test_checker_requires_auth_and_closed_preview_gate():
    def transport(path, authenticated=False):
        if path == '/api/health': return 200, {'ok':True,'service':'leafreef'}
        if path == '/api/admin/data': return (200,{'products':[{'id':'p'}], 'launch_gate_open':True}) if authenticated else (401,None)
        return 200, {'products':[{'id':'p'}], 'shop_active':True}
    checks=check_preview('http://127.0.0.1','owner','private',transport)
    failed={r['check'] for r in checks if not r['passed']}
    assert failed == {'preview_checkout_gate_closed','store_intake_closed'}
    assert validate_url('http://[::1]:8088/') == 'http://[::1]:8088'


def test_local_http_admin_store_media_and_restart(tmp_path):
    root=Path(__file__).parents[1]
    password=secrets.token_urlsafe(32)
    env={**os.environ,'ADMIN_USER':'preview-owner','ADMIN_PASSWORD':password,
         'LEAFREEF_DB':str(tmp_path/'data/leafreef.db'),'LEAFREEF_MEDIA':str(tmp_path/'data/media'),
         'PUBLIC_URL':'','MOYASAR_SECRET_KEY':'','LEAFREEF_ALLOW_CHECKOUT':'0','LEAFREEF_ALLOW_LIVE_PAYMENTS':'0'}
    pid=None
    def start():
        sock=socket.socket();sock.bind(('127.0.0.1',0));sock.listen()
        port=sock.getsockname()[1]
        process=subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app','--fd',str(sock.fileno())],cwd=root,env=env,pass_fds=(sock.fileno(),),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        sock.close()
        origin=f'http://127.0.0.1:{port}'
        try:
            for _ in range(100):
                try:
                    if httpx.get(origin+'/api/health',timeout=.3,trust_env=False).status_code==200:return process,origin
                except httpx.HTTPError:pass
                if process.poll() is not None:break
                time.sleep(.05)
            raise AssertionError('Local preview did not start')
        except BaseException:
            process.terminate();process.wait(timeout=5);raise
    try:
        pid,origin=start()
        auth=('preview-owner',password)
        assert all(r['passed'] for r in check_preview(origin,*auth))
        with httpx.Client(base_url=origin,auth=auth,trust_env=False,headers={'Origin': origin}) as c:
            cat=c.post('/api/admin/categories',json={'name':'قسم اختبار الربط','sort':90,'enabled':True})
            assert cat.status_code==200
            created=c.post('/api/admin/products',json={'name':'منتج اختبار الربط','cat':cat.json()['id'],'weight':150,'unit':'جم','enabled':False})
            assert created.status_code==200
            product_id=created.json()['id']
            assert c.put('/api/admin/products/'+product_id,json={'name':'منتج اختبار الربط','price_halalas':750,'description':'وصف تجريبي','enabled':True}).status_code==200
            png=BytesIO();Image.new('RGB',(16,16),'green').save(png,'PNG')
            image=c.post('/api/admin/products/'+product_id+'/image',files={'image':('test.png',png.getvalue(),'image/png')})
            assert image.status_code==200
            media=image.json()['image']
            assert c.get(media).status_code==200
            assert any(p['id']==product_id and p['price_halalas']==750 for p in c.get('/api/catalog').json()['products'])
            assert c.get('/api/catalog').json()['shop_active'] is False
            assert c.post('/api/checkout',json={'customer':'عميل اختبار','phone':'0500000000','zone_id':'none','address':'عنوان اختباري','method':'bank','request_key':'a'*32,'items':[{'id':product_id,'quantity':1}]}).status_code==409
        pid.terminate();pid.wait(timeout=5);pid=None
        pid,origin=start()
        with httpx.Client(base_url=origin,auth=auth,trust_env=False,headers={'Origin': origin}) as c:
            stored=next(p for p in c.get('/api/admin/data').json()['products'] if p['id']==product_id)
            assert stored['price_halalas']==750 and stored['description']=='وصف تجريبي'
            assert c.get(media).status_code==200
        assert all(r['passed'] for r in check_preview(origin,*auth))
    finally:
        if pid is not None:
            pid.terminate();pid.wait(timeout=5)


def test_checker_wrong_service_stops_before_sending_credentials():
    calls=[]
    def transport(path,authenticated=False):
        calls.append((path,authenticated))
        return 200, {'ok':True,'service':'another-project'}
    result=check_preview('http://127.0.0.1','owner','private',transport)
    assert result == [{'check':'service_health','passed':False}]
    assert calls == [('/api/health',False)]
