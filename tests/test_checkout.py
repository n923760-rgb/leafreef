"""Checkout and payment-state regressions. No real payments or network calls."""
import os
import pytest
from fastapi.testclient import TestClient

os.environ.setdefault('ADMIN_PASSWORD', 'TEST_STRONG_PASSWORD_32_CHARACTERS')
os.environ.setdefault('PUBLIC_URL', 'https://store.example.test')
os.environ.setdefault('MOYASAR_SECRET_KEY', 'sk_test_NOT_REAL_DO_NOT_USE')
from app import main as m
from app import delivery as delivery_model

AUTH=('leafreef-admin','TEST_STRONG_PASSWORD_32_CHARACTERS')

@pytest.fixture()
def client(tmp_path,monkeypatch):
    monkeypatch.setattr(m, 'DB_PATH', tmp_path/'leafreef.db')
    monkeypatch.setattr(m, 'MEDIA_PATH', tmp_path/'media')
    monkeypatch.setattr(m, 'ADMIN_PASS', 'TEST_STRONG_PASSWORD_32_CHARACTERS')
    monkeypatch.setattr(m, 'PUBLIC_URL', 'https://store.example.test')
    monkeypatch.setattr(m, 'PAYMENT_KEY', 'sk_test_NOT_REAL_DO_NOT_USE')
    monkeypatch.setattr(m, 'ALLOW_CHECKOUT', True)
    with TestClient(m.app, headers={'Origin': 'http://testserver'}) as c:
        yield c


def enable(client, method='bank'):
    # Complete launch content: the shop-opening gate requires a described,
    # pictured saleable product plus saved policies.
    assert client.put('/api/admin/products/BAS-ONI-150', auth=AUTH,json={'enabled':True,'price_halalas':550,'description':'بصل مقطع جاهز للطبخ'}).status_code==200
    # Districts belong to a registered, enabled city (hardening).
    city=client.post('/api/admin/cities',auth=AUTH,json={'city':'أبها','fee_halalas':1000,'enabled':True})
    assert city.status_code==200
    zone=client.post('/api/admin/zones',auth=AUTH,json={'city':'أبها','district':'المنسك','fee_halalas':1200,'enabled':True})
    assert zone.status_code==200
    cfg={'shop_active':True,'whatsapp':'966500000000','whatsapp_active':True,'bank_active':True,'bank_name':'تجريبي','bank_iban':'SA0380000000608010167519','bank_owner':'Leaf reef','moyasar_active':method=='moyasar','minimum_halalas':0,'storefront_delivery_policy':'التوصيل في الموعد المختار','storefront_returns_policy':'الاسترجاع خلال يوم من الاستلام','storefront_privacy_policy':'خصوصية بيانات العميل محفوظة','storefront_terms':'شروط الشراء المعتمدة'}
    assert client.put('/api/admin/config',auth=AUTH,json=cfg).status_code==200
    return zone.json()['id']


def delivery_slot():
    # First bookable slot under the conservative default schedule, so
    # fixtures stay valid whenever the suite runs.
    slot=delivery_model.first_available_slot(delivery_model.DEFAULT_SETTINGS)
    assert slot, 'default schedule must always offer a slot within 7 days'
    return {'delivery_date':slot[0],'delivery_window_start':slot[1],
            'delivery_window_end':slot[2]}


def order(zone,method='bank',quantity=2):
    import uuid
    return {'customer':'اختبار عميل','phone':'0500000000','zone_id':zone,'address':'شارع تجريبي قرب المعلم','notes':'اختبار فقط','method':method,'request_key':uuid.uuid4().hex,'items':[{'id':'BAS-ONI-150','quantity':quantity}],**delivery_slot()}


def test_new_store_is_off_and_admin_needs_auth(client):
    res=client.get('/api/catalog').json()
    assert res['shop_active'] is False
    assert res['products']==[]
    assert all(not p['enabled'] for p in res['products'])
    assert client.get('/api/admin/data').status_code==401
    assert client.post('/api/checkout',json=order('absent')).status_code==409


def test_shipping_server_calculation_bank_verification(client):
    zone=enable(client)
    res=client.post('/api/checkout',json=order(zone))
    assert res.status_code==200,res.text
    d=res.json()
    assert d['total']==2300 # two onions (2*550) + delivery (1200)
    status=client.get(f"/api/orders/{d['id']}?token={d['token']}")
    assert status.json()['status']=='awaiting_transfer'
    assert client.get(f"/api/orders/{d['id']}?token=wrong").status_code==404
    assert client.put(f"/api/admin/orders/{d['id']}",auth=AUTH,json={'fulfilment':'delivered','verify_bank_transfer':False}).status_code==409
    ok=client.put(f"/api/admin/orders/{d['id']}",auth=AUTH,json={'fulfilment':'accepted','verify_bank_transfer':True})
    assert ok.status_code==200
    assert client.get(f"/api/orders/{d['id']}?token={d['token']}").json()['status']=='paid'


def test_invalid_products_and_input(client):
    zone=enable(client)
    assert client.post('/api/checkout',json=order('unknown')).status_code==400
    bad=order(zone);bad['items'][0]['id']='CUT-ZUC-500'
    assert client.post('/api/checkout',json=bad).status_code==409
    dupe=order(zone);dupe['items'].append(dupe['items'][0])
    assert client.post('/api/checkout',json=dupe).status_code==400
    badphone=order(zone);badphone['phone']='12345'
    assert client.post('/api/checkout',json=badphone).status_code==422
    assert client.put('/api/admin/products/CUT-CAR-500',auth=AUTH,json={'enabled':True,'price_halalas':0}).status_code==400


