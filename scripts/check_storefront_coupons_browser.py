"""Synthetic mobile landing/admin/coupon journey; no VPS or provider access."""
import argparse
import json
import os
import re
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time

import httpx
from playwright.sync_api import expect, sync_playwright


PRODUCT_ID = 'BAS-ONI-150'
FAMILY_ID = 'qa-family'
PREPARATION_ID = 'qa-slices'


def money(page, halalas):
    return page.evaluate('amount => formatCustomerMoney(amount)', halalas)


def expect_layout(page, selector):
    expect(page.locator('html')).to_have_attribute('dir', 'rtl')
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), selector
    panel = page.locator(selector)
    expect(panel).to_be_visible()
    assert panel.evaluate('e => e.scrollWidth <= e.clientWidth'), selector


def configure_family_package(api, unit_price):
    product = next(p for p in api.get('/api/admin/data').json()['products'] if p['id'] == PRODUCT_ID)
    options = {
        'revision': product['options']['revision'],
        'variants': [{'id': FAMILY_ID, 'name': 'عبوة عائلية', 'weight': 500,
                      'price_halalas': unit_price, 'enabled': True, 'stock': 6}],
        'modifiers': [
            {'id': 'qa-dice', 'name': 'مكعبات', 'extra_halalas': 100, 'enabled': True,
             'variant_ids': [FAMILY_ID]},
            {'id': PREPARATION_ID, 'name': 'شرائح', 'extra_halalas': 0, 'enabled': True,
             'variant_ids': [FAMILY_ID]},
        ],
    }
    api.put(f'/api/admin/products/{PRODUCT_ID}', json={'options': options}).raise_for_status()


def select_and_add_package(page, unit_price, *, touch=False):
    search = page.locator('#search')
    expect(search).to_be_enabled()
    search.fill('بصل')
    expect(page.locator('#productsGrid article')).to_have_count(1)
    opener = page.locator(f'#productsGrid .productName[data-product="{PRODUCT_ID}"]')
    if touch:
        opener.tap()
    else:
        opener.press('Enter')
    product = page.locator('#customerProduct')
    expect(product).to_be_visible()
    product.locator(f'input[name="variantChoice"][value="{FAMILY_ID}"]').check()
    product.locator(f'input[name="modifierChoice"][value="{PREPARATION_ID}"]').check()
    expect(product.locator('.price')).to_have_text(money(page, unit_price))
    expect_layout(page, '#customerProduct')
    add = product.locator('button[data-delta="1"]')
    assert add.bounding_box()['height'] >= 44
    if touch:
        add.tap()
        page.locator('#closeProduct').tap()
    else:
        add.press('Enter')
        page.keyboard.press('Escape')
        expect(opener).to_be_focused()
    expect(product).to_be_hidden()


def expect_saved_package(order, quantity, unit_price):
    items = json.loads(order['items_json'])
    assert len(items) == 1
    item = items[0]
    assert (item['variant_id'], item['weight'], item['quantity'], item['unit_halalas']) == (
        FAMILY_ID, 500, quantity, unit_price)
    assert [m['id'] for m in item['modifiers']] == [PREPARATION_ID]


def check_admin_order_lifecycle(page, base, api, order_id):
    page.set_viewport_size({'width':390,'height':850})
    page.goto(base+'/admin')
    page.locator('[data-panel="orders"]').first.click()
    row=page.locator(f'#ordersRows tr[data-oid="{order_id}"]')
    expect(row).to_be_visible()
    def open_details():
        if not row.locator('.orderCard').evaluate('e=>e.open'):
            row.locator('.orderCard > summary').click()
    def saved_order():
        return next(o for o in api.get('/api/admin/data').json()['orders'] if o['id']==order_id)
    open_details()
    expect(row.locator('.statusPill')).to_have_text('لم يُؤكد التحصيل')
    page.once('dialog',lambda dialog:dialog.accept())
    with page.expect_response(lambda r:r.url.endswith('/'+order_id+'/complete-manual') and r.request.method=='POST') as completed:
        row.locator('.completeManualOrder').click()
    assert completed.value.ok
    expect(row.locator('.completeManualOrder')).to_have_count(0)
    saved=saved_order()
    assert saved['fulfilment_status']=='delivered' and saved['payment_status']=='awaiting_confirmation'
    open_details()
    row.locator('.manualCollectionDetails > summary').click()
    row.locator('.collectionNote').fill('تحقق من استلام كامل المبلغ في الاختبار')
    page.once('dialog',lambda dialog:dialog.accept())
    with page.expect_response(lambda r:r.url.endswith('/'+order_id+'/confirm-collection') and r.request.method=='POST') as collected:
        row.locator('.confirmManualCollection').click()
    assert collected.value.ok
    expect(row.locator('.statusPill')).to_have_text('مدفوع')
    saved=saved_order()
    assert saved['fulfilment_status']=='delivered' and saved['payment_status']=='paid'
    open_details()
    row.locator('.orderHistory').click()
    expect(page.locator('#orderHistoryDialog')).to_be_visible()
    expect(page.locator('#orderHistoryContent')).to_contain_text('تحصيل يدوي مؤكّد')
    page.locator('#closeOrderHistory').click()
    page.locator('[data-panel="settings"]').first.click()
    review=page.locator('#launchReviewSummary')
    expect(review).to_contain_text('باقات أسبوعية قابلة للعرض')
    expect(review).to_contain_text('باقات شهرية قابلة للعرض')
    expect(review).to_contain_text('— بوابة تسجيل الاشتراك')
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    events=api.get('/api/admin/orders/'+order_id+'/history').json()['events']
    assert sum(e['event_type']=='manual_collection_verified' for e in events)==1
    print('PASS: admin mobile completion, separate verified collection and audit history')


