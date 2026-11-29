"""Login throttling and trusted-proxy identity, using synthetic local requests."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import pytest
from fastapi import HTTPException, Request
from fastapi.testclient import TestClient
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware
from app import main as m
from app.admin_security import AdminLoginLimiter, validate_forwarded_allow_ips
from test_checkout import client, AUTH


def test_missing_malformed_and_wrong_credentials_share_one_failure_budget(client,monkeypatch):
    now=[100.0]
    monkeypatch.setattr(m,'admin_login_limiter',AdminLoginLimiter(clock=lambda:now[0]))
    attempts=[{}, {'headers':{'Authorization':'Basic %%%'}},
              {'headers':{'Authorization':'Bearer anything'}},
              {'auth':('different-user','incorrect')}, {'auth':(AUTH[0],'incorrect')}]
    for args in attempts:
        response=client.get('/api/admin/data',**args)
        assert response.status_code==401
        assert response.headers['www-authenticate'].startswith('Basic')
    blocked=client.get('/admin',auth=AUTH)
    assert blocked.status_code==429
    assert blocked.headers['retry-after']=='60'
    assert blocked.headers['cache-control']=='no-store'
    assert 'incorrect' not in blocked.text
    assert client.get('/api/catalog').status_code==200
    now[0]+=59.25
    assert client.get('/api/admin/data',auth=AUTH).headers['retry-after']=='1'
    now[0]+=.75
    assert client.get('/api/admin/data',auth=AUTH).status_code==200


def test_valid_requests_do_not_spend_or_reset_the_failure_budget(client):
    for _ in range(20):assert client.get('/api/admin/data',auth=AUTH).status_code==200
    for _ in range(4):assert client.get('/admin',auth=('wrong','wrong')).status_code==401
    assert client.get('/admin',auth=AUTH).status_code==200
    assert client.get('/api/admin/data',auth=('another','wrong')).status_code==401
    assert client.get('/admin',auth=AUTH).status_code==429


def test_untrusted_forwarding_headers_cannot_change_the_source_budget(client):
    wrapped=ProxyHeadersMiddleware(m.app,trusted_hosts='127.0.0.1')
    with TestClient(wrapped,client=('198.51.100.10',5000)) as attacker:
        for i in range(5):
            assert attacker.get('/admin',headers={'X-Forwarded-For':f'203.0.113.{i+1}',
                                                  'X-Real-IP':f'203.0.113.{i+20}'}).status_code==401
        assert attacker.get('/api/admin/data',headers={'X-Forwarded-For':'203.0.113.99'}).status_code==429
    with TestClient(wrapped,client=('198.51.100.11',5000)) as other:
        assert other.get('/admin',auth=AUTH).status_code==200


def test_trusted_proxy_separates_real_clients_and_does_not_trust_an_untrusted_hop(client):
    wrapped=ProxyHeadersMiddleware(m.app,trusted_hosts='127.0.0.1')
    with TestClient(wrapped,client=('127.0.0.1',5000)) as proxy:
        for _ in range(5):
            assert proxy.get('/admin',headers={'X-Forwarded-For':'198.51.100.1'}).status_code==401
        assert proxy.get('/admin',auth=AUTH,headers={'X-Forwarded-For':'198.51.100.1'}).status_code==429
        assert proxy.get('/admin',auth=AUTH,headers={'X-Forwarded-For':'198.51.100.2'}).status_code==200
        # A client-supplied leftmost address cannot bypass a proxy-appended peer.
        assert proxy.get('/admin',headers={'X-Forwarded-For':'203.0.113.9, 198.51.100.1'}).status_code==429


def test_simultaneous_failures_cannot_exceed_the_budget(client):
    barrier=Barrier(12)
    def send(_):
        api=TestClient(m.app, headers={'Origin': 'http://testserver'})
        try:
            barrier.wait(timeout=10)
            return api.get('/api/admin/data',auth=('wrong','wrong')).status_code
        finally:api.close()
    with ThreadPoolExecutor(max_workers=12) as pool:
        codes=list(pool.map(send,range(12)))
    assert codes.count(401)==5
    assert codes.count(429)==7


def test_limiter_capacity_is_bounded_without_eviction_or_credential_storage():
    now=[0.0];limiter=AdminLoginLimiter(capacity=2,clock=lambda:now[0])
    assert limiter.attempt('first',False)==0
    assert limiter.attempt('second',False)==0
    assert limiter.attempt('third',False)==60
    assert limiter.attempt('third',True)==60
    assert len(limiter._failures)==2
    assert all(isinstance(key,bytes) and len(key)==32 for key in limiter._failures)
    for _ in range(4):assert limiter.attempt('first',False)==0
    assert limiter.attempt('first',True)==60
    now[0]=60
    assert limiter.attempt('third',True)==0
    assert not limiter._failures


def test_missing_connection_identity_is_throttled(monkeypatch):
    request=Request({'type':'http','headers':[],'client':None})
    for _ in range(5):
        with pytest.raises(HTTPException) as failure:asyncio.run(m.auth(request))
        assert failure.value.status_code==401
    with pytest.raises(HTTPException) as failure:asyncio.run(m.auth(request))
    assert failure.value.status_code==429


@pytest.mark.parametrize('value',['127.0.0.1','127.0.0.1, ::1','','172.22.0.2'])
def test_exact_proxy_ips_are_accepted(value):
    validate_forwarded_allow_ips(value)


@pytest.mark.parametrize('value',['*','0.0.0.0/0','127.0.0.0/8','proxy','127.0.0.1,','127.0.0.1,*'])
def test_unsafe_proxy_trust_is_rejected_at_startup(value,client,monkeypatch):
    monkeypatch.setenv('FORWARDED_ALLOW_IPS',value)
    with pytest.raises(RuntimeError,match='exact trusted proxy IP'):
        with TestClient(m.app, headers={'Origin': 'http://testserver'}):pass


def test_uvicorn_consumes_the_configured_proxy_environment(monkeypatch):
    from uvicorn import Config
    monkeypatch.setenv('FORWARDED_ALLOW_IPS','172.22.0.2')
    config=Config(m.app,proxy_headers=True,workers=1)
    assert config.forwarded_allow_ips=='172.22.0.2'
    assert config.workers==1


def test_actual_uvicorn_runtime_throttles_one_forwarded_client_without_locking_another(tmp_path):
    import os
    import secrets
    import socket
    import subprocess
    import sys
    import time
    import httpx
    with socket.socket() as probe:
        probe.bind(('127.0.0.1',0))
        port=probe.getsockname()[1]
    password=secrets.token_hex(24)
    env={**os.environ,'ADMIN_USER':'runtime-qa','ADMIN_PASSWORD':password,
         'LEAFREEF_DB':str(tmp_path/'synthetic.db'),'LEAFREEF_DB_BACKEND':'sqlite',
         'LEAFREEF_DATABASE_URL':'','LEAFREEF_MEDIA':str(tmp_path/'media'),
         'PUBLIC_URL':f'http://localhost:{port}','MOYASAR_SECRET_KEY':'',
         'LEAFREEF_ALLOW_CHECKOUT':'0','LEAFREEF_ALLOW_LIVE_PAYMENTS':'0',
         'FORWARDED_ALLOW_IPS':'127.0.0.1'}
    server=subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app','--host','127.0.0.1',
                             '--port',str(port),'--proxy-headers','--workers','1'],
                            env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        with httpx.Client(base_url=f'http://127.0.0.1:{port}',trust_env=False,timeout=5) as api:
            for _ in range(100):
                try:
                    if api.get('/api/health').status_code==200:break
                except httpx.RequestError:pass
                assert server.poll() is None,'Synthetic runtime stopped'
                time.sleep(.1)
            else:raise AssertionError('Synthetic runtime did not become ready')
            first={'X-Forwarded-For':'198.51.100.1'}
            auth=('runtime-qa',password)
            assert api.get('/api/admin/data',auth=auth,headers=first).status_code==200
            for _ in range(5):assert api.get('/admin',headers=first).status_code==401
            blocked=api.get('/admin',auth=auth,headers=first)
            assert blocked.status_code==429 and 1<=int(blocked.headers['retry-after'])<=60
            assert api.get('/admin',auth=auth,headers={'X-Forwarded-For':'198.51.100.2'}).status_code==200
            assert api.get('/admin',headers={'X-Forwarded-For':'203.0.113.1, 198.51.100.1'}).status_code==429
            assert api.get('/api/catalog').json()['shop_active'] is False
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill();server.wait(timeout=10)