def test_moyasar_not_credited_until_verified(client,monkeypatch):
    zone=enable(client,'moyasar')
    state={'paid':False,'invoice_id':'test_invoice_uuid'}
    async def fake_moyasar(method,path,data=None):
        if method=='POST':
            assert path=='/invoices'
            assert data['amount']==1750 # 550 + 1200
            assert data['currency']=='SAR'
            return {'id':state['invoice_id'],'url':'https://checkout.moyasar.com/invoices/sample'}
        assert method=='GET' and path=='/invoices/'+state['invoice_id']
        return {'id':state['invoice_id'],'amount':1750,'currency':'SAR','status':'paid' if state['paid'] else 'initiated'}
    monkeypatch.setattr(m,'moyasar_call',fake_moyasar)
    r=client.post('/api/checkout',json=order(zone,'moyasar',1));assert r.status_code==200,r.text
    response=r.json();oid=response['id'];tok=response['token']
    assert response['payment_url'].startswith('https://checkout.moyasar.com')
    assert client.get(f'/api/orders/{oid}?token={tok}').json()['status']=='awaiting_payment'
    state['paid']=True
    assert client.get(f'/api/orders/{oid}?token={tok}').json()['status']=='test_paid'


def test_invoice_amount_mismatch_never_marks_paid(client,monkeypatch):
    zone=enable(client,'moyasar')
    async def fake(method,path,data=None):
        if method=='POST':return {'id':'inv_x','url':'https://checkout.moyasar.com/invoices/sample'}
        return {'id':'inv_x','amount':1,'currency':'SAR','status':'paid'}
    monkeypatch.setattr(m,'moyasar_call',fake)
    response=client.post('/api/checkout',json=order(zone,'moyasar',1)).json()
    assert client.get(f"/api/orders/{response['id']}?token={response['token']}").json()['status']=='awaiting_payment'


def test_admin_can_add_disabled_product_without_exposing_before_launch(client):
    res=client.post('/api/admin/products',auth=AUTH,json={
        'name':'فلفل رومي شرائح','cat':'cut','weight':500,'unit':'جم','price_halalas':800,'emoji':'🫑','enabled':False})
    assert res.status_code==200
    assert all(x['id']!=res.json()['id'] for x in client.get('/api/catalog').json()['products'])
    p=next(x for x in client.get('/api/admin/data',auth=AUTH).json()['products'] if x['id']==res.json()['id'])
    assert p['name']=='فلفل رومي شرائح' and p['enabled']==0
    assert client.post('/api/admin/products',auth=AUTH,json={'name':'منتج','cat':'invalid','weight':100,'price_halalas':100}).status_code==400


def test_status_page_does_not_cache_or_forward_order_token(client):
    response = client.get('/status?ref=demo&token=private')
    assert response.headers['cache-control'] == 'no-store'
    assert response.headers['referrer-policy'] == 'no-referrer'


def test_checkout_rejects_whitespace_identity(client):
    zone = enable(client)
    for field in ('customer',):
        body = order(zone)
        body[field] = '          '
        assert client.post('/api/checkout', json=body).status_code == 422
    with m.db() as conn:
        assert conn.execute('SELECT COUNT(*) FROM orders').fetchone()[0] == 0


def test_custom_categories_and_duplicate_drafts(client):
    category={'name':'تجهيزات أسبوعية','sort':9,'enabled':False}
    assert client.post('/api/admin/categories',json=category).status_code==401
    res=client.post('/api/admin/categories',auth=AUTH,json=category)
    assert res.status_code==200
    cid=res.json()['id']
    assert client.post('/api/admin/categories',auth=AUTH,json=category).status_code==409
    assert cid not in [c['id'] for c in client.get('/api/catalog').json()['categories']]
    pid=client.post('/api/admin/products',auth=AUTH,json={'name':'منتج جديد','cat':cid,'weight':250,'price_halalas':750,'description':'وصف المنتج'}).json()['id']
    assert client.put('/api/admin/categories/'+cid,auth=AUTH,json={**category,'enabled':True}).status_code==200
    assert len(client.get('/api/catalog').json()['categories'])==9
    copy=client.post('/api/admin/products/'+pid+'/duplicate',auth=AUTH).json()['id']
    p=next(p for p in client.get('/api/admin/data',auth=AUTH).json()['products'] if p['id']==copy)
    assert p['enabled']==0 and p['price_approved']==0 and p['description']=='وصف المنتج'
    assert p['options']['stock'] is None and p['options']['variants']==[]
    assert client.post('/api/admin/products/'+pid+'/duplicate').status_code==401
    assert client.put('/api/admin/products/'+copy,auth=AUTH,json={'enabled':True}).status_code==400
    assert client.put('/api/admin/products/'+copy,auth=AUTH,json={'enabled':True,'price_halalas':800}).status_code==200
    assert client.post('/api/admin/categories',auth=AUTH,json={**category,'name':'  '}).status_code==422
    assert client.put('/api/admin/products/'+pid,auth=AUTH,json={'name':'  '}).status_code==400