def check_subscription_inquiry(page, base, api, zones):
    url='/api/admin/subscription-offers'
    saved=api.get(url).json()
    plan={'id':'qa-week','name':'باقة أسبوعية تجريبية','description':'خضار مجهزة',
          'cadence':'weekly','deliveries':2,'price_halalas':5000,'delivery_included':False,'enabled':True,
          'city_ids':[zones[0]]}
    monthly={**plan,'id':'qa-month','name':'باقة شهرية تجريبية','cadence':'monthly',
             'deliveries':4,'price_halalas':15000,'delivery_included':True,'city_ids':[zones[1]]}
    api.put(url,params={'revision':saved['revision']},json={**saved['offers'],'enabled':True,
            'banner_enabled':True,'plans':[plan,monthly]}).raise_for_status()
    before=len(api.get('/api/admin/data').json()['orders'])
    page.goto(base)
    root=page.locator('#subscriptionOffers')
    expect(root).to_be_visible()
    expect(page.locator('#subscriptionBannerLabel')).to_have_text('اشتراكات أسبوعية أو شهرية')
    expect(root.locator('.subscriptionPlan')).to_have_count(2)
    for index, city, total in [(0,zones[0],7000),(1,zones[1],15000)]:
        card=root.locator('.subscriptionPlan').nth(index)
        link=card.get_by_role('link',name='استفسر عن الباقة')
        # Anchors without href have no implicit link role; use text initially.
        link=card.get_by_text('استفسر عن الباقة',exact=True)
        expect(link).to_have_attribute('aria-disabled','true')
        assert link.get_attribute('href') is None
        select=card.locator('.subscriptionCity select')
        expect(select.locator('option')).to_have_count(2)
        select.select_option(city)
        expect(link).to_have_attribute('aria-disabled','false')
        expect(card.locator('.subscriptionEstimate dd').last).to_have_text(money(page,total))
        from urllib.parse import urlsplit, parse_qs
        parsed=urlsplit(link.get_attribute('href'))
        assert parsed.scheme=='https' and parsed.netloc=='wa.me'
        assert 'أرغب بتأكيد التفاصيل' in parse_qs(parsed.query)['text'][0]
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    assert len(api.get('/api/admin/data').json()['orders'])==before
    print('PASS: weekly/monthly inquiry, city coverage, accurate estimate and no order creation')


def check_desktop_journey(browser, base, api, zone):
    unit_price, shipping = 850, 1000
    configure_family_package(api, unit_price)
    context = browser.new_context(viewport={'width': 1280, 'height': 900})
    try:
        page = context.new_page()
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(base)
        expect_layout(page, '.simpleMain')
        select_and_add_package(page, unit_price)
        page.locator('#openCart').press('Enter')
        expect_layout(page, '.cartContent')
        expect(page.locator('#cartLines')).to_contain_text('عبوة عائلية')
        expect(page.locator('#cartLines')).to_contain_text('شرائح')
        page.locator('#basketCity').select_option(zone)
        expect(page.locator('#basketGrandTotal')).to_have_text(money(page, unit_price + shipping))
        page.locator('#continueCheckout').press('Enter')
        expect_layout(page, '#checkoutDetails')
        expect(page.locator('#customer')).to_be_focused()
        page.locator('#customer').fill('عميل اختبار الكمبيوتر')
        page.locator('#phone').fill('0500000001')
        page.locator('#submitOrder').press('Enter')
        page.wait_for_url('**/status?**')
        expect(page.locator('#orderDetails')).to_have_text(money(page, unit_price + shipping))
        expect(page.locator('#orderProgress [aria-current="step"]')).to_have_text('الاستلام')
        expect_layout(page, '.resultCard')
        ref = page.evaluate("new URLSearchParams(location.search).get('ref')")
        order = next(order for order in api.get('/api/admin/data').json()['orders'] if order['id'] == ref)
        assert order['payment_status'] == 'awaiting_confirmation'
        expect_saved_package(order, 1, unit_price)
        assert not errors, errors
    finally:
        context.close()
    print('PASS: desktop keyboard journey from product search to verified order tracking')


