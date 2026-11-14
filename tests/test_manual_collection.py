"""Manual collection is an audited financial action independent of fulfilment."""
import pytest
from app import main as m
from test_checkout import client, AUTH, enable, order


def test_manual_collection_lifecycle(client):
    zone=enable(client)
    assert client.put('/api/admin/products/BAS-ONI-150',auth=AUTH,json={
        'options':{'revision':0,'stock':8,'variants':[],'modifiers':[]}}).status_code==200
    for method in ('bank','whatsapp'):
        for delivered in (False,True):
            placed=client.post('/api/checkout',json=order(zone,method)).json()
            oid=placed['id'];url=f'/api/admin/orders/{oid}/confirm-collection'
            if delivered:
                assert client.post(f'/api/admin/orders/{oid}/complete-manual',auth=AUTH).status_code==200
            with m.db() as conn:
                before=dict(conn.execute('SELECT * FROM orders WHERE id=?',(oid,)).fetchone())
                stock=conn.execute('SELECT options_json FROM products WHERE id=?',('BAS-ONI-150',)).fetchone()[0]
                reservation=dict(conn.execute('SELECT * FROM stock_reservations WHERE order_id=?',(oid,)).fetchone())
            note='تحقق من وصول كامل المبلغ إلى الحساب' if method=='bank' else 'استلام كامل المبلغ نقدًا من العميل'
            first=client.post(url,auth=AUTH,json={'note':'  '+note+'  '})
            assert first.status_code==200,first.text
            assert first.json()['already_confirmed'] is False
            # Lost response/repeated click must preserve the original confirmation.
            retry=client.post(url,auth=AUTH,json={'note':'ملاحظة مختلفة في محاولة مكررة'})
            assert retry.status_code==200
            assert retry.json()['already_confirmed'] is True
            with m.db() as conn:
                after=dict(conn.execute('SELECT * FROM orders WHERE id=?',(oid,)).fetchone())
                assert after=={**before,'payment_status':'paid'}
                assert conn.execute('SELECT options_json FROM products WHERE id=?',('BAS-ONI-150',)).fetchone()[0]==stock
                assert dict(conn.execute('SELECT * FROM stock_reservations WHERE order_id=?',(oid,)).fetchone())==reservation
            events=client.get(f'/api/admin/orders/{oid}/history',auth=AUTH).json()['events']
            confirmations=[e for e in events if e['event_type'] in ('bank_transfer_verified','manual_collection_verified')]
            assert len(confirmations)==1
            assert confirmations[0]['note']==note
            public=client.get(f'/api/orders/{oid}?token={placed["token"]}').json()
            assert public['status']=='paid'
            assert public['fulfilment']==('delivered' if delivered else 'new')


def test_manual_collection_rejects_wrong_state_and_missing_confirmation(client):
    zone=enable(client)
    oid=client.post('/api/checkout',json=order(zone)).json()['id']
    url=f'/api/admin/orders/{oid}/confirm-collection'
    body={'note':'تم التحقق من استلام كامل المبلغ'}
    assert client.post(url,json=body).status_code==401
    assert client.post(url,auth=AUTH,json=body,headers={'Origin':'https://other.example.test'}).status_code==403
    for payload in ({},{'note':'    '},{'note':'قصير'[:3]},{'note':'x'*251}):
        assert client.post(url,auth=AUTH,json=payload).status_code==422
    assert client.post('/api/admin/orders/absent/confirm-collection',auth=AUTH,json=body).status_code==404
    for method,state,fulfilment in (
        ('bank','awaiting_transfer','canceled'),('whatsapp','awaiting_confirmation','canceled'),
        ('bank','refunded','delivered'),('bank','test_paid','new'),
        ('bank','awaiting_confirmation','new'),('whatsapp','awaiting_transfer','new'),
        ('moyasar','awaiting_payment','new'),('moyasar','paid','delivered'),
    ):
        with m.db() as conn:
            conn.execute('UPDATE orders SET method=?,payment_status=?,fulfilment_status=? WHERE id=?',(method,state,fulfilment,oid))
        assert client.post(url,auth=AUTH,json=body).status_code==409
        with m.db() as conn:
            assert conn.execute('SELECT payment_status FROM orders WHERE id=?',(oid,)).fetchone()[0]==state
    events=client.get(f'/api/admin/orders/{oid}/history',auth=AUTH).json()['events']
    assert [e['event_type'] for e in events]==['order_created']