def test_private_preview_persists_catalog_and_keeps_checkout_locked(client,monkeypatch):
    monkeypatch.setattr(m,'ALLOW_CHECKOUT',False)
    cid=client.post('/api/admin/categories',auth=AUTH,json={'name':'قسم التجربة','sort':10,'enabled':True}).json()['id']
    pid=client.post('/api/admin/products',auth=AUTH,json={'name':'منتج التجربة','cat':cid,'weight':150,'price_halalas':900,'description':'وصف محفوظ','enabled':False}).json()['id']
    assert client.put('/api/admin/products/'+pid,auth=AUTH,json={'description':'تعديل محفوظ','price_halalas':950}).status_code==200
    m.start_db()
    products=client.get('/api/admin/data',auth=AUTH).json()['products']
    p=next(p for p in products if p['id']==pid)
    assert p['description']=='تعديل محفوظ' and p['price_halalas']==950 and p['cat']==cid
    assert client.get('/api/catalog').json()['shop_active'] is False
    assert client.post('/api/checkout',json=order('absent')).status_code==409
    config={'shop_active':True,'whatsapp_active':False,'bank_active':False,'moyasar_active':False,'minimum_halalas':0}
    assert client.put('/api/admin/config',auth=AUTH,json=config).status_code==409


def test_multiple_transfer_destinations_snapshot_and_disabled_rejection(client):
    zone=enable(client)
    account={'kind':'wallet','name':'محفظة تجريبية','owner':'المنشأة','reference':'0500000000','enabled':True}
    assert client.post('/api/admin/transfer-accounts',json=account).status_code==401
    aid=client.post('/api/admin/transfer-accounts',auth=AUTH,json=account).json()['id']
    catalog=client.get('/api/catalog').json()
    assert len(catalog['transfer_accounts'])==2
    # A stale client may not silently choose the first of multiple destinations.
    assert client.post('/api/checkout',json=order(zone)).status_code==409
    body={**order(zone),'transfer_account_id':aid}
    result=client.post('/api/checkout',json=body)
    assert result.status_code==200,result.text
    d=result.json()
    assert d['payment_status']=='awaiting_transfer'
    changed={**account,'reference':'0511111111','enabled':False}
    assert client.put('/api/admin/transfer-accounts/'+aid,auth=AUTH,json=changed).status_code==200
    snapshot=client.get('/api/orders/'+d['id']+'?token='+d['token']).json()['transfer_account']
    assert snapshot['reference']=='0500000000'
    # A fresh attempt (new request_key) may not use the disabled destination;
    # replaying the original attempt would return the saved order instead.
    assert client.post('/api/checkout',json={**body,'request_key':'d'*32}).status_code==409
    assert not any(a['id']==aid for a in client.get('/api/catalog').json()['transfer_accounts'])
    m.start_db()
    assert client.get('/api/orders/'+d['id']+'?token='+d['token']).json()['transfer_account']==snapshot


def test_transfer_account_validation_and_wallet_only_setup(client):
    account={'kind':'bank','name':'بنك','owner':'منشأة','reference':'invalid','enabled':False}
    assert client.post('/api/admin/transfer-accounts',auth=AUTH,json=account).status_code==422
    assert client.post('/api/admin/transfer-accounts',auth=AUTH,json={**account,'kind':'wallet','reference':'https://example.test'}).status_code==422
    wallet={**account,'kind':'wallet','reference':'0500000000','enabled':True}
    aid=client.post('/api/admin/transfer-accounts',auth=AUTH,json=wallet).json()['id']
    # Wallet-only setup check; content gate is covered elsewhere, so the
    # owner override (audited) opens the shop for this fixture.
    cfg={'shop_active':True,'whatsapp_active':False,'bank_active':True,'bank_iban':'','moyasar_active':False,'minimum_halalas':0,'launch_override_reason':'اختبار إعداد المحفظة فقط'}
    assert client.put('/api/admin/config',auth=AUTH,json=cfg).status_code==200
    assert client.get('/api/catalog').json()['bank_active'] is True
    assert client.get('/api/catalog').json()['transfer_accounts'][0]['id']==aid
    assert client.put('/api/admin/config',auth=AUTH,json={**cfg,'shop_active':False}).status_code==200
    assert client.get('/api/catalog').json()['transfer_accounts']==[]


def test_unified_transfer_form_detects_reference_and_can_change_it(client):
    body={'name':'حساب موحد','owner':'المستفيد','reference':'sa0380000000608010167519','enabled':False}
    aid=client.post('/api/admin/transfer-accounts',auth=AUTH,json=body).json()['id']
    account=next(a for a in client.get('/api/admin/data',auth=AUTH).json()['transfer_accounts'] if a['id']==aid)
    assert account['kind']=='bank' and account['reference']=='SA0380000000608010167519'
    assert client.put('/api/admin/transfer-accounts/'+aid,auth=AUTH,json={**body,'reference':'0500000000'}).status_code==200
    account=next(a for a in client.get('/api/admin/data',auth=AUTH).json()['transfer_accounts'] if a['id']==aid)
    assert account['kind']=='wallet'
    assert client.post('/api/admin/transfer-accounts',auth=AUTH,json={**body,'reference':'invalid'}).status_code==422


def test_legacy_bank_moves_to_single_account_list_once(client):
    enable(client)
    data=client.get('/api/admin/data',auth=AUTH).json()
    assert len(data['transfer_accounts'])==1
    assert data['transfer_accounts'][0]['id']=='legacy'
    assert data['config']['bank_iban']==''
    m.start_db();m.start_db()
    assert len(client.get('/api/admin/data',auth=AUTH).json()['transfer_accounts'])==1
    a=data['transfer_accounts'][0]
    assert client.put('/api/admin/transfer-accounts/legacy',auth=AUTH,json={**a,'enabled':False}).status_code==200
    m.start_db()
    assert client.get('/api/catalog').json()['transfer_accounts']==[]


