"""No live messages: all provider traffic uses httpx.MockTransport."""
import asyncio
import hashlib
import json
import pytest
import httpx

from app import main as m
from app import notifications as n
from test_checkout import client, AUTH, enable, order
from test_postgres_orders import pg_client, sqlite_client


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    for key,value in {'LEAFREEF_WHATSAPP_NOTIFY_ENABLED':'1','WHATSAPP_API_VERSION':'v99.0',
        'WHATSAPP_PHONE_NUMBER_ID':'12345678','WHATSAPP_OWNER_PHONE':'966500000000',
        'WHATSAPP_ORDER_TEMPLATE':'qa_order','WHATSAPP_TEMPLATE_LANGUAGE':'ar',
        'WHATSAPP_ACCESS_TOKEN':'SYNTHETIC_TOKEN_NOT_REAL_123456789',
        'PUBLIC_URL':'https://store.example.test'}.items():monkeypatch.setenv(key,value)


def create(c, key='notification-request-0001'):
    zones=c.get('/api/admin/data',auth=AUTH).json()['zones']
    zone=zones[0]['id'] if zones else enable(c,'whatsapp')
    payload=order(zone,'whatsapp');payload['request_key']=hashlib.sha256(key.encode()).hexdigest()[:32]
    r=c.post('/api/checkout',json=payload);assert r.status_code==200,r.text
    return r.json(),payload


def state(c):
    r=c.get('/api/admin/notifications/whatsapp',auth=AUTH);assert r.status_code==200
    return r.json()['items'][0]['state']


def run(handler, now=1000, limit=20):
    async def batch():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as provider:
            return await n.process(m.db,client=provider,now=now,limit=limit)
    return asyncio.run(batch())


def lifecycle(c):
    saved,payload=create(c)
    assert state(c)=='queued'
    assert c.post('/api/checkout',json=payload).json()['id']==saved['id']
    calls=[]
    def provider(request):
        body=json.loads(request.content);calls.append(body)
        assert request.url.host=='graph.facebook.com'
        assert request.headers['Authorization'].startswith('Bearer ')
        params=body['template']['components'][0]['parameters']
        assert [p['text'] for p in params]==[saved['id'],'23.00','https://store.example.test/admin']
        assert 'customer' not in request.content.decode() and 'phone' not in request.content.decode()
        return httpx.Response(200,json={'messages':[{'id':'wamid.synthetic'}]})
    assert run(provider)['processed']==1
    assert state(c)=='accepted'
    assert run(provider)['processed']==0 and len(calls)==1
    row=c.get('/api/admin/data',auth=AUTH).json()['orders'][0]
    assert row['payment_status']=='awaiting_confirmation' and row['fulfilment_status']=='new'
    with m.db() as conn:
        notes=[r['note'] for r in conn.execute('SELECT note FROM order_events WHERE event_type=?',(n.EVENT,))]
    assert all('SYNTHETIC_TOKEN' not in x and '9665' not in x and 'wamid.synthetic' not in x for x in notes)


def test_lifecycle_retry_and_no_payment_change(client):lifecycle(client)


def test_notification_postgres(pg_client):lifecycle(pg_client)


def test_concurrent_postgres_workers_claim_once(pg_client):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    create(pg_client);barrier=Barrier(2)
    def claim():
        barrier.wait(timeout=5)
        return n.claim(m.db,1000)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda _:claim(),range(2)))
    assert sum(result is not None for result in results)==1
    assert state(pg_client)=='sending'


def test_disabled_and_bad_configuration_preserve_orders(client,monkeypatch):
    monkeypatch.setenv('LEAFREEF_WHATSAPP_NOTIFY_ENABLED','0')
    create(client)
    assert client.get('/api/admin/notifications/whatsapp',auth=AUTH).json()['items']==[]
    assert run(lambda r:pytest.fail('disabled must not send'))=={'disabled':True,'processed':0}
    monkeypatch.setenv('LEAFREEF_WHATSAPP_NOTIFY_ENABLED','1')
    saved,_=create(client,'notification-request-0002')
    monkeypatch.setenv('WHATSAPP_ACCESS_TOKEN','')
    with pytest.raises(ValueError):run(lambda r:pytest.fail('bad config must not send'))
    assert state(client)=='queued'
    assert client.get('/api/admin/notifications/whatsapp').status_code==401
    assert not client.get('/api/admin/notifications/whatsapp',auth=AUTH).json()['configured']


@pytest.mark.parametrize('code,expected',[(429,'retry'),(401,'failed'),(500,'unknown'),(302,'unknown')])
def test_http_results(client,code,expected):
    create(client)
    run(lambda r:httpx.Response(code,json={'error':{'message':'SENSITIVE_PROVIDER_DIAGNOSTIC'}}))
    assert state(client)==expected
    assert 'SENSITIVE_PROVIDER_DIAGNOSTIC' not in client.get('/api/admin/orders/'+client.get('/api/admin/notifications/whatsapp',auth=AUTH).json()['items'][0]['id']+'/history',auth=AUTH).text


def test_bounded_retry_and_backoff(client):
    create(client);calls=[]
    def reject(r):calls.append(r);return httpx.Response(429)
    assert run(reject,1000)['processed']==1
    assert run(reject,1001)['processed']==0
    assert run(reject,1060)['processed']==1
    assert run(reject,1180)['processed']==1
    assert state(client)=='failed' and len(calls)==3


@pytest.mark.parametrize('error,expected',[(httpx.ConnectError,'retry'),(httpx.ReadTimeout,'unknown')])
def test_transport_results(client,error,expected):
    create(client)
    def broken(r):raise error('sensitive diagnostic',request=r)
    run(broken);assert state(client)==expected
    if expected=='unknown':assert run(broken,9999)['processed']==0


def test_crash_lease_prevents_duplicate_and_late_write(client):
    create(client)
    first=n.claim(m.db,1000);assert first
    assert n.claim(m.db,1001) is None
    assert n.claim(m.db,1121) is None
    assert state(client)=='unknown'
    n.finish(m.db,first,'accepted','provider_accepted',1122,'wamid.late')
    assert state(client)=='unknown'


def test_failed_checkout_does_not_enqueue(client):
    zone=enable(client,'whatsapp')
    bad=order(zone,'whatsapp',quantity=30)
    bad['items'][0]['id']='unknown'
    assert client.post('/api/checkout',json=bad).status_code==409
    assert client.get('/api/admin/notifications/whatsapp',auth=AUTH).json()['items']==[]


def test_queue_and_checkout_rollback_together(client,monkeypatch):
    zone=enable(client,'whatsapp');original=n.enqueue
    def failure(conn,oid):
        original(conn,oid)
        raise RuntimeError('synthetic commit failure')
    monkeypatch.setattr(n,'enqueue',failure)
    with pytest.raises(RuntimeError):client.post('/api/checkout',json=order(zone,'whatsapp'))
    with m.db() as conn:
        for table in ('orders','order_events','checkout_requests','stock_reservations'):
            assert conn.execute('SELECT COUNT(*) FROM '+table).fetchone()[0]==0


def test_closed_order_and_invalid_receipt(client):
    saved,_=create(client)
    with m.db() as conn:conn.execute("UPDATE orders SET fulfilment_status='canceled' WHERE id=?",(saved['id'],))
    assert run(lambda r:pytest.fail('canceled order must not send'))['processed']==0
    assert state(client)=='skipped'
    create(client,'notification-request-0003')
    run(lambda r:httpx.Response(200,json={'messages':[]}))
    assert state(client)=='unknown'