def check_webkit_checkout(pw, base, api, zones):
    browser = pw.webkit.launch()
    try:
        context = browser.new_context(**pw.devices['iPhone 13'])
        store = context.new_page()
        errors = []
        store.on('pageerror', lambda error: errors.append(str(error)))
        store.goto(base)
        expect_layout(store, '.simpleMain')

        contact = store.locator('#storeContact')
        expect(contact).to_be_in_viewport()
        expect(contact).to_have_attribute('href', 'https://wa.me/966500000000')
        select_and_add_package(store, 2500, touch=True)
        basket_bar = store.locator('.modernBottomNav')
        expect(basket_bar).to_be_visible()
        contact_box = contact.bounding_box()
        assert contact_box['y'] + contact_box['height'] < basket_bar.bounding_box()['y']
        store.locator('#modernCartButton').tap()
        expect(contact).to_be_hidden()
        expect(store.locator('#continueCheckout')).to_be_disabled()
        expect(store.locator('#minimumNote')).to_contain_text('الحد الأدنى للطلب')
        store.locator('#closeCart').tap()
        select_and_add_package(store, 2500, touch=True)
        store.locator('#modernCartButton').tap()
        expect_layout(store, '.cartContent')
        expect(store.locator('#cartLines')).to_contain_text('شرائح')
        store.locator('#continueCheckout').tap()
        expect(store.locator('#basketCityFeedback')).to_have_text('اختر مدينة التوصيل للمتابعة.')

        city = store.locator('#basketCity')
        note = store.locator('#basketDeliveryNote')
        expect(note).to_be_hidden()
        city.select_option(zones[0])
        expect(note).to_have_text('نؤكد موعد التوصيل بعد مراجعة الطلب')
        expect(note).to_be_visible()
        expect(store.locator('#basketShipping')).to_have_text(re.compile(r'[١1][٠0]'))
        store.locator('.couponBox summary').tap()
        store.locator('#couponInput').fill('LEAF10')
        store.locator('#applyCoupon').tap()
        expect(store.locator('#basketGrandTotal')).to_have_text(re.compile(r'[٥5][٥5]'))
        city.select_option(zones[1])
        expect(store.locator('#basketShipping')).to_have_text(re.compile(r'[١1][٥5]'))
        expect(store.locator('#basketGrandTotal')).to_have_text(re.compile(r'[٦6][٠0]'))
        store.locator('#continueCheckout').tap()
        expect_layout(store, '#checkoutDetails')
        store.locator('#customer').fill('عميل اصطناعي')
        store.locator('#phone').fill('0500000000')

        checkout_url = base + '/api/checkout'
        first_requests = []

        def drop_response_after_save(route):
            first_requests.append(route.request.post_data_json)
            response = route.fetch()
            assert response.ok, f'Initial checkout failed with HTTP {response.status}'
            route.abort()

        store.route(checkout_url, drop_response_after_save, times=1)
        store.locator('#submitOrder').tap()
        expect(store.locator('#checkoutError')).to_be_visible()
        assert len(first_requests) == 1 and first_requests[0]['request_key']
        orders = api.get('/api/admin/data').json()['orders']
        assert len(orders) == 1 and orders[0]['total'] == 6000
        expect_saved_package(orders[0], 2, 2500)

        with store.expect_request(lambda request: request.url == checkout_url
                                  and request.method == 'POST') as retry:
            store.locator('#submitOrder').tap()
        assert retry.value.post_data_json['request_key'] == first_requests[0]['request_key']
        store.wait_for_url('**/status?**')
        expect(store.locator('#statusError')).to_be_hidden()
        expect(store.locator('#orderDetails')).to_have_text(money(store, 6000))
        expect(store.locator('#orderProgress [aria-current="step"]')).to_have_text('الاستلام')
        expect_layout(store, '.resultCard')
        assert store.evaluate("new URLSearchParams(location.search).get('ref')") == orders[0]['id']
        assert len(api.get('/api/admin/data').json()['orders']) == 1
        check_subscription_inquiry(store, base, api, zones)
        assert not errors, errors
    finally:
        browser.close()
    print('PASS: iPhone 13 WebKit checkout, WhatsApp placement, minimum, city coupon requote, lost-response retry and tracking')