def test_bulk_product_operations_are_atomic_and_preserve_prices(client):
    enable(client)
    pid='BAS-ONI-150'
    before=next(p for p in client.get('/api/admin/data',auth=AUTH).json()['products'] if p['id']==pid)
    body={'ids':[pid],'action':'disable'}
    assert client.put('/api/admin/products/bulk',json=body).status_code==401
    assert client.put('/api/admin/products/bulk',auth=AUTH,json={**body,'ids':[pid,'missing']}).status_code==409
    assert next(p for p in client.get('/api/admin/data',auth=AUTH).json()['products'] if p['id']==pid)['enabled']==1
    assert client.put('/api/admin/products/bulk',auth=AUTH,json={**body,'ids':[pid,pid]}).status_code==400
    assert client.put('/api/admin/products/bulk',auth=AUTH,json={**body,'action':'move','category_id':'missing'}).status_code==400
    assert client.put('/api/admin/products/bulk',auth=AUTH,json=body).json()['updated']==1
    cats=client.get('/api/admin/data',auth=AUTH).json()['categories']
    target=next(c['id'] for c in cats if c['id']!=before['cat'])
    assert client.put('/api/admin/products/bulk',auth=AUTH,json={**body,'action':'move','category_id':target}).status_code==200
    after=next(p for p in client.get('/api/admin/data',auth=AUTH).json()['products'] if p['id']==pid)
    assert after['cat']==target and after['enabled']==0
    assert after['price_halalas']==before['price_halalas'] and after['options']==before['options']
    assert client.put('/api/admin/products/bulk',auth=AUTH,json={**body,'action':'enable'}).status_code==422
    assert client.put('/api/admin/products/bulk',auth=AUTH,json={**body,'ids':[]}).status_code==422
    assert client.put('/api/admin/products/bulk',auth=AUTH,json={**body,'ids':['x']*51}).status_code==422


def test_checkout_retry_returns_same_order_without_second_reservation(client):
    from concurrent.futures import ThreadPoolExecutor
    zone=enable(client)
    pid='BAS-ONI-150'
    assert client.put('/api/admin/products/'+pid,auth=AUTH,json={'options':{'revision':0,'stock':2,'variants':[],'modifiers':[]}}).status_code==200
    body={**order(zone,quantity=1),'request_key':'a'*32}
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses=list(pool.map(lambda _:client.post('/api/checkout',json=body),range(2)))
    assert all(r.status_code==200 for r in responses)
    assert responses[0].json()['id']==responses[1].json()['id']
    assert responses[0].json()['token']==responses[1].json()['token']
    data=client.get('/api/admin/data',auth=AUTH).json()
    assert len(data['orders'])==1
    assert next(p for p in data['products'] if p['id']==pid)['options']['stock']==1
    assert client.post('/api/checkout',json={**body,'quantity':3,'notes':'تغيير'}).status_code==409
    m.start_db()
    assert client.post('/api/checkout',json=body).json()['id']==responses[0].json()['id']


def test_uncertain_invoice_retry_never_calls_provider_twice(client,monkeypatch):
    from fastapi import HTTPException
    zone=enable(client,method='moyasar');calls=[]
    async def failed(*args,**kwargs):
        calls.append(True)
        raise HTTPException(502,'تعذر الاتصال')
    monkeypatch.setattr(m,'moyasar_call',failed)
    body={**order(zone,method='moyasar'),'request_key':'b'*32}
    assert client.post('/api/checkout',json=body).status_code==502
    assert client.post('/api/checkout',json=body).status_code==409
    assert len(calls)==1
    assert len(client.get('/api/admin/data',auth=AUTH).json()['orders'])==1


def test_review_deadline_is_optional_and_saved_per_order(client):
    zone=enable(client)
    cfg=client.get('/api/admin/data',auth=AUTH).json()['config']
    assert cfg['pending_review_minutes']=='0'
    payload={'shop_active':True,'whatsapp_active':False,'bank_active':True,'moyasar_active':False,'minimum_halalas':0,'pending_review_minutes':30}
    assert client.put('/api/admin/config',auth=AUTH,json=payload).status_code==200
    oid=client.post('/api/checkout',json=order(zone)).json()['id']
    due=client.get('/api/admin/data',auth=AUTH).json()['orders'][0]['review_due_at']
    assert due
    assert client.put('/api/admin/config',auth=AUTH,json={**payload,'pending_review_minutes':90}).status_code==200
    m.start_db()
    assert next(o for o in client.get('/api/admin/data',auth=AUTH).json()['orders'] if o['id']==oid)['review_due_at']==due
    assert client.put('/api/admin/config',auth=AUTH,json={**payload,'pending_review_minutes':-1}).status_code==422


def test_admin_payment_check_terminal_state_closes_and_releases_stock(client,monkeypatch):
    zone=enable(client,method='moyasar')
    client.put('/api/admin/products/BAS-ONI-150',auth=AUTH,json={'options':{'revision':0,'stock':3,'variants':[],'modifiers':[]}})
    remote={'id':'inv-check','url':'https://checkout.moyasar.com/invoices/inv-check','currency':'SAR','amount':1,'status':'paid'}
    async def provider(method,path,data=None):
        return dict(remote)
    monkeypatch.setattr(m,'moyasar_call',provider)
    oid=client.post('/api/checkout',json=order(zone,method='moyasar')).json()['id']
    url='/api/admin/orders/'+oid+'/check-payment'
    assert client.post(url).status_code==401
    mismatch=client.post(url,auth=AUTH).json()
    assert mismatch['payment_status']=='awaiting_payment'
    assert 'لا يوجد تأكيد دفع جديد' in mismatch['message']
    remote.update(amount=2300,status='expired')
    expired=client.post(url,auth=AUTH).json()
    assert expired['payment_status']=='expired'
    assert 'الحالة المسجلة: فاتورة منتهية' in expired['message']
    # Terminal provider state closes the order and releases stock in the
    # same transaction; no separate manual cancel is needed or possible.
    saved=next(o for o in client.get('/api/admin/data',auth=AUTH).json()['orders'] if o['id']==oid)
    assert saved['fulfilment_status']=='canceled'
    products=client.get('/api/admin/data',auth=AUTH).json()['products']
    assert next(p for p in products if p['id']=='BAS-ONI-150')['options']['stock']==3
    assert client.post('/api/admin/orders/missing/check-payment',auth=AUTH).status_code==404


def test_product_creation_retry_resumes_one_draft(client):
    from concurrent.futures import ThreadPoolExecutor
    category=client.get('/api/admin/data',auth=AUTH).json()['categories'][0]['id']
    body={'name':'مسودة موحدة','cat':category,'weight':150,'price_halalas':500,'enabled':False,'create_key':'d'*32}
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda _:client.post('/api/admin/products',auth=AUTH,json=body),range(2)))
    assert all(r.status_code==200 for r in results)
    pid=results[0].json()['id'];assert results[1].json()['id']==pid
    m.start_db()
    assert client.post('/api/admin/products',auth=AUTH,json=body).json()['id']==pid
    products=client.get('/api/admin/data',auth=AUTH).json()['products']
    assert len(products)==35
    assert next(p for p in products if p['id']==pid)['enabled']==0
    assert client.post('/api/admin/products',json=body).status_code==401


def test_unified_catalog_acceptance_with_photo_options_and_locked_checkout(client,monkeypatch,tmp_path):
    from io import BytesIO
    from PIL import Image
    monkeypatch.setattr(m,'MEDIA_PATH',tmp_path/'media')
    monkeypatch.setattr(m,'ALLOW_CHECKOUT',False)
    cid=client.post('/api/admin/categories',auth=AUTH,json={'name':'قسم قبول تجريبي','sort':12,'enabled':True}).json()['id']
    pid=client.post('/api/admin/products',auth=AUTH,json={'name':'منتج القبول','cat':cid,'weight':150,'price_halalas':500,'create_key':'e'*32}).json()['id']
    result=client.put('/api/admin/products/'+pid,auth=AUTH,json={'description':'وصف المنتج','price_halalas':500,'options':{'revision':0,'stock':5,'variants':[],'modifiers':[]}})
    assert result.status_code==200
    photo=BytesIO();Image.new('RGB',(20,20),'green').save(photo,format='PNG')
    upload=client.post('/api/admin/products/'+pid+'/image',auth=AUTH,files={'image':('photo.png',photo.getvalue(),'image/png')})
    assert upload.status_code==200
    image_url=upload.json()['image'];assert client.get(image_url).status_code==200
    assert client.put('/api/admin/products/'+pid,auth=AUTH,json={'enabled':True}).status_code==200
    m.start_db()
    data=client.get('/api/admin/data',auth=AUTH).json()
    p=next(p for p in data['products'] if p['id']==pid)
    assert p['image']==image_url and p['description']=='وصف المنتج' and p['options']['stock']==5
    assert client.post('/api/checkout',json={**order('absent'),'items':[{'id':pid,'quantity':1}]}).status_code==409



def test_manual_checkout_optional_details_and_required_contact(client):
    zone=enable(client,'whatsapp')
    body=order(zone,'whatsapp',1)
    for key in ('address','notes','location_url'): body.pop(key,None)
    body['request_key']='a'*32
    first=client.post('/api/checkout',json=body)
    assert first.status_code==200,first.text
    retry=client.post('/api/checkout',json=body)
    assert retry.json()['id']==first.json()['id']
    with m.db() as conn:
        row=conn.execute('SELECT * FROM orders WHERE id=?',(first.json()['id'],)).fetchone()
        assert row['address']=='' and row['notes']==''
        assert row['total']==1750 and row['shipping']==1200
    for field in ('customer','phone','zone_id'):
        bad={**body};bad.pop(field)
        assert client.post('/api/checkout',json=bad).status_code==422
    assert client.post('/api/checkout',json={**body,'zone_id':'unknown','request_key':'b'*32}).status_code==400
    assert client.post('/api/checkout',json={**body,'location_url':'https://evil.example/'}).status_code==422
    assert client.post('/api/checkout',json={**body,'method':'moyasar'}).status_code==422