def main(webkit=False):
    with tempfile.TemporaryDirectory(prefix='leafreef-coupon-browser-') as folder:
        with socket.socket() as probe:
            probe.bind(('127.0.0.1',0));port=probe.getsockname()[1]
        base=f'http://127.0.0.1:{port}';password=secrets.token_hex(24)
        env={**os.environ,'ADMIN_USER':'qa','ADMIN_PASSWORD':password,
             'LEAFREEF_DB':str(Path(folder)/'qa.db'),'LEAFREEF_MEDIA':str(Path(folder)/'media'),
             'LEAFREEF_DB_BACKEND':'sqlite','LEAFREEF_DATABASE_URL':'',
             'PUBLIC_URL':f'http://localhost:{port}','LEAFREEF_ALLOW_CHECKOUT':'1',
             'LEAFREEF_ALLOW_LIVE_PAYMENTS':'0','MOYASAR_SECRET_KEY':'','LEAFREEF_WHATSAPP_NOTIFY_ENABLED':'0'}
        server=subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app','--host','127.0.0.1','--port',str(port)],
                                env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            with httpx.Client(base_url=base,auth=('qa',password),trust_env=False, headers={'Origin': base}) as api:
                for _ in range(100):
                    try:
                        if api.get('/api/health').status_code==200:break
                    except httpx.RequestError:pass
                    assert server.poll() is None;time.sleep(.1)
                else:raise AssertionError('Synthetic server unavailable')
                assert api.put('/api/admin/products/BAS-ONI-150',json={'enabled':True,'price_halalas':2500 if webkit else 550}).status_code==200
                zones=[]
                for city,fee in [('أبها',1000),('خميس مشيط',1500)]:
                    response=api.post('/api/admin/cities',json={'city':city,'district':'','fee_halalas':fee,'enabled':True})
                    assert response.status_code==200;zones.append(response.json()['id'])
                config={'shop_active':True,'whatsapp':'966500000000','whatsapp_active':True,'bank_active':False,
                        'moyasar_active':False,'minimum_halalas':5000 if webkit else 0,'storefront_about':'خضار مجهّزة لوصفاتك',
                        'storefront_featured_ids':['BAS-ONI-150']}
                if webkit:
                    coupon_revision = api.get('/api/admin/coupons').json()['revision']
                    coupon = {'code':'LEAF10','kind':'percent','percent':10,
                              'enabled':True,'revision':coupon_revision}
                    assert api.post('/api/admin/coupons',json=coupon).status_code==200
                    config['shipping_note']='نؤكد موعد التوصيل بعد مراجعة الطلب'
                assert api.put('/api/admin/config',json=config).status_code==200
                with sync_playwright() as pw:
                    if webkit:
                        configure_family_package(api, 2500)
                        check_webkit_checkout(pw, base, api, zones)
                        return
                    browser=pw.chromium.launch(executable_path=os.getenv('LEAFREEF_BROWSER_EXECUTABLE'))
                    context=browser.new_context(http_credentials={'username':'qa','password':password,'origin':base})
                    page=context.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                    page.set_viewport_size({'width':390,'height':850});page.goto(base+'/admin')
                    page.locator('[data-panel="settings"]').first.click();page.locator('#couponSettings summary').click()
                    expect(page.locator('#couponFields')).to_be_enabled()
                    page.locator('#couponCode').fill('LEAF10');page.locator('#couponPercent').fill('10');page.locator('#couponEnabled').check()
                    page.locator('#couponForm button[type=submit]').click();expect(page.locator('#couponStatus')).to_contain_text('حُفظ')
                    page.locator('#couponNew').click();page.locator('#couponCode').fill('SHIPFREE')
                    page.locator('#couponKind').select_option('free_shipping');page.locator('#couponEnabled').check()
                    page.locator('#couponForm button[type=submit]').click();expect(page.locator('#couponList')).to_contain_text('SHIPFREE')
                    for width in (320,390,768,1280):
                        page.set_viewport_size({'width':width,'height':850})
                        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),f'Admin overflow {width}'
                    store=context.new_page();store.on('pageerror',lambda e:errors.append(str(e)))
                    for width in (320,390,768,1280):
                        store.set_viewport_size({'width':width,'height':900});store.goto(base)
                        expect(store.locator('#featuredProducts article')).to_have_count(1)
                        footer=store.locator('.storeFooter')
                        expect(footer.locator('#landingAbout')).to_have_text('خضار مجهّزة لوصفاتك')
                        expect(footer.locator('ol li')).to_have_count(3)
                        expect(footer).to_contain_text('كيف أطلب؟')
                        assert store.locator('h1').count()==1
                        expect(store.locator('#heroShopButton')).to_have_count(0)
                        expect(store.locator('.storeQuickLinks a:visible')).to_have_count(2)
                        expect(store.locator('.landingHero img')).to_have_count(1)
                        delivery=store.locator('#catalogDelivery')
                        expect(delivery).to_be_visible()
                        expect(delivery.locator('dt')).to_have_count(2)
                        expect(delivery.locator('dl')).to_be_hidden()
                        delivery.locator('summary').press('Enter')
                        expect(delivery.locator('dl')).to_be_visible()
                        expect(delivery.locator('dt')).to_have_text(['أبها','خميس مشيط'])
                        expect(delivery.locator('dd')).to_have_text(['١٠٫٠٠ ر.س','١٥٫٠٠ ر.س'])
                        delivery.locator('summary').press('Enter')
                        expect(delivery.locator('dl')).to_be_hidden()
                        contact=store.locator('#storeContact')
                        expect(contact).to_be_in_viewport()
                        expect(contact).to_have_attribute('href','https://wa.me/966500000000')
                        assert contact.evaluate("node => getComputedStyle(node).position") == 'fixed'
                        assert contact.bounding_box()['height'] >= 44
                        cart=store.locator('#modernCartButton' if width<=700 else '#openCart')
                        assert cart.bounding_box()['height'] >= 44
                        expect(store.locator('.searchGlyph')).to_be_visible()
                        assert store.locator('.landingHero').evaluate(
                            "node => getComputedStyle(node).backgroundColor !== 'rgba(0, 0, 0, 0)'"
                        )
                        assert store.locator('.landingHero h1').evaluate(
                            "node => getComputedStyle(node).color !== 'rgba(0, 0, 0, 0)'"
                        )
                        store.locator('#search').focus()
                        assert store.locator('.searchBox').evaluate(
                            "node => getComputedStyle(node).outlineStyle === 'solid'"
                        )
                        store.locator('#search').blur()
                        assert store.locator('.simpleBrand img').bounding_box()['height'] >= 40
                        expect(store.locator('#search')).to_be_in_viewport()
                        if width<=390:
                            search_box=store.locator('#search').bounding_box()
                            assert search_box and search_box['y']+search_box['height']<=375, f'Search too far from top at {width}px'
                        assert store.locator('#featuredSection').bounding_box()['y']>store.locator('#productsGrid').bounding_box()['y']
                        assert store.evaluate('document.documentElement.scrollWidth<=innerWidth'),f'Store overflow {width}'
                    store.set_viewport_size({'width':390,'height':850});store.goto(base)
                    expect(store.locator('#productsGrid article')).to_have_count(1)
                    expect(store.locator('#search')).to_be_in_viewport()
                    store.set_viewport_size({'width':390,'height':480})
                    back=store.locator('#backToProducts')
                    # Simulate a long catalog with the single product in this fixture.
                    store.locator('#productsGrid').evaluate("grid => grid.style.minHeight = '100vh'")
                    store.evaluate("window.scrollTo({top: document.body.scrollHeight, behavior: 'instant'})")
                    expect(back).to_be_in_viewport()
                    catalog_start=store.locator('#catalogStart')
                    assert catalog_start.bounding_box()['y'] < 0
                    back.click()
                    expect(store.locator('#search')).to_be_in_viewport()
                    expect(catalog_start).to_be_focused()
                    assert 0 <= catalog_start.bounding_box()['y'] <= 24
                    assert store.locator('#catalogStart').evaluate("node => getComputedStyle(node).outlineStyle") == 'none'
                    store.set_viewport_size({'width':390,'height':850})
                    store.add_init_script(r"""
                    (() => {
                      const state = window.__leafreefLayoutDiag = {snapshots: [], mutations: [], shifts: []};
                      const selectors = ['.simpleHeader', '#storeAnnouncement', '.simpleMain', '.landingHero',
                        '.landingCopy', '#storeEyebrow', '#storeHeadline', '#storeSubtitle', '#storeTagline',
                        '#storefrontProof', '.storeQuickLinks', '#landingMedia', '.landingMedia img',
                        '.simpleTools', '#categories', '#catalogLoad', '#catalogLoadStatus', '#productsGrid'];
                      const rect = node => {
                        if (!node) return null;
                        const r = node.getBoundingClientRect();
                        return {x:+r.x.toFixed(2), y:+r.y.toFixed(2), width:+r.width.toFixed(2), height:+r.height.toFixed(2)};
                      };
                      const snapshot = label => {
                        const elements = {};
                        for (const selector of selectors) {
                          const node = document.querySelector(selector);
                          if (!node) { elements[selector] = null; continue; }
                          const s = getComputedStyle(node);
                          elements[selector] = {
                            rect: rect(node), hidden: !!node.hidden, display:s.display, visibility:s.visibility,
                            position:s.position, minHeight:s.minHeight, height:s.height, margin:s.margin,
                            padding:s.padding, gridTemplateRows:s.gridTemplateRows, gridTemplateColumns:s.gridTemplateColumns,
                            gridTemplateAreas:s.gridTemplateAreas, font:s.font, lineHeight:s.lineHeight,
                            text:(node.innerText || '').trim().slice(0,180)
                          };
                        }
                        state.snapshots.push({label, at:performance.now(), readyState:document.readyState,
                          fonts:document.fonts ? document.fonts.status : 'unavailable',
                          bodyClass:document.body?.className || '', viewport:{width:innerWidth,height:innerHeight}, elements});
                        if (state.snapshots.length > 100) state.snapshots.shift();
                      };
                      const relevant = node => node?.nodeType === 1 &&
                        (selectors.some(sel => { try { return node.matches(sel) || node.querySelector(sel); } catch { return false; } })
                          || ['storeAnnouncement','landingMedia','categories','catalogLoad','storeEyebrow','storefrontProof'].includes(node.id));
                      const mo = new MutationObserver(records => {
                        for (const m of records) {
                          if (m.type === 'attributes' && relevant(m.target)) {
                            state.mutations.push({at:performance.now(),target:m.target.id || m.target.className || m.target.tagName,
                              attribute:m.attributeName,oldValue:m.oldValue,newValue:m.target.getAttribute(m.attributeName)});
                          } else if (m.type === 'childList' && relevant(m.target)) {
                            state.mutations.push({at:performance.now(),target:m.target.id || m.target.className || m.target.tagName,
                              added:m.addedNodes.length,removed:m.removedNodes.length});
                          }
                        }
                        if (state.mutations.length > 150) state.mutations.splice(0,state.mutations.length-150);
                        requestAnimationFrame(() => snapshot('relevant-dom-mutation'));
                      });
                      mo.observe(document, {subtree:true,childList:true,attributes:true,attributeOldValue:true,
                        attributeFilter:['hidden','class','style','aria-hidden']});
                      try {
                        new PerformanceObserver(list => {
                          for (const entry of list.getEntries()) {
                            if (entry.hadRecentInput) continue;
                            state.shifts.push({at:entry.startTime,value:entry.value,
                              sources:(entry.sources || []).map(source => ({node:source.node?.id || source.node?.className || source.node?.tagName,
                                previousRect:source.previousRect && {x:source.previousRect.x,y:source.previousRect.y,width:source.previousRect.width,height:source.previousRect.height},
                                currentRect:source.currentRect && {x:source.currentRect.x,y:source.currentRect.y,width:source.currentRect.width,height:source.currentRect.height}}))});
                          }
                        }).observe({type:'layout-shift',buffered:true});
                      } catch {}
                      document.addEventListener('DOMContentLoaded', () => snapshot('DOMContentLoaded'), {once:true});
                      addEventListener('load', () => snapshot('window-load'), {once:true});
                      if (document.fonts?.ready) document.fonts.ready.then(() => snapshot('fonts-ready'));
                      for (const delay of [0,50,100,250,500,1000,2000]) setTimeout(() => snapshot('timer-'+delay+'ms'),delay);
                    })();
                    """)
                    store.goto(base)
                    expect(store.locator('#productsGrid article')).to_have_count(1)
                    hero_image=store.locator('.landingHero img')
                    expect(hero_image).to_have_count(1)
                    hero_image.evaluate('(img) => img.decode()')
                    layout_diagnostic=store.evaluate("""() => {
                      const d=window.__leafreefLayoutDiag;
                      if(!d)return {status:'instrumentation-missing'};
                      const rect=node=>{if(!node)return null;const r=node.getBoundingClientRect();return {x:r.x,y:r.y,width:r.width,height:r.height};};
                      const final={};
                      for(const selector of ['.simpleHeader','#storeAnnouncement','.simpleMain','.landingHero',
                        '.landingCopy','#storeEyebrow','#storeHeadline','#storeSubtitle','#storeTagline',
                        '#storefrontProof','.storeQuickLinks','#landingMedia','.landingMedia img',
                        '.simpleTools','#categories','#catalogLoad','#catalogLoadStatus','#productsGrid']){
                        const node=document.querySelector(selector);
                        if(!node){final[selector]=null;continue;}
                        const s=getComputedStyle(node);
                        final[selector]={rect:rect(node),hidden:!!node.hidden,display:s.display,visibility:s.visibility,
                          minHeight:s.minHeight,height:s.height,margin:s.margin,padding:s.padding,
                          gridTemplateRows:s.gridTemplateRows,gridTemplateColumns:s.gridTemplateColumns,
                          gridTemplateAreas:s.gridTemplateAreas,text:(node.innerText||'').trim().slice(0,180)};
                      }
                      d.final={at:performance.now(),fonts:document.fonts.status,readyState:document.readyState,
                        bodyClass:document.body.className,viewport:{width:innerWidth,height:innerHeight},elements:final};
                      return d;
                    }""")
                    out=Path('browser-evidence');out.mkdir(exist_ok=True)
                    (out/'storefront-layout-timeline.json').write_text(
                      json.dumps(layout_diagnostic,ensure_ascii=False,sort_keys=True,indent=2)+'\\n',encoding='utf-8')
                    print('STOREFRONT_LAYOUT_TIMELINE='+json.dumps({
                      'snapshots':len(layout_diagnostic.get('snapshots',[])),
                      'mutations':len(layout_diagnostic.get('mutations',[])),
                      'layout_shifts':len(layout_diagnostic.get('shifts',[])),
                      'final':layout_diagnostic.get('final',{})
                    },ensure_ascii=False,sort_keys=True))
                    hero_metrics=hero_image.evaluate('''img => {
                        const rect=img.getBoundingClientRect();
                        const canvas=document.createElement('canvas');
                        canvas.width=img.naturalWidth;canvas.height=img.naturalHeight;
                        const ctx=canvas.getContext('2d',{willReadFrequently:true});
                        ctx.drawImage(img,0,0);
                        const pixels=ctx.getImageData(0,0,canvas.width,canvas.height).data;
                        let visible=0,nonWhite=0;
                        for(let i=0;i<pixels.length;i+=4){
                            if(pixels[i+3]>16){visible++;
                                if(pixels[i]<245||pixels[i+1]<245||pixels[i+2]<245)nonWhite++;
                            }
                        }
                        const style=getComputedStyle(img),parentStyle=getComputedStyle(img.parentElement),mediaStyle=getComputedStyle(img.parentElement.parentElement);
                        const parent=img.parentElement.getBoundingClientRect(),media=img.parentElement.parentElement.getBoundingClientRect();
                        const pseudo=(node,which)=>{const s=getComputedStyle(node,which);return {content:s.content,display:s.display,position:s.position,zIndex:s.zIndex,opacity:s.opacity,background:s.background,filter:s.filter,transform:s.transform,pointerEvents:s.pointerEvents};};
                        const center={x:rect.x+rect.width/2,y:rect.y+rect.height/2};
                        const stack=document.elementsFromPoint(center.x,center.y).slice(0,10).map(node=>({
                            tag:node.tagName,id:node.id,className:typeof node.className==='string'?node.className:'',
                            position:getComputedStyle(node).position,zIndex:getComputedStyle(node).zIndex,
                            opacity:getComputedStyle(node).opacity,background:getComputedStyle(node).backgroundColor
                        }));
                        return {src:img.src,currentSrc:img.currentSrc,naturalWidth:img.naturalWidth,naturalHeight:img.naturalHeight,
                            rect:{x:rect.x,y:rect.y,width:rect.width,height:rect.height},visiblePixels:visible,nonWhitePixels:nonWhite,
                            imageStyle:{display:style.display,visibility:style.visibility,opacity:style.opacity,filter:style.filter,objectFit:style.objectFit,objectPosition:style.objectPosition,position:style.position,zIndex:style.zIndex,transform:style.transform,clipPath:style.clipPath,mask:style.mask,mixBlendMode:style.mixBlendMode,background:style.background},
                            pictureStyle:{display:parentStyle.display,visibility:parentStyle.visibility,opacity:parentStyle.opacity,overflow:parentStyle.overflow,position:parentStyle.position,zIndex:parentStyle.zIndex,transform:parentStyle.transform,clipPath:parentStyle.clipPath,mixBlendMode:parentStyle.mixBlendMode},
                            mediaStyle:{display:mediaStyle.display,visibility:mediaStyle.visibility,opacity:mediaStyle.opacity,backgroundColor:mediaStyle.backgroundColor,backgroundImage:mediaStyle.backgroundImage,overflow:mediaStyle.overflow,position:mediaStyle.position,zIndex:mediaStyle.zIndex,transform:mediaStyle.transform,clipPath:mediaStyle.clipPath,mixBlendMode:mediaStyle.mixBlendMode},
                            picturePseudo:{before:pseudo(img.parentElement,'::before'),after:pseudo(img.parentElement,'::after')},
                            mediaPseudo:{before:pseudo(img.parentElement.parentElement,'::before'),after:pseudo(img.parentElement.parentElement,'::after')},
                            hitTestStack:stack,pictureRect:parent.toJSON(),mediaRect:media.toJSON()};
                    }''')
                    assert hero_metrics['naturalWidth'] > 0, 'Landing hero image failed to decode'
                    print('LANDING_HERO_IMAGE_DIAGNOSTIC='+json.dumps(hero_metrics,ensure_ascii=False,sort_keys=True))
                    out=Path('browser-evidence');out.mkdir(exist_ok=True)
                    (out/'landing-hero-diagnostic.json').write_text(json.dumps(hero_metrics,ensure_ascii=False,sort_keys=True,indent=2)+'\\n',encoding='utf-8')
                    hero_image.screenshot(path=str(out/'landing-hero-crop.png'))
                    store.screenshot(path=str(out/'landing-mobile.png'))
                    store.screenshot(path=str(out/'landing-mobile-fullpage.png'),full_page=True)
                    store.set_viewport_size({'width':1280,'height':900})
                    hero_image.evaluate('(img) => img.decode()')
                    assert hero_image.evaluate('(img) => img.naturalWidth > 0'), 'Desktop landing hero image failed to decode'
                    store.screenshot(path=str(out/'landing-desktop.png'))
                    store.set_viewport_size({'width':390,'height':850})
                    store.locator('#productsGrid button[data-delta="1"]').click()
                    store.locator('#productsGrid button[data-delta="1"]').click()
                    basket_bar=store.locator('.modernBottomNav')
                    expect(basket_bar).to_be_visible()
                    contact_box=contact.bounding_box()
                    assert contact_box['y'] + contact_box['height'] < basket_bar.bounding_box()['y']
                    store.locator('#modernCartButton').click()
                    expect(contact).to_be_hidden()
                    store.locator('#basketCity').select_option(zones[0])
                    expect(store.locator('#basketDeliveryNote')).to_be_hidden()
                    store.locator('.couponBox summary').click();store.locator('#couponInput').fill('WRONG')
                    store.locator('#applyCoupon').click();expect(store.locator('#couponMessage')).to_contain_text('غير صالح')
                    expect(store.locator('#basketDiscountRow')).to_be_hidden()
                    store.locator('#couponInput').fill('LEAF10');store.locator('#applyCoupon').click()
                    expect(store.locator('#basketDiscountRow')).to_be_visible()
                    store.locator('#basketCity').select_option(zones[1])
                    expect(store.locator('#couponMessage')).to_contain_text('تم تطبيق خصم')
                    expect(store.locator('#basketGrandTotal')).to_have_text('٢٤٫٩٠ ر.س')
                    store.locator('#cartLines button[data-delta="1"]').click()
                    expect(store.locator('#basketGrandTotal')).to_have_text('٢٩٫٨٥ ر.س')
                    store.locator('#cartLines button[data-delta="-1"]').click()
                    expect(store.locator('#basketGrandTotal')).to_have_text('٢٤٫٩٠ ر.س')
                    store.locator('#couponInput').fill('SHIPFREE');store.locator('#applyCoupon').click()
                    expect(store.locator('#couponMessage')).to_contain_text('التوصيل المجاني')
                    expect(store.locator('#basketDiscountRow')).to_be_visible()
                    store.locator('#removeCoupon').click();expect(store.locator('#basketDiscountRow')).to_be_hidden()
                    store.locator('#couponInput').fill('LEAF10');store.locator('#applyCoupon').click()
                    expect(store.locator('#couponMessage')).to_contain_text('تم تطبيق خصم')
                    store.screenshot(path=str(out/'coupon-cart-mobile.png'),full_page=True)
                    store.locator('#continueCheckout').click();store.locator('#customer').fill('عميل اصطناعي');store.locator('#phone').fill('0500000000')
                    store.locator('#submitOrder').click();store.wait_for_url('**/status?**')
                    expect(store.locator('#orderDiscountRow')).to_be_visible()
                    expect(store.locator('#orderDiscountLabel')).to_contain_text('LEAF10')
                    expect(store.locator('#statusError')).to_be_hidden()
                    orders=api.get('/api/admin/data').json()['orders'];assert len(orders)==1
                    assert orders[0]['total']==2490 and orders[0]['discount']['discount_halalas']==110
                    assert orders[0]['payment_status']=='awaiting_confirmation'
                    page.locator('#storefrontContentSettings > summary').click()
                    page.locator('#cfg-storefront_headline').fill('خضار جاهزة لطبختك')
                    page.locator('#cfg-storefront_subtitle').fill('اختيارك من المكسات')
                    page.locator('#storefrontFooterSettings > summary').click()
                    page.locator('#cfg-storefront_order_title').fill('خطوات طلبك')
                    page.locator('#cfg-storefront_order_steps').fill('اختر عبوتك\nأرسل الطلب')
                    page.locator('#cfg-storefront_tiktok_url').fill('https://www.tiktok.com/@leafreef-test')
                    page.locator('#cfg-storefront_about').fill('نبذة محدثة من لوحة الإدارة')
                    page.locator('#previewStorefrontCopy').click()
                    expect(page.locator('#storefrontCopyPreview')).to_contain_text('خضار جاهزة لطبختك')
                    page.once('dialog',lambda dialog:dialog.accept())
                    with page.expect_response(lambda response: response.url==base+'/api/admin/config' and response.request.method=='PUT') as saved:
                        page.locator('#saveSettings').click()
                    assert saved.value.ok
                    store.goto(base)
                    expect(store.locator('#storeHeadline')).to_have_text('خضار جاهزة لطبختك')
                    expect(store.locator('#storeSubtitle')).to_have_text('اختيارك من المكسات')
                    expect(store.locator('.storeFooter #landingAbout')).to_have_text('نبذة محدثة من لوحة الإدارة')
                    expect(store.locator('#storeOrderHeading')).to_have_text('خطوات طلبك')
                    expect(store.locator('#customOrderSteps li')).to_have_text(['اختر عبوتك', 'أرسل الطلب'])
                    expect(store.locator('#defaultOrderSteps')).to_be_hidden()
                    expect(store.locator('#storeSocial-tiktok')).to_have_attribute('href', 'https://www.tiktok.com/@leafreef-test')
                    expect(store.locator('#storeSocial-instagram')).to_be_hidden()
                    assert not errors,errors
                    check_desktop_journey(browser, base, api, zones[0])
                    check_subscription_inquiry(store, base, api, zones)
                    check_admin_order_lifecycle(page, base, api, orders[0]['id'])
                    assert not errors,errors
                    browser.close()
            print('PASS: landing and admin at 320/390/768/1280, real coupon creation, invalid code, city and quantity requotes, free shipping, removal, discounted order and tracking')
        finally:
            server.terminate()
            try:server.wait(timeout=10)
            except subprocess.TimeoutExpired:server.kill();server.wait(timeout=5)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--webkit', action='store_true', help='Run the iPhone-emulated checkout journey')
    main(webkit=parser.parse_args().webkit)