def test_complete_manual_preserves_payment_and_closes_once(client):
    zone=enable(client,'whatsapp')
    assert client.put('/api/admin/products/BAS-ONI-150',auth=AUTH,json={'options':{'revision':0,'stock':3,'variants':[],'modifiers':[]}}).status_code==200
    oid=client.post('/api/checkout',json=order(zone,'whatsapp',1)).json()['id']
    url=f'/api/admin/orders/{oid}/complete-manual'
    assert client.post(url).status_code==401
    assert client.post('/api/admin/orders/missing/complete-manual',auth=AUTH).status_code==404
    for _ in range(2): assert client.post(url,auth=AUTH).status_code==200
    with m.db() as conn:
        row=conn.execute('SELECT * FROM orders WHERE id=?',(oid,)).fetchone()
        assert row['fulfilment_status']=='delivered' and row['delivered_at']
        assert row['payment_status']=='awaiting_confirmation'
        product=conn.execute('SELECT options_json FROM products WHERE id=?',('BAS-ONI-150',)).fetchone()
        import json
        assert json.loads(product['options_json'])['stock']==2
        assert conn.execute('SELECT COUNT(*) FROM stock_reservations WHERE order_id=? AND state=?',(oid,'held')).fetchone()[0]==0
        events=conn.execute("SELECT * FROM order_events WHERE order_id=? AND event_type='fulfilment_changed'",(oid,)).fetchall()
        assert len(events)==1 and events[0]['previous']=='new' and events[0]['current']=='delivered'
        assert not conn.execute("SELECT * FROM order_events WHERE order_id=? AND event_type='manual_collection_verified'",(oid,)).fetchall()
    other=client.post('/api/checkout',json=order(zone,'whatsapp',1)).json()['id']
    assert client.put(f'/api/admin/orders/{other}',auth=AUTH,json={'fulfilment':'canceled'}).status_code==200
    assert client.post(f'/api/admin/orders/{other}/complete-manual',auth=AUTH).status_code==409
    with m.db() as conn:
        conn.execute("UPDATE orders SET method='moyasar',fulfilment_status='new' WHERE id=?",(other,))
    assert client.post(f'/api/admin/orders/{other}/complete-manual',auth=AUTH).status_code==409


def test_quote_and_checkout_share_duplicate_line_rejection(client):
    """Quote and actual checkout must reject identical lines before stock writes."""
    zone = enable(client)
    payload = order(zone)
    payload['items'].append(dict(payload['items'][0]))
    checkout = client.post('/api/checkout', json=payload)
    assert checkout.status_code == 400
    assert checkout.json()['detail'] == 'يوجد منتج مكرر في السلة'
    quote = client.post('/api/checkout/quote', json={
        'zone_id': zone, 'items': payload['items'], 'coupon_code': ''
    })
    assert quote.status_code == 400
    assert quote.json()['detail'] == checkout.json()['detail']
    with m.db() as conn:
        assert conn.execute('SELECT count(*) FROM orders').fetchone()[0] == 0


def test_cart_uniqueness_guard_keeps_distinct_author_preparation_choices():
    """Different owner-authored preparations are distinct lines, not duplicates."""
    from types import SimpleNamespace as Line
    a = Line(id='BAS-ONI-150', variant_id='default', modifier_ids=['sliced'])
    b = Line(id='BAS-ONI-150', variant_id='default', modifier_ids=['cubes'])
    assert m.reject_duplicate_cart_lines([a, b]) is None

def test_callback_ignores_body_and_requires_provider_verification(client, monkeypatch):
    zone = enable(client, 'moyasar')
    remote = {'id': 'inv_callback_test', 'amount': 1750, 'currency': 'SAR', 'status': 'initiated'}
    calls = []
    callback = {}
    async def fake(method, path, data=None):
        calls.append((method, path))
        if method == 'POST':
            callback['path'] = data['callback_url'].split('https://store.example.test', 1)[1]
            return {'id': remote['id'], 'url': 'https://checkout.moyasar.com/invoices/sample'}
        assert method == 'GET' and path == '/invoices/inv_callback_test'
        return dict(remote)
    monkeypatch.setattr(m, 'moyasar_call', fake)
    created = client.post('/api/checkout', json=order(zone, 'moyasar', 1))
    assert created.status_code == 200, created.text
    oid = created.json()['id']
    def local_state():
        with m.db() as conn:
            row = conn.execute('SELECT payment_status FROM orders WHERE id=?', (oid,)).fetchone()
            count = conn.execute("SELECT COUNT(*) FROM order_events WHERE order_id=? AND event_type='provider_payment'", (oid,)).fetchone()[0]
            return row['payment_status'], count
    assert client.post('/api/moyasar/invoice-callback/invalid').status_code == 404
    assert len(calls) == 1
    assert client.post(callback['path'], json={'status': 'paid', 'amount': 1750}).status_code == 200
    assert local_state() == ('awaiting_payment', 0)
    remote['status'] = 'paid'
    remote['amount'] = 1
    assert client.post(callback['path']).status_code == 200
    assert local_state() == ('awaiting_payment', 0)
    remote['amount'] = 1750
    remote['currency'] = 'USD'
    assert client.post(callback['path']).status_code == 200
    assert local_state() == ('awaiting_payment', 0)
    remote['currency'] = 'SAR'
    assert client.post(callback['path']).status_code == 200
    assert local_state() == ('test_paid', 1)
    assert client.post(callback['path']).status_code == 200
    assert local_state() == ('test_paid', 1)
    remote['status'] = 'expired'
    assert client.post(callback['path']).status_code == 200
    assert local_state() == ('test_paid', 1)
    remote['status'] = 'refunded'
    assert client.post(callback['path']).status_code == 200
    assert local_state() == ('refunded', 2)
    remote['status'] = 'paid'
    assert client.post(callback['path']).status_code == 200
    assert local_state() == ('refunded', 2)


@pytest.mark.parametrize('backend,key,url,allow,expected', [
    ('postgres-manual', 'sk_test_FAKE', 'https://example.test', False, 'manual_backend'),
    ('sqlite', '', 'https://example.test', False, 'missing_configuration'),
    ('sqlite', 'sk_test_FAKE', '', False, 'missing_configuration'),
    ('sqlite', 'sk_test_FAKE', 'https://example.test', False, 'test_configured'),
    ('sqlite', 'sk_live_FAKE', 'https://example.test', False, 'live_blocked'),
    ('sqlite', 'sk_live_FAKE', 'https://example.test', True, 'live_configured'),
    ('sqlite', 'invalid', 'https://example.test', False, 'unknown_configuration'),
])
def test_electronic_payment_readiness_flags(monkeypatch, backend, key, url, allow, expected):
    monkeypatch.setattr(m, 'DB_BACKEND', backend)
    monkeypatch.setattr(m, 'PAYMENT_KEY', key)
    monkeypatch.setattr(m, 'PUBLIC_URL', url)
    monkeypatch.setattr(m, 'ALLOW_LIVE_PAYMENTS', allow)
    assert m.electronic_payment_readiness() == expected


def test_admin_payment_readiness_is_only_configuration_status(client):
    response = client.get('/api/admin/data', auth=AUTH)
    assert response.status_code == 200
    assert response.json()['electronic_payment_readiness'] == 'test_configured'
    assert m.PAYMENT_KEY not in response.text
    assert 'electronic_payment_readiness' not in client.get('/api/catalog').json()


@pytest.mark.parametrize('payload', [None, [], 'unexpected', {'id': 123, 'url': 'https://checkout.example.test'}, {'id': '../invalid', 'url': 'https://checkout.example.test'}])
def test_malformed_invoice_creation_is_reviewable_without_repeating_provider(client, monkeypatch, payload):
    zone = enable(client, 'moyasar')
    calls = []
    async def fake(method, path, data=None):
        calls.append((method, path))
        return payload
    monkeypatch.setattr(m, 'moyasar_call', fake)
    body = order(zone, 'moyasar', 1)
    body['request_key'] = '0123456789abcdef0123456789abcdef'
    response = client.post('/api/checkout', json=body)
    assert response.status_code == 502
    with m.db() as conn:
        saved = conn.execute('SELECT payment_status, invoice_id FROM orders').fetchone()
        assert saved['payment_status'] == 'payment_setup_failed'
        assert saved['invoice_id'] is None
    assert client.post('/api/checkout', json=body).status_code == 409
    assert calls == [('POST', '/invoices')]


@pytest.mark.parametrize('payload', [None, [], 'unexpected'])
def test_malformed_invoice_lookup_does_not_confirm_payment(client, monkeypatch, payload):
    zone = enable(client, 'moyasar')
    async def fake(method, path, data=None):
        if method == 'POST':
            return {'id':'inv_x', 'url':'https://checkout.moyasar.com/invoices/sample'}
        return payload
    monkeypatch.setattr(m, 'moyasar_call', fake)
    result = client.post('/api/checkout', json=order(zone, 'moyasar', 1)).json()
    assert client.get(f"/api/orders/{result['id']}?token={result['token']}").json()['status'] == 'awaiting_payment'


@pytest.mark.parametrize('payload', [None, [], 'unexpected'])
def test_provider_transport_rejects_non_object_json(monkeypatch, payload):
    import asyncio
    from fastapi import HTTPException
    class FakeClient:
        def __init__(self, **kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def request(self, *args, **kwargs):
            import httpx
            return httpx.Response(200, content=b'null' if payload is None else m.json.dumps(payload).encode(), request=httpx.Request('GET', 'https://example.test'))
    monkeypatch.setattr(m, 'DB_BACKEND', 'sqlite')
    monkeypatch.setattr(m, 'PAYMENT_KEY', 'sk_test_FAKE')
    monkeypatch.setattr(m.httpx, 'AsyncClient', FakeClient)
    with pytest.raises(HTTPException) as error:
        asyncio.run(m.moyasar_call('GET', '/invoices/sample'))
    assert error.value.status_code == 502


@pytest.mark.parametrize('change', ['invoice_id', 'total'])
def test_reconciliation_revalidates_invoice_identity_after_provider_response(client, monkeypatch, change):
    zone = enable(client, 'moyasar')
    async def fake(method, path, data=None):
        if method == 'POST':
            return {'id':'inv_x', 'url':'https://checkout.moyasar.com/invoices/sample'}
        with m.db() as conn:
            if change == 'invoice_id':
                conn.execute("UPDATE orders SET invoice_id='inv_replaced'")
            else:
                conn.execute('UPDATE orders SET total=total+1')
        return {'id':'inv_x','amount':1750,'currency':'SAR','status':'paid'}
    monkeypatch.setattr(m, 'moyasar_call', fake)
    result = client.post('/api/checkout', json=order(zone, 'moyasar', 1)).json()
    assert result['total'] == 1750
    assert client.get(f"/api/orders/{result['id']}?token={result['token']}").json()['status'] == 'awaiting_payment'
    with m.db() as conn:
        saved = conn.execute('SELECT payment_status FROM orders').fetchone()
        assert saved['payment_status'] == 'awaiting_payment'
        assert conn.execute("SELECT COUNT(*) FROM order_events WHERE event_type='provider_payment'").fetchone()[0] == 0


@pytest.mark.parametrize('url', [
    'http://checkout.moyasar.com/invoices/sample',
    'https://checkout.moyasar.com.evil.test/invoices/sample',
    'https://checkout.moyasar.com@evil.test/invoices/sample',
    'https://checkout.moyasar.com:444/invoices/sample',
    'https://checkout.moyasar.com/other/sample',
    'https://checkout.moyasar.com/invoices/sample\n',
    'https://[invalid',
], ids=['insecure-scheme', 'lookalike-host', 'userinfo', 'unexpected-port', 'wrong-path', 'whitespace', 'malformed-host'])
def test_untrusted_invoice_url_is_not_returned(client, monkeypatch, url):
    zone = enable(client, 'moyasar')
    async def fake(method, path, data=None):
        return {'id': 'inv_x', 'url': url}
    monkeypatch.setattr(m, 'moyasar_call', fake)
    response = client.post('/api/checkout', json=order(zone, 'moyasar', 1))
    assert response.status_code == 502
    with m.db() as conn:
        saved = conn.execute('SELECT payment_status,invoice_url FROM orders').fetchone()
        assert saved['payment_status'] == 'payment_setup_failed'
        assert saved['invoice_url'] is None


def test_persisted_untrusted_invoice_url_is_not_returned(client, monkeypatch):
    zone = enable(client, 'moyasar')
    async def fake(method, path, data=None):
        if method == 'POST':
            return {'id': 'inv_x', 'url': 'https://checkout.moyasar.com/invoices/sample?lang=ar'}
        return {'id': 'inv_x', 'amount': 1750, 'currency': 'SAR', 'status': 'initiated'}
    monkeypatch.setattr(m, 'moyasar_call', fake)
    body = order(zone, 'moyasar', 1)
    body['request_key'] = '0123456789abcdef0123456789abcdef'
    response = client.post('/api/checkout', json=body)
    assert response.status_code == 200
    result = response.json()
    with m.db() as conn:
        conn.execute("UPDATE orders SET invoice_url='https://evil.test/invoices/sample' WHERE id=?", (result['id'],))
    public = client.get(f"/api/orders/{result['id']}?token={result['token']}")
    assert public.status_code == 200
    assert not public.json().get('payment_url')
    assert client.post('/api/checkout', json=body).status_code == 409


def test_invalid_stored_invoice_identity_never_calls_provider(client, monkeypatch):
    zone = enable(client, 'moyasar')
    calls = []
    async def fake(method, path, data=None):
        calls.append((method,path))
        assert method == 'POST'
        return {'id':'inv_x','url':'https://checkout.moyasar.com/invoices/sample'}
    monkeypatch.setattr(m,'moyasar_call',fake)
    body=order(zone,'moyasar',1)
    body['request_key']='0123456789abcdef0123456789abcdef'
    result=client.post('/api/checkout',json=body).json()
    with m.db() as conn:
        row=conn.execute('SELECT invoice_token FROM orders WHERE id=?',(result['id'],)).fetchone()
        callback=row['invoice_token']
        conn.execute('UPDATE orders SET invoice_id=? WHERE id=?',('../invalid',result['id']))
    public=client.get(f"/api/orders/{result['id']}?token={result['token']}")
    assert public.status_code==200
    assert public.json()['status']=='awaiting_payment'
    assert not public.json().get('payment_url')
    assert client.post('/api/moyasar/invoice-callback/'+callback).status_code==200
    assert client.post('/api/admin/orders/'+result['id']+'/check-payment',auth=AUTH).status_code==409
    assert client.post('/api/checkout',json=body).status_code==409
    assert calls==[('POST','/invoices')]


def test_admin_launch_review_reflects_saved_config_without_exposing_it_publicly(client):
    initial=client.get('/api/admin/data',auth=AUTH).json()['launch_review']
    assert initial['saleable_products']==0
    assert initial['enabled_delivery_zones']==0
    assert not initial['shop_active_saved']
    zone=enable(client,'moyasar')
    review=client.get('/api/admin/data',auth=AUTH).json()['launch_review']
    assert review['saleable_products']==1
    assert review['enabled_delivery_zones']==2  # city row + its district
    assert 'whatsapp' in review['configured_methods']
    assert 'bank' in review['configured_methods']
    assert 'moyasar' not in review['configured_methods']  # test key is not live readiness
    assert review['shop_active_saved']
    assert 'launch_review' not in client.get('/api/catalog').json()
    assert client.get('/api/admin/data').status_code==401


def test_launch_review_distinguishes_hidden_unpriced_and_out_of_stock(client):
    zone=enable(client,'bank')
    with m.db() as conn:
        pid='BAS-ONI-150'
        category=conn.execute('SELECT cat FROM products WHERE id=?',(pid,)).fetchone()['cat']
        conn.execute('UPDATE categories SET enabled=0 WHERE id=?',(category,))
    def review():
        return client.get('/api/admin/data',auth=AUTH).json()['launch_review']
    assert review()['hidden_enabled_products']==1
    with m.db() as conn:
        conn.execute('UPDATE categories SET enabled=1 WHERE id=?',(category,))
        conn.execute('UPDATE products SET price_approved=0 WHERE id=?',(pid,))
    assert review()['unpriced_enabled_products']==1
    with m.db() as conn:
        conn.execute('UPDATE products SET price_approved=1 WHERE id=?',(pid,))
    assert client.put('/api/admin/products/'+pid,auth=AUTH,json={'options':{'revision':0,'stock':0,'variants':[],'modifiers':[]}}).status_code==200
    result=review()
    assert result['out_of_stock_enabled_products']==1
    assert result['hidden_enabled_products']==0
    assert result['unpriced_enabled_products']==0
    assert result['saleable_products']==0
